from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, replace
from pathlib import Path
import re
from typing import Any

from repo_graph_pack.config import RetrievalConfig, RunConfig
from repo_graph_pack.eval.task import TaskInstance
from repo_graph_pack.graph.evidence import (
    CALL_EXPANSION_CALLER_MULTIPLIER,
    CALL_EXPANSION_INTERNAL_SEED_MIN,
    CALL_EXPANSION_MIN_BONUS,
    CALL_EXPANSION_MIN_CONFIDENCE,
    CALL_EXPANSION_SEED_SCORE_THRESHOLD,
    CALL_EXPANSION_TARGET_MULTIPLIER,
    UTILITY_DIR_NAMES,
    UTILITY_EXACT_SYMBOL_REASON_PREFIXES,
    UTILITY_FILE_NAMES,
    UTILITY_GRAPH_EXPANSION_REASON_PREFIXES,
    UTILITY_GRAPH_PENALTY_MULTIPLIER,
    UTILITY_HIGH_DEGREE_THRESHOLD,
    UTILITY_STRONG_LEXICAL_SCORE_THRESHOLD,
    UTILITY_TEST_LOCALITY_REASON_PREFIXES,
)
from repo_graph_pack.graph.python_ast import PythonAstIndex
from repo_graph_pack.graph.schema import GraphEdgeKind
from repo_graph_pack.graph.static_graph import StaticRepoGraph, build_static_repo_graph, tokens_for_path
from repo_graph_pack.graph.task_graph import TaskGraph, build_task_graph
from repo_graph_pack.packing.flat import (
    build_flat_context_sections,
    flatten_sections_to_text,
    select_injected_artifacts,
)
from repo_graph_pack.retrieval.hybrid import rank_documents_hybrid
from repo_graph_pack.retrieval.lexical import (
    RankedDocument,
    char_ngram_counter,
    counter_cosine_similarity,
    dedupe_preserve_order,
    extract_snippets_for_document,
    is_test_like_path,
    split_identifier,
    test_path_weight,
    tokenize_query,
)
from repo_graph_pack.schemas import ArtifactKind, CodeSpan, PreparedContext, RetrievedArtifact

GRAPH_STOPWORDS = {
    "additional",
    "the",
    "and",
    "are",
    "astropy",
    "be",
    "blob",
    "check",
    "code",
    "com",
    "comment",
    "comments",
    "conduct",
    "contributing",
    "context",
    "description",
    "for",
    "feature",
    "folks",
    "get",
    "github",
    "guidelines",
    "helpful",
    "hidden",
    "http",
    "https",
    "issue",
    "main",
    "md",
    "need",
    "our",
    "please",
    "remove",
    "repr",
    "request",
    "with",
    "that",
    "this",
    "those",
    "these",
    "from",
    "into",
    "onto",
    "when",
    "where",
    "which",
    "what",
    "same",
    "should",
    "submit",
    "sure",
    "them",
    "to",
    "version",
    "would",
    "could",
    "there",
    "here",
    "they",
    "them",
    "drawn",
    "active",
    "style",
    "always",
    "probably",
    "straightforward",
    "units",
    "utils",
    "when",
    "you",
}
PYTEST_NODE_PATTERN = re.compile(r"([A-Za-z0-9_./-]+\.py::[^\s]+)")


@dataclass(slots=True)
class GraphRankReason:
    file_path: str
    score: float
    reasons: list[str]


def build_graph_pack_context(
    task: TaskInstance,
    workspace: Path,
    config: RunConfig,
) -> PreparedContext:
    graph_config = replace(
        config.retrieval,
        max_file_chars=max(config.retrieval.max_file_chars, 200_000),
    )
    static_graph = build_static_repo_graph(workspace=workspace, config=graph_config)
    task_graph = build_task_graph(task)
    ranked_docs, reason_map = rank_documents_with_dual_graph(
        task=task,
        static_graph=static_graph,
        task_graph=task_graph,
        config=graph_config,
    )
    artifacts = ranked_documents_to_artifacts(ranked_docs, reason_map=reason_map)
    selection_config = replace(
        graph_config,
        enable_local_retrieval_gate=False,
        max_injected_files=max(graph_config.max_injected_files, 3),
        max_snippets_per_file=max(graph_config.max_snippets_per_file, 2),
    )
    selected_artifacts, selection_meta = select_injected_artifacts(
        task_text=task.problem_statement,
        artifacts=artifacts,
        config=selection_config,
    )
    sections = build_flat_context_sections(
        task_text=task.problem_statement,
        artifacts=selected_artifacts,
        budget=config.budget,
        retrieval_label="Dual graph retrieval",
        retrieval_purpose="Dual-graph ranked file list from structural and task graph expansion.",
        context_purpose="Dual-graph top-k snippets after graph-guided reranking.",
    )
    seed_summary = render_seed_summary(task_graph=task_graph, reasons=reason_map)
    if seed_summary:
        sections.insert(
            1,
            sections[0].__class__(
                title="Graph Seeds",
                purpose="Task and test signals used to seed the dual-graph expansion.",
                body=seed_summary,
            ),
        )
    change_region_summary = render_change_region_summary(ranked_docs, reason_map)
    if change_region_summary:
        sections.insert(
            2,
            sections[0].__class__(
                title="Likely Change Regions",
                purpose="Graph-guided source regions to inspect or edit first before broad exploration.",
                body=change_region_summary,
            ),
        )
    primary_regions = collect_primary_regions(ranked_docs)
    test_regions = collect_graph_test_regions(
        workspace=workspace,
        task=task,
        line_window=12,
    )
    if test_regions:
        sections.insert(
            3,
            sections[0].__class__(
                title="Primary Test Expectations",
                purpose="Failing test regions that define the expected behavior to satisfy first.",
                body=render_test_region_summary(test_regions),
            ),
        )
    hypothesis_summary = render_working_hypothesis(
        primary_regions=primary_regions,
        test_regions=test_regions,
    )
    if hypothesis_summary:
        sections.insert(
            4,
            sections[0].__class__(
                title="Working Hypothesis",
                purpose="Minimal edit hypothesis distilled from the graph-ranked regions and failing test expectations.",
                body=hypothesis_summary,
            ),
        )
    ranking_debug = build_ranking_debug(
        ranked_docs=ranked_docs,
        reason_map=reason_map,
        task_graph=task_graph,
    )
    return PreparedContext(
        sections=sections,
        retrieved_artifacts=selected_artifacts,
        injected_text=flatten_sections_to_text(sections),
        metadata={
            "workspace": str(workspace),
            "retriever": "graph_pack",
            "static_graph_nodes": len(static_graph.graph.nodes),
            "static_graph_edges": static_graph.graph.edge_count,
            "task_seed_terms": len(task_graph.query_tokens),
            "task_seed_symbols": len(task_graph.symbol_hints),
            "task_seed_tests": len(task_graph.test_targets),
            "graph_primary_files": [
                doc.relative_path
                for doc in ranked_docs
                if not is_test_like_path(doc.relative_path)
            ][:3],
            "graph_primary_regions": primary_regions,
            "graph_test_regions": test_regions,
            "retrieved_file_count": len({artifact.file_path for artifact in selected_artifacts}),
            "retrieved_snippet_count": len(selected_artifacts),
            "ranking_debug": ranking_debug,
            **selection_meta,
        },
    )


def rank_documents_with_dual_graph(
    task: TaskInstance,
    static_graph: StaticRepoGraph,
    task_graph: TaskGraph,
    config: RetrievalConfig,
) -> tuple[list[RankedDocument], dict[str, GraphRankReason]]:
    documents = list(static_graph.documents.values())
    query_tokens = task_graph.query_tokens or tokenize_query(task.problem_statement)
    base_ranked = rank_documents_hybrid(
        task_text=task.problem_statement,
        query_tokens=query_tokens,
        documents=documents,
        config=config,
    )
    base_by_path = {doc.relative_path: doc for doc in base_ranked}
    graph_scores, graph_reasons = compute_graph_scores(
        static_graph=static_graph,
        task_graph=task_graph,
        config=config,
    )
    alignment_tokens = set(
        informative_graph_tokens(
            [
                *task_graph.query_tokens,
                *[
                    token
                    for hint in task_graph.symbol_hints
                    for token in dedupe_preserve_order([hint.lower(), *split_identifier_safe(hint)])
                ],
            ],
            ignored_tokens=set(task_graph.repo_tokens),
        )
    )

    candidate_paths: list[str] = []
    candidate_paths.extend(doc.relative_path for doc in base_ranked[: config.rerank_k])
    candidate_paths.extend(
        path
        for path, _ in sorted(graph_scores.items(), key=lambda item: (-item[1], item[0]))[: config.seed_file_k]
    )
    candidate_paths = dedupe_preserve_order(candidate_paths)

    ranked: list[RankedDocument] = []
    reason_map: dict[str, GraphRankReason] = {}
    for relative_path in candidate_paths:
        doc = static_graph.documents.get(relative_path)
        if doc is None:
            continue
        base_doc = base_by_path.get(relative_path)
        base_score = base_doc.score if base_doc is not None else 0.0
        graph_score = graph_scores.get(relative_path, 0.0)
        graph_reason_list = graph_reasons.get(relative_path, [])
        alignment_bonus = file_alignment_bonus(relative_path, static_graph, alignment_tokens)
        locality_bonus = test_local_source_bonus(relative_path, task_graph)
        combined_score = round(
            (base_score + graph_score)
            * test_path_weight(relative_path, config.test_file_penalty),
            6,
        )
        combined_score = round(combined_score + alignment_bonus + locality_bonus, 6)
        utility_multiplier, utility_penalty_reason = utility_graph_penalty_decision(
            relative_path=relative_path,
            static_graph=static_graph,
            graph_reasons=graph_reason_list,
            base_score=base_score,
            locality_bonus=locality_bonus,
        )
        if utility_multiplier != 1.0:
            combined_score = round(combined_score * utility_multiplier, 6)
        if combined_score <= 0.0:
            continue

        snippets = extract_graph_snippets_for_document(
            doc=doc,
            task_text=task.problem_statement,
            query_tokens=task_graph.query_tokens,
            symbol_hints=task_graph.symbol_hints,
            config=config,
            ast_index=static_graph.ast_index.get(relative_path),
        )
        if not snippets:
            snippets = (
                base_doc.snippets
                if base_doc is not None and base_doc.snippets
                else extract_snippets_for_document(
                    doc=doc,
                    query_tokens=query_tokens,
                    line_window=config.excerpt_line_window,
                    max_hits=config.excerpt_hits_per_file,
                    semantic_query=task.problem_statement,
                )
            )
            if not snippets:
                continue

        rationale_parts: list[str] = []
        if base_doc is not None:
            rationale_parts.append(base_doc.rationale)
        if graph_reason_list:
            rationale_parts.append("graph: " + "; ".join(graph_reason_list[:4]))
        ranked.append(
            RankedDocument(
                relative_path=relative_path,
                score=combined_score,
                snippets=snippets,
                rationale=" | ".join(rationale_parts) or "graph-guided ranking",
            )
        )
        extra_reasons = list(graph_reason_list)
        if is_test_like_path(relative_path):
            extra_reasons.append(
                f"test_path_penalty={config.test_file_penalty:.2f}"
            )
        if alignment_bonus:
            extra_reasons.append(f"alignment_bonus={alignment_bonus:.2f}")
        if locality_bonus:
            extra_reasons.append(f"locality_bonus={locality_bonus:.2f}")
        if utility_penalty_reason:
            extra_reasons.append(utility_penalty_reason)
        reason_map[relative_path] = GraphRankReason(
            file_path=relative_path,
            score=graph_score,
            reasons=extra_reasons,
        )

    ranked.sort(key=lambda item: (-item.score, item.relative_path))
    return ranked, reason_map


def compute_graph_scores(
    static_graph: StaticRepoGraph,
    task_graph: TaskGraph,
    config: RetrievalConfig,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    scores: dict[str, float] = defaultdict(float)
    reasons: dict[str, list[str]] = defaultdict(list)

    def add_score(path: str, value: float, reason: str) -> None:
        scores[path] += value
        reasons[path].append(reason)

    ignored_tokens = set(task_graph.repo_tokens)
    for token in informative_graph_tokens(task_graph.query_tokens, ignored_tokens=ignored_tokens):
        if should_use_path_token(token, static_graph):
            path_weight = token_specificity_weight(
                token=token,
                hit_count=len(static_graph.token_to_files.get(token, set())),
            )
            for path in static_graph.token_to_files.get(token, set()):
                add_score(path, 0.08 * path_weight, f"path token:{token}")
        if should_use_symbol_token(token, static_graph):
            symbol_weight = token_specificity_weight(
                token=token,
                hit_count=len(static_graph.token_to_symbol_files.get(token, set())),
            )
            for path in static_graph.token_to_symbol_files.get(token, set()):
                add_score(path, 0.18 * symbol_weight, f"symbol token:{token}")

    for hint in task_graph.symbol_hints:
        hint_tokens = informative_graph_tokens(
            dedupe_preserve_order([hint.lower(), *split_identifier_safe(hint)]),
            ignored_tokens=ignored_tokens,
        )
        for token in hint_tokens:
            hint_weight = token_specificity_weight(
                token=token,
                hit_count=len(static_graph.token_to_symbol_files.get(token, set())),
            )
            for path in static_graph.token_to_symbol_files.get(token, set()):
                add_score(path, 0.22 * hint_weight, f"symbol hint:{hint}")

    symbol_match_scores, symbol_match_reasons = compute_symbol_match_scores(
        static_graph=static_graph,
        task_graph=task_graph,
    )
    for path, score in symbol_match_scores.items():
        scores[path] += score
        reasons[path].extend(symbol_match_reasons.get(path, []))

    frontier: dict[str, float] = {}
    for test_target in task_graph.test_targets:
        if test_target not in static_graph.documents:
            continue
        add_score(test_target, 0.25, f"test target:{Path(test_target).name}")
        frontier[test_target] = max(frontier.get(test_target, 0.0), 1.0)
        for neighbor, weight in static_graph.neighbor_files(test_target).items():
            bonus = 0.7 * weight * test_locality_multiplier(neighbor, task_graph)
            add_score(neighbor, bonus, f"test neighbor:{Path(test_target).name}")
            frontier[neighbor] = max(frontier.get(neighbor, 0.0), bonus)

    current = dict(frontier)
    for _ in range(config.graph_hops):
        nxt: dict[str, float] = {}
        for path, seed_score in current.items():
            for neighbor, weight in static_graph.neighbor_files(path).items():
                bonus = (
                    seed_score
                    * 0.55
                    * weight
                    * test_locality_multiplier(neighbor, task_graph)
                )
                if bonus < 0.04:
                    continue
                add_score(neighbor, bonus, f"graph hop:{Path(path).name}")
                nxt[neighbor] = max(nxt.get(neighbor, 0.0), bonus)
        current = nxt

    if config.enable_call_expansion:
        call_seed_scores = {
            path: score
            for path, score in scores.items()
            if score >= CALL_EXPANSION_SEED_SCORE_THRESHOLD
        }
        call_expanded, call_reasons = expand_by_call_graph(
            static_graph=static_graph,
            seed_scores=call_seed_scores,
            min_confidence=CALL_EXPANSION_MIN_CONFIDENCE,
        )
        for path, bonus in call_expanded.items():
            add_score(path, bonus, call_reasons.get(path, ["call_expansion"])[0])

    return dict(scores), dict(reasons)


def informative_graph_tokens(
    tokens: list[str],
    ignored_tokens: set[str] | None = None,
) -> list[str]:
    ignored = ignored_tokens or set()
    return dedupe_preserve_order(
        token
        for token in tokens
        if len(token) >= 3 and token not in GRAPH_STOPWORDS and token not in ignored
    )


def should_use_path_token(token: str, static_graph: StaticRepoGraph) -> bool:
    docs = len(static_graph.documents)
    file_hits = len(static_graph.token_to_files.get(token, set()))
    return file_hits <= max(12, docs // 10)


def should_use_symbol_token(token: str, static_graph: StaticRepoGraph) -> bool:
    docs = len(static_graph.documents)
    symbol_hits = len(static_graph.token_to_symbol_files.get(token, set()))
    return symbol_hits <= max(16, docs // 12)


def compute_symbol_match_scores(
    static_graph: StaticRepoGraph,
    task_graph: TaskGraph,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    """Score files based on AST symbol matches with task hints.

    Uses the symbol_index from Batch 1 AST extraction to match
    symbol_hints against qualified and simple names.

    Scoring:
    - Exact qualified match: 1.5
    - Exact simple match: 1.0
    - Partial match (hint in qualified name): 0.4
    - Token overlap: 0.25 * overlap_count

    Top-3 aggregation per file prevents large-file inflation.
    """
    file_symbol_scores: dict[str, list[tuple[float, str]]] = defaultdict(list)

    for hint in task_graph.symbol_hints:
        hint_lower = hint.lower()
        hint_parts = set(split_identifier(hint_lower))

        hint_is_qualified = "." in hint or "::" in hint

        for path, symbols in static_graph.symbol_index.items():
            for symbol in symbols:
                score = 0.0
                reason = ""

                if hint_is_qualified and symbol.qualified_name.lower() == hint_lower:
                    score = 1.5
                    reason = f"exact_qualified:{hint}"
                elif symbol.simple_name.lower() == hint_lower:
                    score = 1.0
                    reason = f"exact_simple:{hint}"
                elif hint_lower in symbol.qualified_name.lower():
                    score = 0.4
                    reason = f"partial:{hint}"
                else:
                    symbol_parts = set(split_identifier(symbol.simple_name.lower()))
                    overlap = len(hint_parts & symbol_parts)
                    if overlap > 0:
                        score = 0.25 * overlap
                        reason = f"token_overlap:{hint}({overlap})"

                if score > 0:
                    file_symbol_scores[path].append((score, reason))

    scores: dict[str, float] = {}
    reasons: dict[str, list[str]] = {}
    for path, score_reasons in file_symbol_scores.items():
        sorted_scores = sorted(score_reasons, key=lambda x: -x[0])
        top3 = sorted_scores[:3]
        scores[path] = sum(s for s, _ in top3)
        reasons[path] = [r for _, r in top3]

    return scores, reasons


def expand_by_call_graph(
    static_graph: StaticRepoGraph,
    seed_scores: dict[str, float],
    min_confidence: float = CALL_EXPANSION_MIN_CONFIDENCE,
) -> tuple[dict[str, float], dict[str, list[str]]]:
    """Expand seed scores through high-confidence CALLS edges.

    Only expands through:
    - Same-file direct calls (confidence 1.0)
    - self.method() same class (confidence 0.95)
    - Imported symbol calls (confidence 0.85)
    - Imported module member calls (confidence 0.82)

    Skips:
    - Low-confidence edges (< min_confidence)
    - Unresolved cross-file calls

    Scoring:
    - Seed calls target: seed_score * 0.6 * confidence
    - Target calls seed: seed_score * 0.5 * confidence
    """
    expanded_scores: dict[str, float] = {}
    expanded_reasons: dict[str, list[str]] = defaultdict(list)

    symbol_to_file: dict[str, str] = {}
    for node_id, node in static_graph.graph.nodes.items():
        if node_id.startswith("symbol:"):
            file_path = node.metadata.get("file_path")
            if file_path:
                symbol_to_file[node_id] = file_path

    file_to_symbols: dict[str, list[str]] = defaultdict(list)
    for symbol_id, file_path in symbol_to_file.items():
        file_to_symbols[file_path].append(symbol_id)

    for seed_path, seed_score in seed_scores.items():
        if seed_score < CALL_EXPANSION_INTERNAL_SEED_MIN:
            continue

        for symbol_id in file_to_symbols.get(seed_path, []):
            for edge in static_graph.graph.neighbors(symbol_id, kinds={GraphEdgeKind.CALLS}):
                if edge.confidence < min_confidence:
                    continue

                target_file = symbol_to_file.get(edge.target_id)
                if not target_file or target_file == seed_path:
                    continue

                bonus = (
                    seed_score
                    * CALL_EXPANSION_TARGET_MULTIPLIER
                    * edge.confidence
                )
                if bonus > CALL_EXPANSION_MIN_BONUS:
                    if target_file not in expanded_scores or expanded_scores[target_file] < bonus:
                        expanded_scores[target_file] = bonus
                        expanded_reasons[target_file] = [f"call_callee:{Path(seed_path).stem}"]

        for other_path, symbols in file_to_symbols.items():
            if other_path == seed_path:
                continue
            for symbol_id in symbols:
                for edge in static_graph.graph.neighbors(symbol_id, kinds={GraphEdgeKind.CALLS}):
                    if edge.confidence < min_confidence:
                        continue
                    caller_file = symbol_to_file.get(edge.source_id)
                    target_file = symbol_to_file.get(edge.target_id)
                    if target_file == seed_path and caller_file == other_path:
                        bonus = (
                            seed_score
                            * CALL_EXPANSION_CALLER_MULTIPLIER
                            * edge.confidence
                        )
                        if bonus > CALL_EXPANSION_MIN_BONUS:
                            if other_path not in expanded_scores or expanded_scores[other_path] < bonus:
                                expanded_scores[other_path] = bonus
                                expanded_reasons[other_path] = [f"call_caller:{Path(seed_path).stem}"]

    return expanded_scores, dict(expanded_reasons)


def build_ranking_debug(
    ranked_docs: list[RankedDocument],
    reason_map: dict[str, GraphRankReason],
    task_graph: TaskGraph,
) -> dict[str, Any]:
    """Build ranking debug info for diagnostics.

    Returns a dict with:
    - top_files: list of top-ranked files with scores, reasons, and symbol matches
    - symbol_hints: the task's symbol hints used for matching
    - test_targets: the task's test targets
    """
    top_files = []
    for doc in ranked_docs[:20]:
        reason = reason_map.get(doc.relative_path)
        reasons = reason.reasons if reason else []

        symbol_matches = [r for r in reasons if r.startswith(("exact_", "partial:", "token_overlap:"))]
        other_reasons = [r for r in reasons if not r.startswith(("exact_", "partial:", "token_overlap:"))]

        top_files.append({
            "path": doc.relative_path,
            "combined_score": doc.score,
            "graph_score": reason.score if reason else 0.0,
            "symbol_matches": symbol_matches[:3],
            "other_reasons": other_reasons[:4],
            "snippet_lines": [
                {
                    "start_line": span.start_line,
                    "end_line": span.end_line,
                    "anchor_line": span.metadata.get("snippet_anchor_line"),
                    "anchor_reason": span.metadata.get("snippet_anchor_reason"),
                }
                for span in doc.snippets[:3]
            ],
            "is_test": is_test_like_path(doc.relative_path),
        })

    return {
        "top_files": top_files,
        "symbol_hints": list(task_graph.symbol_hints),
        "test_targets": list(task_graph.test_targets),
        "query_tokens": list(task_graph.query_tokens)[:20],
    }


def file_alignment_bonus(
    relative_path: str,
    static_graph: StaticRepoGraph,
    alignment_tokens: set[str],
) -> float:
    if not alignment_tokens:
        return 0.0
    file_tokens = set(static_graph.file_tokens.get(relative_path, set()))
    symbol_tokens = set(static_graph.symbol_tokens.get(relative_path, set()))
    overlap = len((file_tokens | symbol_tokens) & alignment_tokens)
    if overlap == 0:
        return -0.15
    return min(0.2 * overlap, 0.8)


def test_local_source_bonus(
    relative_path: str,
    task_graph: TaskGraph,
) -> float:
    if is_test_like_path(relative_path):
        return 0.0
    parts = relative_path.split("/")
    best_bonus = 0.0
    for prefix in task_graph.test_source_prefixes:
        prefix_parts = prefix.split("/")
        common = common_prefix_length(parts, prefix_parts)
        if common < 2:
            continue
        best_bonus = max(best_bonus, min(0.35 * common, 1.4))
    return round(best_bonus, 6)


def utility_graph_penalty_decision(
    relative_path: str,
    static_graph: StaticRepoGraph,
    graph_reasons: list[str],
    base_score: float,
    locality_bonus: float,
) -> tuple[float, str | None]:
    utility_reason = utility_file_reason(relative_path, static_graph)
    if utility_reason is None:
        return 1.0, None

    if base_score >= UTILITY_STRONG_LEXICAL_SCORE_THRESHOLD:
        return 1.0, None
    if locality_bonus > 0:
        return 1.0, None
    if any(reason.startswith(UTILITY_EXACT_SYMBOL_REASON_PREFIXES) for reason in graph_reasons):
        return 1.0, None
    if any(reason.startswith(UTILITY_TEST_LOCALITY_REASON_PREFIXES) for reason in graph_reasons):
        return 1.0, None
    if not any(reason.startswith(UTILITY_GRAPH_EXPANSION_REASON_PREFIXES) for reason in graph_reasons):
        return 1.0, None

    reason = (
        f"utility_graph_penalty={UTILITY_GRAPH_PENALTY_MULTIPLIER:.2f}"
        f":{utility_reason}"
    )
    return UTILITY_GRAPH_PENALTY_MULTIPLIER, reason


def utility_file_reason(
    relative_path: str,
    static_graph: StaticRepoGraph,
) -> str | None:
    lowered = relative_path.replace("\\", "/").lower()
    parts = lowered.split("/")
    name = parts[-1]
    if name in UTILITY_FILE_NAMES:
        return f"utility_path:{name}"
    for part in parts[:-1]:
        if part in UTILITY_DIR_NAMES:
            return f"utility_dir:{part}"

    degree = file_graph_degree(relative_path, static_graph)
    if degree >= UTILITY_HIGH_DEGREE_THRESHOLD:
        return f"high_degree:{degree}"
    return None


def file_graph_degree(
    relative_path: str,
    static_graph: StaticRepoGraph,
) -> int:
    neighbors = set(static_graph.import_edges.get(relative_path, set()))
    neighbors.update(static_graph.reverse_import_edges.get(relative_path, set()))
    neighbors.update(static_graph.file_neighbor_weights.get(relative_path, {}).keys())
    for source_path, weighted_neighbors in static_graph.file_neighbor_weights.items():
        if relative_path in weighted_neighbors:
            neighbors.add(source_path)
    neighbors.discard(relative_path)
    return len(neighbors)


def common_prefix_length(left: list[str], right: list[str]) -> int:
    count = 0
    for a, b in zip(left, right):
        if a != b:
            break
        count += 1
    return count


def test_locality_multiplier(
    relative_path: str,
    task_graph: TaskGraph,
) -> float:
    if is_test_like_path(relative_path):
        return 1.0
    parts = relative_path.split("/")
    best = 0.35
    for prefix in task_graph.test_source_prefixes:
        common = common_prefix_length(parts, prefix.split("/"))
        if common >= 2:
            best = max(best, 1.0)
        elif common == 1:
            best = max(best, 0.6)
    return best


def token_specificity_weight(
    token: str,
    hit_count: int,
) -> float:
    if token in {"coordinates", "transform", "transforms", "world", "pixel"}:
        floor = 0.2
    else:
        floor = 0.35
    if hit_count <= 1:
        return 1.0
    return max(floor, min(1.0, 4.0 / hit_count))


def extract_graph_snippets_for_document(
    doc,
    task_text: str,
    query_tokens: list[str],
    symbol_hints: list[str],
    config: RetrievalConfig,
    ast_index: PythonAstIndex | None = None,
) -> list[CodeSpan]:
    lines = doc.text.splitlines()
    if not lines:
        return []

    line_scores, line_reasons = score_relevant_lines(
        lines=lines,
        task_text=task_text,
        query_tokens=query_tokens,
        symbol_hints=symbol_hints,
        enable_line_anchoring=config.enable_graph_line_anchoring,
    )
    if not line_scores:
        return []

    if ast_index and ast_index.symbols:
        selected_lines = find_ast_symbol_anchor_lines(
            ast_index=ast_index,
            symbol_hints=symbol_hints,
            line_scores=line_scores if config.enable_graph_line_anchoring else None,
            lines=lines if config.enable_graph_line_anchoring else None,
        )
    else:
        selected_lines = find_symbol_anchor_lines(lines=lines, symbol_hints=symbol_hints)
    selected_lines = dedupe_preserve_order(selected_lines)

    min_spacing = max(3, config.excerpt_line_window // 2)
    for line_no, score in sorted(line_scores.items(), key=lambda item: (-item[1], item[0])):
        if len(selected_lines) >= config.excerpt_hits_per_file:
            break
        if score <= 0:
            break
        if any(abs(line_no - prev) < min_spacing for prev in selected_lines):
            continue
        if (
            ast_index
            and ast_index.symbols
            and line_covered_by_selected_ast_interval(
                line_no=line_no,
                ast_index=ast_index,
                selected_lines=selected_lines,
                line_count=len(lines),
                line_window=config.excerpt_line_window,
            )
        ):
            continue
        selected_lines.append(line_no)

    if not selected_lines:
        return []

    if ast_index and ast_index.symbols:
        intervals = compute_ast_span_intervals(
            ast_index=ast_index,
            selected_lines=selected_lines,
            line_count=len(lines),
            line_window=config.excerpt_line_window,
        )
    else:
        intervals = ordered_intervals_for_selected_lines(
            selected_lines=selected_lines,
            line_count=len(lines),
            line_window=config.excerpt_line_window,
        )

    snippets: list[CodeSpan] = []
    for start, end in intervals[: config.excerpt_hits_per_file]:
        anchor_line = choose_interval_anchor_line(
            start=start,
            end=end,
            selected_lines=selected_lines,
            line_scores=line_scores,
        )
        snippets.append(
            CodeSpan(
                file_path=doc.relative_path,
                start_line=start,
                end_line=end,
                content="\n".join(lines[start - 1 : end]),
                metadata=build_snippet_anchor_metadata(
                    anchor_line=anchor_line,
                    line_scores=line_scores,
                    line_reasons=line_reasons,
                    ast_index=ast_index,
                ),
            )
        )
    return snippets


def find_ast_symbol_anchor_lines(
    ast_index: PythonAstIndex,
    symbol_hints: list[str],
    line_scores: dict[int, float] | None = None,
    lines: list[str] | None = None,
) -> list[int]:
    """Find anchor lines using AST symbol definitions."""
    anchors: list[int] = []
    for hint in symbol_hints:
        hint_lower = hint.lower()
        hint_parts = set(split_identifier(hint_lower))

        best_symbol = None
        best_score = 0.0

        for symbol in ast_index.symbols:
            score = 0.0
            if symbol.qualified_name.lower() == hint_lower:
                score = 3.0
            elif symbol.simple_name.lower() == hint_lower:
                score = 2.0
            elif hint_lower in symbol.qualified_name.lower():
                score = 1.0
            else:
                symbol_parts = set(split_identifier(symbol.simple_name.lower()))
                overlap = len(hint_parts & symbol_parts)
                if overlap > 0:
                    score = 0.5 * overlap

            if score > best_score:
                best_score = score
                best_symbol = symbol

        if best_symbol:
            anchors.append(
                best_ast_symbol_anchor_line(
                    symbol=best_symbol,
                    line_scores=line_scores,
                    lines=lines,
                    prefer_body_line=best_score >= 2.0,
                )
            )

    return anchors


def best_ast_symbol_anchor_line(
    symbol,
    line_scores: dict[int, float] | None = None,
    lines: list[str] | None = None,
    prefer_body_line: bool = True,
) -> int:
    """Choose the strongest task-term line inside a matched AST symbol span."""
    if not prefer_body_line or not line_scores or not lines:
        return symbol.start_line

    candidates: list[int] = []
    for line_no in range(symbol.start_line + 1, symbol.end_line + 1):
        if line_no not in line_scores:
            continue
        if line_no - 1 >= len(lines):
            continue
        stripped = lines[line_no - 1].strip()
        if is_import_line(stripped) or stripped.startswith(("def ", "class ")):
            continue
        candidates.append(line_no)

    if not candidates:
        return symbol.start_line
    return max(candidates, key=lambda line_no: (line_scores.get(line_no, 0.0), -line_no))


def compute_ast_span_intervals(
    ast_index: PythonAstIndex,
    selected_lines: list[int],
    line_count: int,
    line_window: int,
) -> list[tuple[int, int]]:
    """Compute intervals preferring AST symbol spans over fixed windows."""
    intervals: list[tuple[int, int]] = []
    used_ranges: set[int] = set()

    for line_no in selected_lines:
        if line_no in used_ranges:
            continue

        start, end = ast_interval_for_anchor_line(
            ast_index=ast_index,
            line_no=line_no,
            line_count=line_count,
            line_window=line_window,
        )

        for i in range(start, end + 1):
            used_ranges.add(i)
        intervals.append((start, end))

    intervals.sort(key=lambda x: x[0])
    return intervals


def line_covered_by_selected_ast_interval(
    line_no: int,
    ast_index: PythonAstIndex,
    selected_lines: list[int],
    line_count: int,
    line_window: int,
) -> bool:
    for selected_line in selected_lines:
        start, end = ast_interval_for_anchor_line(
            ast_index=ast_index,
            line_no=selected_line,
            line_count=line_count,
            line_window=line_window,
        )
        if start <= line_no <= end:
            return True
    return False


def ast_interval_for_anchor_line(
    ast_index: PythonAstIndex,
    line_no: int,
    line_count: int,
    line_window: int,
) -> tuple[int, int]:
    enclosing_symbol = None
    for symbol in ast_index.symbols:
        if symbol.start_line <= line_no <= symbol.end_line:
            if enclosing_symbol is None or symbol.start_line > enclosing_symbol.start_line:
                enclosing_symbol = symbol

    if enclosing_symbol:
        if line_no == enclosing_symbol.start_line:
            start = enclosing_symbol.start_line
            end = min(enclosing_symbol.end_line, start + line_window)
        else:
            half = line_window // 2
            start = max(enclosing_symbol.start_line, line_no - half)
            end = min(enclosing_symbol.end_line, line_no + half)
    else:
        half = line_window // 2
        start = max(1, line_no - half)
        end = min(line_count, line_no + half)
    return start, end


def find_symbol_anchor_lines(
    lines: list[str],
    symbol_hints: list[str],
) -> list[int]:
    anchors: list[int] = []
    for hint in symbol_hints:
        pieces = [piece for piece in re.split(r"[.:]", hint) if piece]
        if not pieces:
            continue
        last_piece = pieces[-1].strip()
        first_piece = pieces[0].strip()
        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            lowered = stripped.lower()
            if stripped.startswith("def ") and last_piece.lower() in lowered:
                anchors.append(index)
                break
        else:
            for index, line in enumerate(lines, start=1):
                stripped = line.strip()
                lowered = stripped.lower()
                if stripped.startswith("class ") and last_piece.lower() in lowered:
                    anchors.append(index)
                    break
            else:
                for index, line in enumerate(lines, start=1):
                    stripped = line.strip()
                    lowered = stripped.lower()
                    if stripped.startswith("class ") and first_piece.lower() in lowered:
                        anchors.append(index)
                        break
    return dedupe_preserve_order(anchors)


def ordered_intervals_for_selected_lines(
    selected_lines: list[int],
    line_count: int,
    line_window: int,
) -> list[tuple[int, int]]:
    intervals: list[tuple[int, int]] = []
    for line_no in sorted(set(selected_lines)):
        start = max(1, line_no - line_window // 2)
        end = min(line_count, line_no + line_window // 2)
        if intervals and start <= intervals[-1][1] + 1:
            prev_start, prev_end = intervals[-1]
            intervals[-1] = (prev_start, max(prev_end, end))
        else:
            intervals.append((start, end))
    return intervals


def score_graph_lines(
    lines: list[str],
    task_text: str,
    query_tokens: list[str],
    symbol_hints: list[str],
) -> dict[int, float]:
    scores, _ = score_relevant_lines(
        lines=lines,
        task_text=task_text,
        query_tokens=query_tokens,
        symbol_hints=symbol_hints,
    )
    return scores


def score_relevant_lines(
    lines: list[str],
    task_text: str,
    query_tokens: list[str],
    symbol_hints: list[str],
    enable_line_anchoring: bool = True,
) -> tuple[dict[int, float], dict[int, list[str]]]:
    informative_tokens = informative_graph_tokens(query_tokens)
    query_counter = char_ngram_counter(task_text)
    import_issue = task_mentions_imports(task_text=task_text, query_tokens=query_tokens)
    first_definition_line = first_code_definition_line(lines)
    hint_groups = [
        (
            hint,
            informative_graph_tokens([hint.lower(), *split_identifier_safe(hint)]),
            [piece for piece in re.split(r"[.:]", hint) if piece],
        )
        for hint in symbol_hints
    ]
    scores: dict[int, float] = {}
    reasons: dict[int, list[str]] = {}
    for index, line in enumerate(lines, start=1):
        stripped = line.strip()
        lowered = stripped.lower()
        score = 0.0
        line_reasons: list[str] = []

        matched_task_terms = [token for token in informative_tokens if token in lowered]
        token_overlap = len(matched_task_terms)
        if token_overlap:
            score += token_overlap * 0.35
            line_reasons.append(
                "task_terms:" + ",".join(matched_task_terms[:4])
            )
            if enable_line_anchoring and not is_import_or_header_line(
                stripped=stripped,
                line_no=index,
                first_definition_line=first_definition_line,
            ):
                score += min(1.0, token_overlap * 0.25)
                line_reasons.append("body_task_term_boost")

        if stripped.startswith(("def ", "class ")):
            score += token_overlap * 0.4
            if token_overlap:
                line_reasons.append("definition_term_boost")
        if is_import_line(stripped):
            if enable_line_anchoring and not import_issue:
                score -= 2.0
                line_reasons.append("import_header_penalty")
            elif import_issue:
                score += 0.35
                line_reasons.append("explicit_import_issue")
        elif (
            enable_line_anchoring
            and not import_issue
            and is_header_line(index, first_definition_line)
        ):
            score -= 0.75
            line_reasons.append("header_penalty")

        for raw_hint, tokens, hint_pieces in hint_groups:
            raw_lower = raw_hint.lower()
            if raw_lower in lowered:
                if "." in raw_hint or "::" in raw_hint:
                    if stripped.startswith(("def ", "class ")):
                        score += 3.0
                        line_reasons.append(f"qualified_symbol_definition:{raw_hint}")
                    else:
                        score += 0.35
                        line_reasons.append(f"qualified_symbol_text:{raw_hint}")
                else:
                    score += 3.0
                    line_reasons.append(f"symbol_text:{raw_hint}")
            if hint_pieces:
                last_piece = hint_pieces[-1].lower()
                if stripped.startswith("def ") and last_piece in lowered:
                    score += 5.0
                    line_reasons.append(f"function_symbol:{last_piece}")
                elif stripped.startswith("class ") and last_piece in lowered:
                    score += 4.0
                    line_reasons.append(f"class_symbol:{last_piece}")
                elif len(hint_pieces) > 1:
                    first_piece = hint_pieces[0].lower()
                    if stripped.startswith("class ") and first_piece in lowered:
                        score += 3.5
                        line_reasons.append(f"class_symbol:{first_piece}")
            matched = sum(1 for token in tokens if token in lowered)
            if matched == len(tokens) and matched > 0:
                score += 1.75
                line_reasons.append(f"symbol_token_full:{raw_hint}")
            elif matched > 0:
                score += 0.45 * matched
                line_reasons.append(f"symbol_token_partial:{raw_hint}")

        if query_counter:
            similarity = counter_cosine_similarity(query_counter, char_ngram_counter(stripped))
            if similarity > 0:
                score += similarity * 1.75
                if similarity >= 0.05:
                    line_reasons.append("char_similarity")

        if score > 0:
            scores[index] = round(score, 6)
            reasons[index] = dedupe_preserve_order(line_reasons)
    return scores, reasons


def task_mentions_imports(task_text: str, query_tokens: list[str]) -> bool:
    lowered = task_text.lower()
    if re.search(r"\b(import|imports|imported|importing)\b", lowered):
        return True
    if re.search(r"\bmodule\s+import\b", lowered):
        return True
    return any(token in {"import", "imports", "imported", "importing"} for token in query_tokens)


def first_code_definition_line(lines: list[str]) -> int | None:
    for index, line in enumerate(lines, start=1):
        if line.strip().startswith(("def ", "class ", "async def ")):
            return index
    return None


def is_import_line(stripped: str) -> bool:
    return stripped.startswith(("from ", "import "))


def is_header_line(line_no: int, first_definition_line: int | None) -> bool:
    return first_definition_line is not None and line_no < first_definition_line


def is_import_or_header_line(
    stripped: str,
    line_no: int,
    first_definition_line: int | None,
) -> bool:
    return is_import_line(stripped) or is_header_line(line_no, first_definition_line)


def choose_interval_anchor_line(
    start: int,
    end: int,
    selected_lines: list[int],
    line_scores: dict[int, float],
) -> int:
    candidates = [line_no for line_no in selected_lines if start <= line_no <= end]
    if not candidates:
        candidates = [line_no for line_no in line_scores if start <= line_no <= end]
    if not candidates:
        return start
    return max(candidates, key=lambda line_no: (line_scores.get(line_no, 0.0), -line_no))


def build_snippet_anchor_metadata(
    anchor_line: int,
    line_scores: dict[int, float],
    line_reasons: dict[int, list[str]],
    ast_index: PythonAstIndex | None,
) -> dict[str, Any]:
    reasons = line_reasons.get(anchor_line, [])
    if not reasons and ast_index:
        for symbol in ast_index.symbols:
            if symbol.start_line <= anchor_line <= symbol.end_line:
                reasons = [f"ast_symbol:{symbol.qualified_name}"]
                break
    reason_text = ";".join(reasons) if reasons else "line_score"
    return {
        "snippet_anchor_line": anchor_line,
        "snippet_anchor_score": round(line_scores.get(anchor_line, 0.0), 6),
        "snippet_anchor_reason": reason_text,
    }


def ranked_documents_to_artifacts(
    ranked_docs: list[RankedDocument],
    reason_map: dict[str, GraphRankReason] | None = None,
) -> list[RetrievedArtifact]:
    artifacts: list[RetrievedArtifact] = []
    for doc in ranked_docs:
        reason = reason_map.get(doc.relative_path) if reason_map else None
        evidence_reasons = list(reason.reasons) if reason else []
        for index, span in enumerate(doc.snippets, start=1):
            snippet_metadata = {
                key: span.metadata[key]
                for key in (
                    "snippet_anchor_line",
                    "snippet_anchor_score",
                    "snippet_anchor_reason",
                )
                if key in span.metadata
            }
            artifacts.append(
                RetrievedArtifact(
                    artifact_id=f"graph:{doc.relative_path}:{index}",
                    kind=ArtifactKind.SNIPPET,
                    file_path=doc.relative_path,
                    score=doc.score,
                    rationale=doc.rationale,
                    span=span,
                    metadata={
                        "retriever": "graph_pack",
                        "graph_score": reason.score if reason else 0.0,
                        "evidence_reasons": evidence_reasons,
                        **snippet_metadata,
                    },
                )
            )
    return artifacts


def render_seed_summary(
    task_graph: TaskGraph,
    reasons: dict[str, GraphRankReason],
) -> str:
    lines: list[str] = []
    if task_graph.test_targets:
        lines.append("Test targets:")
        lines.extend(f"- {target}" for target in task_graph.test_targets[:4])
    if task_graph.symbol_hints:
        lines.append("Symbol hints:")
        lines.extend(f"- {hint}" for hint in task_graph.symbol_hints[:6])
    if task_graph.query_tokens:
        lines.append("Task tokens:")
        lines.append("- " + ", ".join(task_graph.query_tokens[:12]))
    if reasons:
        lines.append("Top graph-ranked files:")
        for item in sorted(reasons.values(), key=lambda entry: (-entry.score, entry.file_path))[:4]:
            if item.score <= 0:
                continue
            lines.append(
                f"- {item.file_path} (graph_score={item.score:.3f}; {', '.join(item.reasons[:2])})"
            )
    return "\n".join(lines)


def render_change_region_summary(
    ranked_docs: list[RankedDocument],
    reasons: dict[str, GraphRankReason],
) -> str:
    lines: list[str] = []
    count = 0
    for doc in ranked_docs:
        if is_test_like_path(doc.relative_path):
            continue
        if not doc.snippets:
            continue
        snippet = doc.snippets[0]
        focus = summarize_snippet_focus(snippet.content)
        reason_text = ""
        if doc.relative_path in reasons:
            reason_text = ", ".join(reasons[doc.relative_path].reasons[:2])
        lines.append(
            f"- {doc.relative_path} lines {snippet.start_line}-{snippet.end_line}: "
            f"{focus} (score={doc.score:.3f}{'; ' + reason_text if reason_text else ''})"
        )
        count += 1
        if count >= 3:
            break
    return "\n".join(lines)


def collect_graph_test_regions(
    workspace: Path,
    task: TaskInstance,
    line_window: int,
) -> list[dict[str, object]]:
    commands = task.metadata.get("test_commands", [])
    if not isinstance(commands, list):
        return []
    node_ids: list[str] = []
    for command in commands:
        node_ids.extend(PYTEST_NODE_PATTERN.findall(str(command)))
    node_ids = dedupe_preserve_order(node_ids)

    regions: list[dict[str, object]] = []
    seen: set[tuple[str, int]] = set()
    for node_id in node_ids[:4]:
        region = region_from_test_node_id(
            workspace=workspace,
            node_id=node_id,
            line_window=line_window,
        )
        if region is None:
            continue
        key = (str(region["file_path"]), int(region["start_line"]))
        if key in seen:
            continue
        seen.add(key)
        regions.append(region)
    return regions


def region_from_test_node_id(
    workspace: Path,
    node_id: str,
    line_window: int,
) -> dict[str, object] | None:
    file_path, _, raw_target = node_id.partition("::")
    if not file_path:
        return None
    target = workspace / file_path
    if not target.exists():
        return None
    lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines:
        return None

    pieces = [piece for piece in raw_target.split("::") if piece]
    if not pieces:
        return None
    anchor_name = pieces[-1]
    anchor_line = None
    for index, line in enumerate(lines, start=1):
        stripped = line.strip()
        if stripped.startswith("def ") and anchor_name in stripped:
            anchor_line = index
            break
    if anchor_line is None:
        for index, line in enumerate(lines, start=1):
            stripped = line.strip()
            if stripped.startswith("class ") and anchor_name in stripped:
                anchor_line = index
                break
    if anchor_line is None:
        return None

    start = max(1, anchor_line - line_window // 2)
    end = min(len(lines), anchor_line + line_window // 2)
    content = "\n".join(lines[start - 1 : end])
    return {
        "file_path": file_path,
        "start_line": start,
        "end_line": end,
        "focus": lines[anchor_line - 1].strip()[:120],
        "node_id": node_id,
        "content": content,
    }


def render_test_region_summary(test_regions: list[dict[str, object]]) -> str:
    lines: list[str] = []
    for item in test_regions[:3]:
        lines.append(
            f"- {item.get('node_id')} -> {item.get('file_path')}:{item.get('start_line')}-{item.get('end_line')} "
            f"({item.get('focus')})"
        )
    return "\n".join(lines)


def render_working_hypothesis(
    primary_regions: list[dict[str, object]],
    test_regions: list[dict[str, object]],
) -> str:
    if not primary_regions:
        return ""
    lines = [
        f"Primary edit site: {primary_regions[0].get('file_path')}:{primary_regions[0].get('start_line')}-{primary_regions[0].get('end_line')} ({primary_regions[0].get('focus')})",
    ]
    if len(primary_regions) > 1:
        supporting = ", ".join(
            f"{item.get('file_path')}:{item.get('start_line')}-{item.get('end_line')}"
            for item in primary_regions[1:3]
        )
        lines.append(f"Supporting regions: {supporting}")
    if test_regions:
        lines.append(
            "Expected behavior comes from: "
            + ", ".join(
                str(item.get('node_id'))
                for item in test_regions[:2]
            )
        )
    lines.append("Preferred next move: make the smallest plausible edit in the primary site, then run tests.")
    return "\n".join(lines)


def summarize_snippet_focus(content: str) -> str:
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith(("def ", "class ")):
            return stripped[:120]
    for line in content.splitlines():
        stripped = line.strip()
        if stripped:
            return stripped[:120]
    return "no focus"


def collect_primary_regions(ranked_docs: list[RankedDocument]) -> list[dict[str, object]]:
    regions: list[dict[str, object]] = []
    for doc in ranked_docs:
        if is_test_like_path(doc.relative_path):
            continue
        if not doc.snippets:
            continue
        snippet = doc.snippets[0]
        regions.append(
            {
                "file_path": doc.relative_path,
                "start_line": snippet.start_line,
                "end_line": snippet.end_line,
                "focus": summarize_snippet_focus(snippet.content),
            }
        )
        if len(regions) >= 3:
            break
    return regions


def split_identifier_safe(value: str) -> list[str]:
    return split_identifier(value.lower())


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered

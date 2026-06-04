from __future__ import annotations

from pathlib import Path

from repo_graph_pack.config import RetrievalConfig
from repo_graph_pack.retrieval.lexical import (
    IndexedDocument,
    RankedDocument,
    build_line_offsets,
    bm25_score,
    char_ngram_counter,
    counter_cosine_similarity,
    dedupe_preserve_order,
    extract_snippets_for_document,
    index_workspace,
    is_test_like_path,
    split_identifier,
    test_path_weight,
    tokenize_query,
)
from repo_graph_pack.retrieval.rerank import apply_path_reranking
from repo_graph_pack.schemas import ArtifactKind, RetrievedArtifact


def build_flat_hybrid_retrieval(
    task_text: str,
    workspace: Path,
    config: RetrievalConfig,
) -> list[RetrievedArtifact]:
    documents = index_workspace(workspace=workspace, config=config)
    query_tokens = tokenize_query(task_text)
    if not documents:
        return []

    ranked = rank_documents_hybrid(
        task_text=task_text,
        query_tokens=query_tokens,
        documents=documents,
        config=config,
    )

    artifacts: list[RetrievedArtifact] = []
    for doc in ranked[: config.final_context_k]:
        if not doc.snippets:
            continue
        for idx, span in enumerate(doc.snippets, start=1):
            artifacts.append(
                RetrievedArtifact(
                    artifact_id=f"hybrid:{doc.relative_path}:{idx}",
                    kind=ArtifactKind.SNIPPET,
                    file_path=doc.relative_path,
                    score=doc.score,
                    rationale=doc.rationale,
                    span=span,
                    metadata={"retriever": "hybrid_flat"},
                )
            )
    return artifacts


def rank_documents_hybrid(
    task_text: str,
    query_tokens: list[str],
    documents: list[IndexedDocument],
    config: RetrievalConfig,
) -> list[RankedDocument]:
    if not documents:
        return []

    doc_freq = build_doc_frequency(documents)
    avg_doc_len = sum(doc.length for doc in documents) / max(1, len(documents))

    lexical_scores: dict[str, float] = {}
    semantic_scores: dict[str, float] = {}
    path_hint_scores: dict[str, float] = {}

    query_ngrams = char_ngram_counter(task_text)
    path_query_tokens = dedupe_preserve_order(
        [token for query_token in query_tokens for token in split_identifier(query_token)]
    )

    for doc in documents:
        lexical_scores[doc.relative_path] = bm25_score(
            query_tokens=query_tokens,
            doc=doc,
            doc_freq=doc_freq,
            doc_count=len(documents),
            avg_doc_len=avg_doc_len,
            k1=config.bm25_k1,
            b=config.bm25_b,
        ) * test_path_weight(doc.relative_path, config.test_file_penalty)
        semantic_scores[doc.relative_path] = (
            counter_cosine_similarity(
                query_ngrams,
                char_ngram_counter(f"{doc.relative_path}\n{doc.text}"),
            )
            * config.hybrid_semantic_weight
            * test_path_weight(doc.relative_path, config.test_file_penalty)
        )
        path_hint_scores[doc.relative_path] = (
            path_overlap_score(path=doc.relative_path, query_tokens=path_query_tokens)
            * config.hybrid_path_weight
        )

    lexical_rank = rank_position_map(lexical_scores)
    semantic_rank = rank_position_map(semantic_scores)

    ranked: list[RankedDocument] = []
    for doc in documents:
        combined_score = reciprocal_rank_fusion(
            doc.relative_path,
            lexical_rank,
            semantic_rank,
            config.hybrid_rrf_k,
        ) + path_hint_scores[doc.relative_path]

        if combined_score <= 0.0:
            continue

        snippets = extract_snippets_for_document(
            doc=doc,
            query_tokens=query_tokens,
            line_window=config.excerpt_line_window,
            max_hits=config.excerpt_hits_per_file,
            semantic_query=task_text,
        )
        if not snippets:
            continue

        rationale = (
            "hybrid fusion of bm25 rank, character-ngram similarity, "
            f"and path overlap over task terms: {', '.join(query_tokens[:6])}"
        )
        ranked.append(
            RankedDocument(
                relative_path=doc.relative_path,
                score=round(combined_score, 6),
                snippets=snippets,
                rationale=rationale,
            )
        )

    ranked.sort(key=lambda item: (-item.score, item.relative_path))
    return apply_path_reranking(ranked, task_text=task_text, config=config)


def build_doc_frequency(documents: list[IndexedDocument]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for doc in documents:
        for token in set(doc.tokens):
            counts[token] = counts.get(token, 0) + 1
    return counts


def rank_position_map(scores: dict[str, float]) -> dict[str, int]:
    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    ranking: dict[str, int] = {}
    for position, (path, score) in enumerate(ordered, start=1):
        if score <= 0:
            continue
        ranking[path] = position
    return ranking


def reciprocal_rank_fusion(
    path: str,
    lexical_rank: dict[str, int],
    semantic_rank: dict[str, int],
    k: int,
) -> float:
    score = 0.0
    if path in lexical_rank:
        score += 1.0 / (k + lexical_rank[path])
    if path in semantic_rank:
        score += 1.0 / (k + semantic_rank[path])
    return score


def path_overlap_score(path: str, query_tokens: list[str]) -> float:
    path_tokens = dedupe_preserve_order(
        [token.lower() for chunk in path.split("/") for token in split_identifier(chunk.lower())]
    )
    if not path_tokens or not query_tokens:
        return 0.0
    overlap = len(set(path_tokens) & set(query_tokens))
    return overlap / max(len(set(query_tokens)), 1)

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from repo_graph_pack.config import RetrievalConfig
from repo_graph_pack.retrieval.rerank import apply_path_reranking
from repo_graph_pack.schemas import ArtifactKind, CodeSpan, RetrievedArtifact


TOKEN_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]{1,}")
DEFAULT_SKIP_DIRS = {
    ".git",
    ".artifacts",
    ".repo_graph_pack.patch",
    "__pycache__",
    ".venv",
    "node_modules",
    "references",
}
DEFAULT_SKIP_SUFFIXES = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tar",
    ".bz2",
    ".7z",
    ".woff",
    ".woff2",
    ".ttf",
    ".otf",
    ".mp3",
    ".mp4",
    ".mov",
    ".pyc",
}


@dataclass(slots=True)
class IndexedDocument:
    relative_path: str
    text: str
    tokens: list[str]
    token_counts: Counter[str]
    line_offsets: list[int]

    @property
    def length(self) -> int:
        return len(self.tokens)


@dataclass(slots=True)
class RankedDocument:
    relative_path: str
    score: float
    snippets: list[CodeSpan]
    rationale: str


def build_flat_lexical_retrieval(
    task_text: str,
    workspace: Path,
    config: RetrievalConfig,
) -> list[RetrievedArtifact]:
    documents = index_workspace(workspace=workspace, config=config)
    query_tokens = tokenize_query(task_text)
    if not documents or not query_tokens:
        return []

    ranked = rank_documents(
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
                    artifact_id=f"bm25:{doc.relative_path}:{idx}",
                    kind=ArtifactKind.SNIPPET,
                    file_path=doc.relative_path,
                    score=doc.score,
                    rationale=doc.rationale,
                    span=span,
                    metadata={"retriever": "bm25_flat"},
                )
            )
    return artifacts


def tokenize_query(text: str) -> list[str]:
    tokens = expand_identifier_tokens(
        [match.group(0).lower() for match in TOKEN_PATTERN.finditer(text)]
    )
    filtered = [token for token in tokens if len(token) >= 2]
    return dedupe_preserve_order(filtered)


def index_workspace(workspace: Path, config: RetrievalConfig) -> list[IndexedDocument]:
    documents: list[IndexedDocument] = []
    for path in workspace.rglob("*"):
        if not path.is_file():
            continue
        if should_skip_path(workspace, path):
            continue
        try:
            raw_text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        text = raw_text[: config.max_file_chars]
        tokens = tokenize_document(path=path, workspace=workspace, text=text)
        if not tokens:
            continue
        documents.append(
            IndexedDocument(
                relative_path=str(path.relative_to(workspace)),
                text=text,
                tokens=tokens,
                token_counts=Counter(tokens),
                line_offsets=build_line_offsets(text),
            )
        )
    return documents


def should_skip_path(workspace: Path, path: Path) -> bool:
    rel_parts = path.relative_to(workspace).parts
    if any(part in DEFAULT_SKIP_DIRS for part in rel_parts):
        return True
    if path.name in DEFAULT_SKIP_DIRS:
        return True
    if path.suffix.lower() in DEFAULT_SKIP_SUFFIXES:
        return True
    return False


def tokenize_document(path: Path, workspace: Path, text: str) -> list[str]:
    path_tokens = expand_identifier_tokens(
        [token.lower() for token in TOKEN_PATTERN.findall(str(path.relative_to(workspace)))]
    )
    text_tokens = expand_identifier_tokens(
        [token.lower() for token in TOKEN_PATTERN.findall(text)]
    )
    return path_tokens + text_tokens


def rank_documents(
    task_text: str,
    query_tokens: list[str],
    documents: list[IndexedDocument],
    config: RetrievalConfig,
) -> list[RankedDocument]:
    doc_freq: Counter[str] = Counter()
    for doc in documents:
        for token in set(doc.tokens):
            doc_freq[token] += 1

    avg_doc_len = sum(doc.length for doc in documents) / max(1, len(documents))
    ranked: list[RankedDocument] = []
    for doc in documents:
        score = bm25_score(
            query_tokens=query_tokens,
            doc=doc,
            doc_freq=doc_freq,
            doc_count=len(documents),
            avg_doc_len=avg_doc_len,
            k1=config.bm25_k1,
            b=config.bm25_b,
        )
        score *= test_path_weight(doc.relative_path, config.test_file_penalty)
        if score <= 0:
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
        ranked.append(
            RankedDocument(
                relative_path=doc.relative_path,
                score=round(score, 6),
                snippets=snippets,
                rationale=f"bm25 lexical match over task terms: {', '.join(query_tokens[:6])}",
            )
        )
    ranked.sort(key=lambda item: (-item.score, item.relative_path))
    return apply_path_reranking(ranked, task_text=task_text, config=config)


def bm25_score(
    query_tokens: list[str],
    doc: IndexedDocument,
    doc_freq: Counter[str],
    doc_count: int,
    avg_doc_len: float,
    k1: float,
    b: float,
) -> float:
    score = 0.0
    for token in query_tokens:
        tf = doc.token_counts.get(token, 0)
        if tf == 0:
            continue
        df = doc_freq.get(token, 0)
        if df == 0:
            continue
        idf = math.log(1.0 + (doc_count - df + 0.5) / (df + 0.5))
        denom = tf + k1 * (1.0 - b + b * (doc.length / max(avg_doc_len, 1.0)))
        score += idf * (tf * (k1 + 1.0)) / denom
    return score


def extract_snippets_for_document(
    doc: IndexedDocument,
    query_tokens: list[str],
    line_window: int,
    max_hits: int,
    semantic_query: str | None = None,
) -> list[CodeSpan]:
    lines = doc.text.splitlines()
    if not lines:
        return []

    hit_lines: list[int] = []
    lowered_lines = [line.lower() for line in lines]
    for idx, line in enumerate(lowered_lines, start=1):
        if any(token in line for token in query_tokens):
            hit_lines.append(idx)
        if len(hit_lines) >= max_hits:
            break

    if not hit_lines:
        hit_lines = rank_semantic_line_hits(
            doc=doc,
            semantic_query=semantic_query or "",
            max_hits=max_hits,
        ) or [1]

    intervals = merge_intervals(
        [
            (
                max(1, line_no - line_window // 2),
                min(len(lines), line_no + line_window // 2),
            )
            for line_no in hit_lines
        ]
    )

    snippets: list[CodeSpan] = []
    for start, end in intervals[:max_hits]:
        content = "\n".join(lines[start - 1 : end])
        snippets.append(
            CodeSpan(
                file_path=doc.relative_path,
                start_line=start,
                end_line=end,
                content=content,
            )
        )
    return snippets


def merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not intervals:
        return []
    ordered = sorted(intervals)
    merged: list[tuple[int, int]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + 1:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def build_line_offsets(text: str) -> list[int]:
    offsets = [0]
    for index, char in enumerate(text):
        if char == "\n":
            offsets.append(index + 1)
    return offsets


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


def expand_identifier_tokens(tokens: list[str]) -> list[str]:
    expanded: list[str] = []
    for token in tokens:
        expanded.append(token)
        expanded.extend(split_identifier(token))
    return dedupe_preserve_order(expanded)


def split_identifier(token: str) -> list[str]:
    parts: list[str] = []
    for chunk in token.split("_"):
        if not chunk:
            continue
        camel_parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z]|$)|\d+", chunk)
        lowered = [part.lower() for part in camel_parts if len(part) >= 2]
        if lowered:
            parts.extend(lowered)
        elif len(chunk) >= 2:
            parts.append(chunk.lower())
    return dedupe_preserve_order(parts)


def test_path_weight(path: str, penalty: float) -> float:
    return penalty if is_test_like_path(path) else 1.0


def is_test_like_path(path: str) -> bool:
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    return (
        "/test/" in lowered
        or "/tests/" in lowered
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_tests.py")
        or name.endswith("spec.ts")
        or name.endswith("spec.tsx")
        or name.endswith("spec.js")
        or name.endswith("spec.jsx")
    )


def rank_semantic_line_hits(
    doc: IndexedDocument,
    semantic_query: str,
    max_hits: int,
) -> list[int]:
    if not semantic_query.strip():
        return []
    query_counter = char_ngram_counter(semantic_query)
    if not query_counter:
        return []

    scored: list[tuple[float, int]] = []
    for index, line in enumerate(doc.text.splitlines(), start=1):
        similarity = counter_cosine_similarity(query_counter, char_ngram_counter(line))
        if similarity > 0.0:
            scored.append((similarity, index))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [line_no for _, line_no in scored[:max_hits]]


def char_ngram_counter(text: str, n: int = 3) -> Counter[str]:
    normalized = " ".join(text.lower().split())
    if len(normalized) < n:
        return Counter({normalized: 1}) if normalized else Counter()
    return Counter(normalized[index : index + n] for index in range(len(normalized) - n + 1))


def counter_cosine_similarity(left: Counter[str], right: Counter[str]) -> float:
    if not left or not right:
        return 0.0
    intersection = set(left) & set(right)
    numerator = sum(left[token] * right[token] for token in intersection)
    left_norm = math.sqrt(sum(value * value for value in left.values()))
    right_norm = math.sqrt(sum(value * value for value in right.values()))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return numerator / (left_norm * right_norm)

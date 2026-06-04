from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from repo_graph_pack.config import RetrievalConfig


SOURCE_SUFFIXES = {
    ".py",
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".java",
    ".go",
    ".rs",
    ".rb",
    ".php",
    ".kt",
    ".swift",
    ".c",
    ".cc",
    ".cpp",
    ".h",
    ".hpp",
    ".cs",
}
DOC_SUFFIXES = {".md", ".rst", ".txt", ".ipynb"}


def apply_path_reranking(
    docs: list[Any],
    task_text: str,
    config: RetrievalConfig,
) -> list[Any]:
    reranked: list[Any] = []
    for doc in docs:
        multiplier, reason = path_multiplier(
            path=doc.relative_path,
            task_text=task_text,
            config=config,
        )
        bonus = path_token_overlap_bonus(doc.relative_path, task_text)
        new_score = round((doc.score * multiplier) + bonus, 6)
        reranked.append(
            replace(
                doc,
                score=new_score,
                rationale=f"{doc.rationale}; reranked via {reason}; overlap_bonus={bonus:.4f}",
            )
        )
    reranked.sort(key=lambda item: (-item.score, item.relative_path))
    return reranked


def path_multiplier(
    path: str,
    task_text: str,
    config: RetrievalConfig,
) -> tuple[float, str]:
    category = categorize_path(path)
    task_lower = task_text.lower()
    docs_task = is_docs_or_examples_task(task_lower)
    test_friendly = mentions_tests_or_fixtures(task_lower)

    if docs_task:
        weights = {
            "source": 1.0,
            "test": 0.9,
            "docs": 1.25,
            "example": 1.1,
            "meta": 0.55,
            "other": 0.85,
        }
    else:
        weights = {
            "source": 1.35,
            "test": 0.95 if test_friendly else config.test_file_penalty,
            "docs": 0.18,
            "example": 0.12,
            "meta": 0.08,
            "other": 0.75,
        }

    extension = Path(path).suffix.lower()
    extension_weight = 1.0
    if extension in SOURCE_SUFFIXES:
        extension_weight = 1.1
    elif extension in DOC_SUFFIXES:
        extension_weight = 0.6 if not docs_task else 1.0

    multiplier = weights.get(category, 0.75) * extension_weight
    return multiplier, f"category={category}, ext={extension or 'none'}"


def categorize_path(path: str) -> str:
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    if lowered.startswith(".github/") or "/.github/" in lowered:
        return "meta"
    if "/doc/" in lowered or lowered.startswith("doc/") or "/docs/" in lowered or lowered.startswith("docs/"):
        return "docs"
    if "/example/" in lowered or lowered.startswith("example/") or "/examples/" in lowered or lowered.startswith("examples/"):
        return "example"
    if "/test/" in lowered or "/tests/" in lowered or name.startswith("test_") or name.endswith("_test.py") or name.endswith("_tests.py"):
        return "test"
    extension = Path(path).suffix.lower()
    if extension in SOURCE_SUFFIXES:
        return "source"
    return "other"


def path_token_overlap_bonus(path: str, task_text: str) -> float:
    path_tokens = dedupe_preserve_order(
        token.lower()
        for chunk in path.split("/")
        for token in split_identifier(chunk.lower())
    )
    query_tokens = dedupe_preserve_order(
        token.lower()
        for token in task_text.replace("/", " ").replace("`", " ").split()
        if len(token) >= 3
    )
    overlap = len(set(path_tokens) & set(query_tokens))
    return overlap * 0.05


def is_docs_or_examples_task(task_lower: str) -> bool:
    markers = (
        "documentation",
        "document",
        "tutorial",
        "guide",
        "example",
        "readme",
        "docstring",
    )
    return any(marker in task_lower for marker in markers)


def mentions_tests_or_fixtures(task_lower: str) -> bool:
    markers = (
        "test",
        "tests/",
        "fixture",
        "fixtures",
        "pytest",
        "invalid_urls.txt",
        "valid_urls.txt",
    )
    return any(marker in task_lower for marker in markers)


def dedupe_preserve_order(values: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for value in values:
        if value in seen:
            continue
        seen.add(value)
        ordered.append(value)
    return ordered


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

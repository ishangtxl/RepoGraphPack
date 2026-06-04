from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from repo_graph_pack.benchmarks.common import extract_test_commands
from repo_graph_pack.eval.task import TaskInstance
from repo_graph_pack.graph.schema import GraphEdge, GraphEdgeKind, GraphNode, GraphNodeKind, RepoGraph
from repo_graph_pack.retrieval.lexical import dedupe_preserve_order, split_identifier, tokenize_query


BACKTICK_PATTERN = re.compile(r"`([^`]+)`")
PYTEST_PATH_PATTERN = re.compile(r"([A-Za-z0-9_./-]+\.py)(?:::[^\s]+)?")
HTML_COMMENT_PATTERN = re.compile(r"<!--.*?-->", re.DOTALL)
FENCED_CODE_PATTERN = re.compile(r"```.*?```", re.DOTALL)
URL_PATTERN = re.compile(r"https?://\S+")
TASK_GRAPH_STOPWORDS = {
    "additional",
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
    "docs",
    "feature",
    "github",
    "guidelines",
    "hidden",
    "http",
    "https",
    "issue",
    "main",
    "md",
    "our",
    "please",
    "remove",
    "repository",
    "request",
    "submit",
    "template",
    "them",
    "this",
    "when",
    "your",
}
SYMBOL_HINT_LITERAL_TOKENS = {"false", "nan", "none", "null", "true"}


@dataclass(slots=True)
class TaskGraph:
    graph: RepoGraph
    query_tokens: list[str]
    symbol_hints: list[str]
    test_targets: list[str]
    repo_tokens: list[str]
    test_source_prefixes: list[str]


def build_task_graph(task: TaskInstance) -> TaskGraph:
    graph = RepoGraph()
    repo_tokens = repo_slug_tokens(task.repo)
    cleaned_text = sanitize_problem_statement(task.problem_statement)
    query_tokens = filter_task_query_tokens(
        tokenize_query(cleaned_text),
        repo_tokens=repo_tokens,
    )
    symbol_hints = extract_symbol_hints(
        cleaned_text,
        repo_tokens=repo_tokens,
    )
    test_targets = extract_test_target_paths(extract_test_commands(task))
    test_source_prefixes = source_prefixes_for_test_targets(test_targets)

    for token in query_tokens:
        graph.add_node(GraphNode(node_id=term_node_id(token), kind=GraphNodeKind.TERM, label=token))
    for symbol in symbol_hints:
        symbol_id = term_node_id(symbol.lower())
        if symbol_id not in graph.nodes:
            graph.add_node(GraphNode(node_id=symbol_id, kind=GraphNodeKind.TERM, label=symbol))
    for target in test_targets:
        graph.add_node(
            GraphNode(
                node_id=test_node_id(target),
                kind=GraphNodeKind.TEST,
                label=target,
                metadata={"file_path": target},
            )
        )

    for target in test_targets:
        for token in tokens_for_target(target):
            if term_node_id(token) in graph.nodes:
                graph.add_edge(
                    GraphEdge(
                        source_id=test_node_id(target),
                        target_id=term_node_id(token),
                        kind=GraphEdgeKind.TERM_MATCH,
                        weight=1.0,
                    )
                )

    return TaskGraph(
        graph=graph,
        query_tokens=query_tokens,
        symbol_hints=symbol_hints,
        test_targets=test_targets,
        repo_tokens=repo_tokens,
        test_source_prefixes=test_source_prefixes,
    )


def extract_symbol_hints(
    text: str,
    repo_tokens: list[str] | None = None,
) -> list[str]:
    hints: list[str] = []
    for match in BACKTICK_PATTERN.finditer(text):
        candidate = match.group(1).strip()
        if candidate and " " not in candidate and is_informative_symbol_hint(candidate, repo_tokens or []):
            hints.append(candidate)
    return dedupe_preserve_order(hints)


def extract_test_target_paths(commands: list[str]) -> list[str]:
    targets: list[str] = []
    for command in commands:
        for match in PYTEST_PATH_PATTERN.finditer(command):
            targets.append(match.group(1))
    return dedupe_preserve_order(targets)


def tokens_for_target(target: str) -> list[str]:
    tokens: list[str] = []
    for chunk in target.split("/"):
        stem = chunk.rsplit(".", 1)[0]
        if len(stem) >= 2:
            lowered = stem.lower()
            tokens.append(lowered)
            tokens.extend(split_identifier(lowered))
    return dedupe_preserve_order(token for token in tokens if token not in {"tests", "test"})


def term_node_id(token: str) -> str:
    return f"term:{token.lower()}"


def test_node_id(target: str) -> str:
    return f"test:{target}"


def sanitize_problem_statement(text: str) -> str:
    cleaned = HTML_COMMENT_PATTERN.sub(" ", text)
    cleaned = FENCED_CODE_PATTERN.sub(" ", cleaned)
    cleaned = URL_PATTERN.sub(" ", cleaned)
    return " ".join(cleaned.split())


def repo_slug_tokens(repo: str) -> list[str]:
    tokens: list[str] = []
    for chunk in repo.replace("-", "_").split("/"):
        lowered = chunk.lower().strip()
        if not lowered:
            continue
        tokens.append(lowered)
        tokens.extend(split_identifier(lowered))
    return dedupe_preserve_order(token for token in tokens if len(token) >= 2)


def filter_task_query_tokens(
    tokens: list[str],
    repo_tokens: list[str],
) -> list[str]:
    ignored = set(TASK_GRAPH_STOPWORDS) | set(repo_tokens)
    return dedupe_preserve_order(
        token
        for token in tokens
        if len(token) >= 3 and token not in ignored
    )


def is_informative_symbol_hint(
    candidate: str,
    repo_tokens: list[str],
) -> bool:
    lowered = candidate.lower()
    if lowered in SYMBOL_HINT_LITERAL_TOKENS:
        return False
    if lowered in set(repo_tokens):
        return False
    if all(char in "._-" for char in lowered):
        return False
    return True


def source_prefixes_for_test_targets(test_targets: list[str]) -> list[str]:
    prefixes: list[str] = []
    for target in test_targets:
        parts = list(Path(target).parts)
        if not parts:
            continue
        prefix_parts = parts[:-1]
        for marker in ("tests", "test"):
            if marker in parts:
                prefix_parts = parts[: parts.index(marker)]
                break
        if len(prefix_parts) < 2:
            continue
        prefixes.append("/".join(prefix_parts))
    return dedupe_preserve_order(prefixes)

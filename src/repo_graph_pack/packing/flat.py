from __future__ import annotations

from repo_graph_pack.config import RetrievalConfig, TokenBudgetConfig
from repo_graph_pack.schemas import ContextSection, RetrievedArtifact


def build_flat_context_sections(
    task_text: str,
    artifacts: list[RetrievedArtifact],
    budget: TokenBudgetConfig,
    retrieval_label: str = "Flat lexical retrieval",
    retrieval_purpose: str = "Flat ranked file list from retrieval.",
    context_purpose: str = "Flat retrieved snippets without graph structure.",
) -> list[ContextSection]:
    summary_lines = [
        f"{retrieval_label} results:",
    ]
    for artifact in unique_file_artifacts(artifacts):
        summary_lines.append(
            f"- {artifact.file_path} (score={artifact.score:.4f})"
        )

    sections: list[ContextSection] = [
        ContextSection(
            title="Task",
            purpose="Issue statement for the coding task.",
            body=task_text,
        )
    ]

    if artifacts:
        sections.append(
            ContextSection(
                title="Retrieved Files",
                purpose=retrieval_purpose,
                body="\n".join(summary_lines),
                source_artifact_ids=[artifact.artifact_id for artifact in unique_file_artifacts(artifacts)],
            )
        )

    max_chars = budget.excerpt_tokens * 4
    used_chars = 0
    excerpt_blocks: list[str] = []
    source_ids: list[str] = []
    for artifact in artifacts:
        if artifact.span is None:
            continue
        block = (
            f"FILE: {artifact.file_path}\n"
            f"LINES: {artifact.span.start_line}-{artifact.span.end_line}\n"
            f"SCORE: {artifact.score:.4f}\n"
            "CODE:\n"
            f"{artifact.span.content}\n"
        )
        if used_chars and used_chars + len(block) > max_chars:
            break
        excerpt_blocks.append(block)
        source_ids.append(artifact.artifact_id)
        used_chars += len(block)

    if excerpt_blocks:
        sections.append(
            ContextSection(
                title="Flat Retrieved Context",
                purpose=context_purpose,
                body="\n---\n".join(excerpt_blocks),
                source_artifact_ids=source_ids,
            )
        )
    return sections


def flatten_sections_to_text(sections: list[ContextSection]) -> str:
    blocks: list[str] = []
    for section in sections:
        blocks.append(
            f"[{section.title}]\n"
            f"Purpose: {section.purpose}\n"
            f"{section.body}"
        )
    return "\n\n".join(blocks)


def unique_file_artifacts(artifacts: list[RetrievedArtifact]) -> list[RetrievedArtifact]:
    ordered: list[RetrievedArtifact] = []
    seen: set[str] = set()
    for artifact in artifacts:
        if artifact.file_path in seen:
            continue
        seen.add(artifact.file_path)
        ordered.append(artifact)
    return ordered


def select_injected_artifacts(
    task_text: str,
    artifacts: list[RetrievedArtifact],
    config: RetrievalConfig,
) -> tuple[list[RetrievedArtifact], dict[str, str | bool | int]]:
    grouped: dict[str, list[RetrievedArtifact]] = {}
    for artifact in artifacts:
        grouped.setdefault(artifact.file_path, []).append(artifact)

    ranked_files = sorted(
        grouped.items(),
        key=lambda item: (-max(artifact.score for artifact in item[1]), item[0]),
    )
    if not ranked_files:
        return [], {
            "gate_triggered": False,
            "selected_file_count": 0,
            "selected_snippet_count": 0,
            "gate_reason": "no_artifacts",
        }

    gate_triggered = False
    gate_reason = "standard_selection"
    max_files = config.max_injected_files
    if should_use_local_gate(task_text, ranked_files, config):
        gate_triggered = True
        gate_reason = "dominant_local_file"
        max_files = 1

    selected: list[RetrievedArtifact] = []
    for _, file_artifacts in ranked_files[:max_files]:
        ordered_artifacts = sorted(file_artifacts, key=lambda artifact: -artifact.score)
        selected.extend(ordered_artifacts[: config.max_snippets_per_file])

    return selected, {
        "gate_triggered": gate_triggered,
        "selected_file_count": len({artifact.file_path for artifact in selected}),
        "selected_snippet_count": len(selected),
        "gate_reason": gate_reason,
    }


def should_use_local_gate(
    task_text: str,
    ranked_files: list[tuple[str, list[RetrievedArtifact]]],
    config: RetrievalConfig,
) -> bool:
    if not config.enable_local_retrieval_gate:
        return False
    if not ranked_files:
        return False
    if is_broad_scope_task(task_text):
        return False

    top_path, top_artifacts = ranked_files[0]
    if is_test_like_path(top_path):
        return False

    top_score = max(artifact.score for artifact in top_artifacts)
    if top_score <= 0:
        return False
    if len(ranked_files) == 1:
        return True

    second_score = max(artifact.score for artifact in ranked_files[1][1])
    if second_score <= 0:
        return True
    return top_score >= second_score * config.local_gate_score_ratio


def is_broad_scope_task(task_text: str) -> bool:
    lowered = task_text.lower()
    broad_markers = (
        "end-to-end",
        "complete flow",
        "all files",
        "entire",
        "architecture",
        "system",
        "cross-file",
        "cross cutting",
        "which files",
        "map the complete",
        "full flow",
        "full architecture",
        "evaluate the current",
    )
    return any(marker in lowered for marker in broad_markers)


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

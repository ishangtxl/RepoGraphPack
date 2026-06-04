from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

from repo_graph_pack.eval.task import EvaluationResult, TaskInstance
from repo_graph_pack.eval.trajectory import build_contextbench_prediction
from repo_graph_pack.schemas import PreparedContext, RetrievedArtifact


TEXT_FILE_SUFFIXES = {
    ".cfg",
    ".css",
    ".ini",
    ".js",
    ".json",
    ".jsx",
    ".md",
    ".py",
    ".rst",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".yaml",
    ".yml",
}
REPO_TEXT_SKIP_PARTS = {
    ".artifacts",
    ".cache",
    ".git",
    ".hg",
    ".mypy_cache",
    ".nox",
    ".pytest_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "site-packages",
    "venv",
}


def build_evaluation_bundle(
    task: TaskInstance,
    prepared_context: PreparedContext,
    result: EvaluationResult,
) -> dict[str, Any]:
    bundle = {
        "task": _to_jsonable(task),
        "prepared_context": _to_jsonable(prepared_context),
        "run_record": _to_jsonable(result.run_record),
        "evaluation": {
            "task_id": result.task_id,
            "benchmark_name": result.benchmark_name,
            "condition_name": result.condition_name,
            "resolved": result.resolved,
            "tests_passed": result.tests_passed,
            "workspace": str(result.workspace),
            "metrics": result.metrics,
            "notes": result.notes,
            "metadata": result.metadata,
        },
    }
    if task.benchmark_name == "contextbench":
        bundle["contextbench_prediction"] = build_contextbench_prediction(
            task=task,
            prepared_context=prepared_context,
            run_record=result.run_record,
        )
    return bundle


def write_evaluation_bundle(
    task: TaskInstance,
    prepared_context: PreparedContext,
    result: EvaluationResult,
    output_path: Path,
) -> Path:
    bundle = build_evaluation_bundle(
        task=task,
        prepared_context=prepared_context,
        result=result,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(bundle, default=_json_default, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return output_path


def build_context_report_markdown(
    task: TaskInstance,
    prepared_context: PreparedContext,
    result: EvaluationResult,
) -> str:
    repo_stats = estimate_workspace_text_stats(result.workspace)
    injected_chars = len(prepared_context.injected_text)
    injected_tokens = estimate_tokens(injected_chars)
    repo_tokens = repo_stats["estimated_tokens"]
    compression = round(repo_tokens / injected_tokens, 2) if injected_tokens else 0

    lines: list[str] = [
        f"# Context Report: {task.task_id}",
        "",
        "## Run",
        "",
        f"- Benchmark: `{task.benchmark_name}`",
        f"- Condition: `{result.condition_name}`",
        f"- Model: `{result.run_record.model_name}`",
        f"- Repo: `{task.repo}`",
        f"- Base commit: `{task.base_commit}`",
        f"- Resolved: `{result.resolved}`",
        f"- Tests passed: `{result.tests_passed}`",
        "",
        "## Context Accounting",
        "",
        f"- Sections injected: `{len(prepared_context.sections)}`",
        f"- Retrieved artifacts: `{len(prepared_context.retrieved_artifacts)}`",
        f"- Retrieved files: `{len({artifact.file_path for artifact in prepared_context.retrieved_artifacts})}`",
        f"- Injected chars: `{injected_chars}`",
        f"- Injected tokens estimate: `{injected_tokens}`",
        f"- Full repo chars estimate: `{repo_stats['estimated_chars']}`",
        f"- Full repo tokens estimate: `{repo_tokens}`",
        f"- Full repo files counted: `{repo_stats['file_count']}`",
        f"- Approx compression ratio: `{compression}x`",
        "",
        "## Token Budget Breakdown",
        "",
        f"- Task statement chars: `{len(task.problem_statement)}`",
        f"- Task statement tokens estimate: `{estimate_tokens(len(task.problem_statement))}`",
        f"- Retrieved snippet chars: `{sum_artifact_span_chars(prepared_context.retrieved_artifacts)}`",
        f"- Retrieved snippet tokens estimate: `{sum_artifact_span_tokens(prepared_context.retrieved_artifacts)}`",
        f"- Injected context tokens estimate: `{injected_tokens}`",
        f"- Full repo tokens estimate: `{repo_tokens}`",
        f"- Compression ratio formula: `full_repo_tokens / injected_context_tokens`",
        "",
    ]

    if prepared_context.metadata:
        lines.extend(["## Context Metadata", ""])
        for key in sorted(prepared_context.metadata):
            value = prepared_context.metadata[key]
            if key == "ranking_debug":
                value = summarize_ranking_debug(value)
            lines.append(f"- `{key}`: {format_report_value(value)}")
        lines.append("")

    lines.extend([
        "## Evidence Legend",
        "",
        "- `direct_snippet`: selected text was extracted directly from a repository file.",
        "- `lexical`: ranked by BM25-style lexical matching.",
        "- `hybrid`: ranked by hybrid lexical/path/semantic-style scoring.",
        "- `symbol_match`: ranked with AST symbol evidence from task hints or token overlap.",
        "- `call_graph`: ranked with call-neighborhood evidence.",
        "- `line_anchor`: selected snippet lines were anchored by task terms or AST symbol spans.",
        "- `test_locality`: ranked with test path/import/locality evidence.",
        "- `path_signal`: ranked with path token or path locality evidence.",
        "- `utility_penalty`: generic utility/god-node dampening was applied.",
        "",
        "## Selected Evidence",
        "",
    ])
    if prepared_context.retrieved_artifacts:
        lines.extend([
            "| # | Label | Evidence | File | Lines | Score | Snippet tokens | Rationale |",
            "|---:|---|---|---|---|---:|---:|---|",
        ])
        for index, artifact in enumerate(prepared_context.retrieved_artifacts, start=1):
            span = artifact.span
            lines_value = f"{span.start_line}-{span.end_line}" if span else ""
            snippet_tokens = estimate_tokens(len(span.content)) if span else 0
            rationale = artifact.rationale or ""
            anchor_reason = artifact_anchor_reason(artifact)
            if anchor_reason:
                rationale = f"{rationale}; line_anchor:{anchor_reason}" if rationale else f"line_anchor:{anchor_reason}"
            lines.append(
                "| "
                + " | ".join(
                    [
                        str(index),
                        escape_table(evidence_label(artifact)),
                        escape_table(", ".join(evidence_tags(artifact))),
                        f"`{escape_table(artifact.file_path)}`",
                        escape_table(lines_value),
                        f"{artifact.score:.4f}",
                        str(snippet_tokens),
                        escape_table(rationale),
                    ]
                )
                + " |"
            )
    else:
        lines.append("_No selected artifacts._")
    lines.append("")

    lines.extend(["## Sections", ""])
    for index, section in enumerate(prepared_context.sections, start=1):
        lines.append(f"### {index}. {section.title}")
        lines.append("")
        lines.append(f"- Purpose: {section.purpose}")
        if section.source_artifact_ids:
            lines.append("- Source artifacts: " + ", ".join(f"`{item}`" for item in section.source_artifact_ids))
        lines.append(f"- Body chars: `{len(section.body)}`")
        lines.append(f"- Body tokens estimate: `{estimate_tokens(len(section.body))}`")
        lines.append("")

    lines.extend(["## Repair Signals", ""])
    lines.append(f"- Patch nonempty: `{bool(result.run_record.patch_text.strip())}`")
    lines.append(f"- Patch chars: `{len(result.run_record.patch_text)}`")
    lines.append(f"- Patch applied: `{result.run_record.patch_applied}`")
    lines.append(f"- Total input tokens: `{result.run_record.total_input_tokens}`")
    lines.append(f"- Total output tokens: `{result.run_record.total_output_tokens}`")
    lines.append(f"- Tool calls: `{sum(len(turn.tool_calls) for turn in result.run_record.turns)}`")
    if result.notes:
        lines.append("- Notes: " + "; ".join(result.notes))
    if result.metadata.get("test_commands"):
        failed = [
            item for item in result.metadata.get("test_commands", [])
            if int(item.get("returncode", 0) or 0) != 0
        ]
        lines.append(f"- Test commands: `{len(result.metadata['test_commands'])}`")
        lines.append(f"- Failed test commands: `{len(failed)}`")
    lines.append("")
    return "\n".join(lines)


def write_context_report(
    task: TaskInstance,
    prepared_context: PreparedContext,
    result: EvaluationResult,
    output_path: Path,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        build_context_report_markdown(
            task=task,
            prepared_context=prepared_context,
            result=result,
        ),
        encoding="utf-8",
    )
    return output_path


def estimate_workspace_text_stats(
    workspace: Path,
    max_files: int = 5000,
    max_bytes_per_file: int = 200_000,
    max_total_chars: int = 20_000_000,
) -> dict[str, int | bool]:
    estimated_chars = 0
    file_count = 0
    truncated = False
    if not workspace.exists():
        return {"estimated_chars": 0, "estimated_tokens": 0, "file_count": 0, "truncated": False}

    for path in workspace.rglob("*"):
        if file_count >= max_files or estimated_chars >= max_total_chars:
            truncated = True
            break
        if not path.is_file() or should_skip_repo_text_file(workspace, path):
            continue
        try:
            size = path.stat().st_size
        except OSError:
            continue
        estimated_chars += min(size, max_bytes_per_file)
        file_count += 1
        if size > max_bytes_per_file:
            truncated = True

    return {
        "estimated_chars": estimated_chars,
        "estimated_tokens": estimate_tokens(estimated_chars),
        "file_count": file_count,
        "truncated": truncated,
    }


def should_skip_repo_text_file(workspace: Path, path: Path) -> bool:
    try:
        relative = path.relative_to(workspace)
    except ValueError:
        return True
    if any(part in REPO_TEXT_SKIP_PARTS for part in relative.parts):
        return True
    return path.suffix.lower() not in TEXT_FILE_SUFFIXES


def estimate_tokens(char_count: int) -> int:
    return max(0, round(char_count / 4))


def sum_artifact_span_chars(artifacts: list[RetrievedArtifact]) -> int:
    return sum(len(artifact.span.content) for artifact in artifacts if artifact.span)


def sum_artifact_span_tokens(artifacts: list[RetrievedArtifact]) -> int:
    return estimate_tokens(sum_artifact_span_chars(artifacts))


def evidence_label(artifact: RetrievedArtifact) -> str:
    retriever = str(artifact.metadata.get("retriever") or "")
    text = f"{artifact.artifact_id} {artifact.rationale} {artifact.file_path}".lower()
    labels: list[str] = []
    if retriever:
        labels.append(retriever)
    if artifact.kind:
        labels.append(str(artifact.kind))
    if "symbol" in text:
        labels.append("symbol")
    if "call" in text:
        labels.append("call")
    if "test" in text or artifact.file_path.startswith("test"):
        labels.append("test")
    return ", ".join(dict.fromkeys(labels)) or "retrieved"


def evidence_tags(artifact: RetrievedArtifact) -> list[str]:
    span_metadata = artifact.span.metadata if artifact.span else {}
    text_parts = [
        artifact.artifact_id,
        artifact.rationale,
        artifact.file_path,
        str(artifact.metadata.get("retriever") or ""),
        str(artifact.metadata.get("snippet_anchor_reason") or ""),
        str(span_metadata.get("snippet_anchor_reason") or ""),
        " ".join(str(item) for item in artifact.metadata.get("evidence_reasons", []) or []),
        " ".join(str(item) for item in artifact.metadata.get("rank_reasons", []) or []),
    ]
    text = " ".join(text_parts).lower()
    tags: list[str] = []
    if artifact.span:
        tags.append("direct_snippet")
    retriever = str(artifact.metadata.get("retriever") or "").lower()
    if retriever == "bm25_flat" or artifact.artifact_id.startswith("bm25:"):
        tags.append("lexical")
    if retriever == "hybrid_flat" or artifact.artifact_id.startswith("hybrid:"):
        tags.append("hybrid")
    if any(marker in text for marker in ("exact_", "partial:", "symbol", "token_overlap:")):
        tags.append("symbol_match")
    if any(marker in text for marker in ("call_callee:", "call_caller:", "call edge", " call ")):
        tags.append("call_graph")
    if "snippet_anchor_reason" in artifact.metadata or "snippet_anchor_reason" in span_metadata:
        tags.append("line_anchor")
    if "test target:" in text or "test neighbor:" in text or "test" in text:
        tags.append("test_locality")
    if "path token:" in text or "path locality" in text or "path" in text:
        tags.append("path_signal")
    if "utility_graph_penalty" in text:
        tags.append("utility_penalty")
    return list(dict.fromkeys(tags)) or ["retrieved"]


def artifact_anchor_reason(artifact: RetrievedArtifact) -> str:
    reason = artifact.metadata.get("snippet_anchor_reason")
    if reason:
        return str(reason)
    if artifact.span and artifact.span.metadata.get("snippet_anchor_reason"):
        return str(artifact.span.metadata["snippet_anchor_reason"])
    return ""


def summarize_ranking_debug(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    summary: dict[str, Any] = {}
    for key in ["symbol_hints", "top_files", "top_matched_symbols"]:
        if key in value:
            summary[key] = value[key]
    return summary or {"available": True}


def format_report_value(value: Any, max_chars: int = 500) -> str:
    if isinstance(value, (dict, list)):
        text = json.dumps(value, ensure_ascii=True, sort_keys=True)
    else:
        text = str(value)
    text = text.replace("\n", " ")
    if len(text) > max_chars:
        return text[: max_chars - 3] + "..."
    return text


def escape_table(value: str) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")[:500]


def _to_jsonable(value: Any) -> Any:
    return json.loads(json.dumps(value, default=_json_default, ensure_ascii=True))


def _json_default(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, set):
        return sorted(value)
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if hasattr(value, "__dict__"):
        return value.__dict__
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")

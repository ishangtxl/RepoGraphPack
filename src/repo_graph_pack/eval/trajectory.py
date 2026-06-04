from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from repo_graph_pack.eval.task import EvaluationResult, TaskInstance
from repo_graph_pack.schemas import PreparedContext, RetrievedArtifact, RunRecord


def build_contextbench_prediction(
    task: TaskInstance,
    prepared_context: PreparedContext,
    run_record: RunRecord,
) -> dict[str, Any]:
    artifact_index = {
        artifact.artifact_id: artifact for artifact in run_record.retrieved_artifacts
    }
    pred_steps: list[dict[str, Any]] = []

    initial_artifacts = _dedupe_artifacts(prepared_context.retrieved_artifacts)
    if initial_artifacts:
        pred_steps.append(_artifacts_to_step(initial_artifacts))

    for turn in sorted(run_record.turns, key=lambda item: item.turn_index):
        turn_artifacts: list[RetrievedArtifact] = []
        for artifact_id in turn.retrieved_artifact_ids:
            artifact = artifact_index.get(artifact_id)
            if artifact is not None:
                turn_artifacts.append(artifact)
        turn_artifacts = _dedupe_artifacts(turn_artifacts)
        if turn_artifacts:
            pred_steps.append(_artifacts_to_step(turn_artifacts))

    final_artifacts = _dedupe_artifacts(
        [*prepared_context.retrieved_artifacts, *run_record.retrieved_artifacts]
    )
    final_step = _artifacts_to_step(final_artifacts)

    traj_data: dict[str, Any] = {
        "pred_steps": pred_steps,
        "pred_files": final_step["files"],
        "pred_spans": final_step["spans"],
    }
    if final_step["symbols"]:
        traj_data["pred_symbols"] = final_step["symbols"]

    repo_url = str(task.metadata.get("repo_url") or f"https://github.com/{task.repo}.git")
    return {
        "instance_id": task.task_id,
        "traj_data": traj_data,
        "model_patch": run_record.patch_text,
        "repo_url": repo_url,
        "commit": task.base_commit,
        "benchmark": task.benchmark_name,
        "condition": run_record.condition_name,
    }


def build_contextbench_trajectory(
    result: EvaluationResult,
    *,
    task: TaskInstance,
    prepared_context: PreparedContext,
) -> dict[str, Any]:
    return build_contextbench_prediction(
        task=task,
        prepared_context=prepared_context,
        run_record=result.run_record,
    )


def write_contextbench_trajectory(
    result: EvaluationResult,
    output_path: Path,
    *,
    task: TaskInstance,
    prepared_context: PreparedContext,
) -> Path:
    payload = build_contextbench_trajectory(
        result,
        task=task,
        prepared_context=prepared_context,
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=True, indent=2), encoding="utf-8")
    return output_path


def _dedupe_artifacts(artifacts: list[RetrievedArtifact]) -> list[RetrievedArtifact]:
    ordered: list[RetrievedArtifact] = []
    seen: set[tuple[str, str, int | None, int | None, str | None]] = set()
    for artifact in artifacts:
        key = (
            artifact.file_path,
            artifact.artifact_id,
            artifact.span.start_line if artifact.span else None,
            artifact.span.end_line if artifact.span else None,
            artifact.symbol_name,
        )
        if key in seen:
            continue
        seen.add(key)
        ordered.append(artifact)
    return ordered


def _artifacts_to_step(artifacts: list[RetrievedArtifact]) -> dict[str, Any]:
    files: list[str] = []
    seen_files: set[str] = set()
    spans: dict[str, list[dict[str, int]]] = {}
    seen_spans: set[tuple[str, int, int]] = set()
    symbols: dict[str, list[str]] = {}

    for artifact in artifacts:
        if artifact.file_path and artifact.file_path not in seen_files:
            seen_files.add(artifact.file_path)
            files.append(artifact.file_path)

        if artifact.span is not None:
            span_key = (
                artifact.span.file_path,
                artifact.span.start_line,
                artifact.span.end_line,
            )
            if span_key not in seen_spans:
                seen_spans.add(span_key)
                spans.setdefault(artifact.span.file_path, []).append(
                    {
                        "start": artifact.span.start_line,
                        "end": artifact.span.end_line,
                    }
                )

        if artifact.symbol_name:
            names = symbols.setdefault(artifact.file_path, [])
            if artifact.symbol_name not in names:
                names.append(artifact.symbol_name)

    return {
        "files": files,
        "spans": spans,
        "symbols": symbols,
    }

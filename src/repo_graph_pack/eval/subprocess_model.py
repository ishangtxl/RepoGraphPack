from __future__ import annotations

import json
import os
import subprocess
import uuid
from dataclasses import asdict, dataclass, is_dataclass
from pathlib import Path
from typing import Any

from repo_graph_pack.config import RunConfig
from repo_graph_pack.eval.task import TaskInstance
from repo_graph_pack.schemas import PreparedContext, RetrievedArtifact, RunRecord, TurnTrace, TurnUsage


@dataclass(slots=True)
class SubprocessModelAdapter:
    """
    Run a model through an external command while keeping the harness vendor-neutral.

    The command receives paths to task/context/config files through environment
    variables and is expected to write a JSON result file or print JSON to
    stdout. This makes it easy to plug in a custom agent runner later without
    hard-coding Claude, Codex, or any other vendor into the research harness.
    """

    command: list[str]
    timeout_seconds: int = 1_800

    def run_task(
        self,
        task: TaskInstance,
        workspace: Path,
        prepared_context: PreparedContext,
        config: RunConfig,
    ) -> RunRecord:
        artifact_dir = workspace / f".{config.artifact_dir_name}"
        artifact_dir.mkdir(parents=True, exist_ok=True)

        task_path = artifact_dir / "task.json"
        context_json_path = artifact_dir / "context.json"
        context_text_path = artifact_dir / "context.txt"
        config_path = artifact_dir / "run_config.json"
        runtime_hints_path = artifact_dir / "runtime_hints.json"
        output_path = artifact_dir / "model_output.json"

        task_path.write_text(
            json.dumps(
                {
                    "benchmark_name": task.benchmark_name,
                    "task_id": task.task_id,
                    "repo": task.repo,
                    "base_commit": task.base_commit,
                    "problem_statement": task.problem_statement,
                    "language": task.language,
                    "complexity": task.complexity,
                    "metadata": task.metadata,
                },
                ensure_ascii=True,
                indent=2,
            ),
            encoding="utf-8",
        )
        context_json_path.write_text(
            json.dumps(prepared_context, default=_json_default, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )
        context_text_path.write_text(prepared_context.injected_text, encoding="utf-8")
        config_path.write_text(
            json.dumps(
                {
                    "benchmark_name": config.benchmark_name,
                    "condition": config.condition,
                    "model_name": config.model_name,
                    "max_turns": config.max_turns,
                    "temperature": config.temperature,
                },
                ensure_ascii=True,
                indent=2,
            ),
            encoding="utf-8",
        )
        runtime_hints_path.write_text(
            json.dumps(prepared_context.runtime_hints, ensure_ascii=True, indent=2),
            encoding="utf-8",
        )

        env = os.environ.copy()
        env["RGP_TASK_PATH"] = str(task_path)
        env["RGP_CONTEXT_JSON_PATH"] = str(context_json_path)
        env["RGP_CONTEXT_TEXT_PATH"] = str(context_text_path)
        env["RGP_RUN_CONFIG_PATH"] = str(config_path)
        env["RGP_RUNTIME_HINTS_PATH"] = str(runtime_hints_path)
        env["RGP_WORKSPACE"] = str(workspace)
        env["RGP_OUTPUT_PATH"] = str(output_path)
        for key, value in prepared_context.runtime_hints.items():
            env[f"RGP_{key.upper()}"] = str(value)
        env["PYTHONPATH"] = _normalize_pythonpath_for_subprocess(env.get("PYTHONPATH"))

        process = subprocess.run(
            self.command,
            cwd=str(workspace),
            env=env,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            check=False,
        )

        payload = _load_model_payload(output_path=output_path, stdout=process.stdout)
        return _payload_to_run_record(
            payload=payload,
            task=task,
            prepared_context=prepared_context,
            config=config,
            process=process,
            artifact_dir=artifact_dir,
        )


def _load_model_payload(output_path: Path, stdout: str) -> dict[str, Any]:
    if output_path.exists():
        return json.loads(output_path.read_text(encoding="utf-8"))

    if stdout.strip():
        try:
            return json.loads(stdout)
        except json.JSONDecodeError:
            return {"assistant_text": stdout.strip()}

    return {}


def _payload_to_run_record(
    payload: dict[str, Any],
    task: TaskInstance,
    prepared_context: PreparedContext,
    config: RunConfig,
    process: subprocess.CompletedProcess[str],
    artifact_dir: Path,
) -> RunRecord:
    turns_payload = payload.get("turns") or []
    turns: list[TurnTrace] = []
    for index, item in enumerate(turns_payload, start=1):
        usage_payload = item.get("usage") or {}
        turns.append(
            TurnTrace(
                turn_index=int(item.get("turn_index", index)),
                prompt_text=str(item.get("prompt_text", prepared_context.injected_text)),
                retrieved_artifact_ids=[
                    str(value) for value in item.get("retrieved_artifact_ids", [])
                ],
                injected_section_titles=[
                    str(value) for value in item.get("injected_section_titles", [])
                ],
                tool_calls=[str(value) for value in item.get("tool_calls", [])],
                assistant_text=str(item.get("assistant_text", "")),
                usage=TurnUsage(
                    input_tokens=int(usage_payload.get("input_tokens", 0)),
                    output_tokens=int(usage_payload.get("output_tokens", 0)),
                    cached_input_tokens=int(usage_payload.get("cached_input_tokens", 0)),
                    cost_usd=float(usage_payload.get("cost_usd", 0.0)),
                    latency_seconds=float(usage_payload.get("latency_seconds", 0.0)),
                ),
            )
        )

    if not turns:
        turns.append(
            TurnTrace(
                turn_index=1,
                prompt_text=prepared_context.injected_text,
                assistant_text=str(payload.get("assistant_text", process.stdout.strip())),
            )
        )

    retrieved_artifacts = [
        _artifact_from_payload(item) for item in payload.get("retrieved_artifacts", [])
    ]
    if not retrieved_artifacts:
        retrieved_artifacts = list(prepared_context.retrieved_artifacts)

    metadata = {
        "subprocess_command": self_command_string(process.args),
        "subprocess_returncode": process.returncode,
        "stdout_tail": process.stdout[-1_000:],
        "stderr_tail": process.stderr[-1_000:],
        "artifact_dir": str(artifact_dir),
    }
    metadata.update(payload.get("metadata", {}))

    return RunRecord(
        run_id=str(payload.get("run_id", uuid.uuid4().hex)),
        task_id=task.task_id,
        benchmark_name=task.benchmark_name,
        condition_name=str(config.condition),
        model_name=config.model_name,
        turns=turns,
        retrieved_artifacts=retrieved_artifacts,
        patch_text=str(payload.get("patch_text", "")),
        patch_applied=False,
        metadata=metadata,
    )


def _artifact_from_payload(payload: dict[str, Any]) -> RetrievedArtifact:
    span_payload = payload.get("span")
    span = None
    if isinstance(span_payload, dict):
        from repo_graph_pack.schemas import CodeSpan
        from repo_graph_pack.schemas import ArtifactKind

        span = CodeSpan(
            file_path=str(span_payload["file_path"]),
            start_line=int(span_payload["start_line"]),
            end_line=int(span_payload["end_line"]),
            content=str(span_payload.get("content", "")),
        )
        kind = ArtifactKind(str(payload["kind"]))
        return RetrievedArtifact(
            artifact_id=str(payload["artifact_id"]),
            kind=kind,
            file_path=str(payload["file_path"]),
            symbol_name=payload.get("symbol_name"),
            score=float(payload.get("score", 0.0)),
            rationale=str(payload.get("rationale", "")),
            span=span,
            metadata=dict(payload.get("metadata", {})),
        )

    from repo_graph_pack.schemas import ArtifactKind

    kind = ArtifactKind(str(payload["kind"]))
    return RetrievedArtifact(
        artifact_id=str(payload["artifact_id"]),
        kind=kind,
        file_path=str(payload["file_path"]),
        symbol_name=payload.get("symbol_name"),
        score=float(payload.get("score", 0.0)),
        rationale=str(payload.get("rationale", "")),
        metadata=dict(payload.get("metadata", {})),
    )


def _json_default(value: Any) -> Any:
    if is_dataclass(value):
        return asdict(value)
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if hasattr(value, "__dict__"):
        return value.__dict__
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")


def self_command_string(command: Any) -> str:
    if isinstance(command, list):
        return " ".join(str(item) for item in command)
    return str(command)


def _normalize_pythonpath_for_subprocess(existing: str | None) -> str:
    package_src = Path(__file__).resolve().parents[2]
    parts: list[str] = [str(package_src)]
    if existing:
        for raw_part in existing.split(os.pathsep):
            part = raw_part.strip()
            if not part:
                continue
            candidate = Path(part)
            if not candidate.is_absolute():
                candidate = (Path.cwd() / candidate).resolve()
            else:
                candidate = candidate.resolve()
            text = str(candidate)
            if text not in parts:
                parts.append(text)
    return os.pathsep.join(parts)

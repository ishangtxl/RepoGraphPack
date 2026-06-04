from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from pathlib import Path

from repo_graph_pack.benchmarks.common import WorkspacePreparationError, extract_test_commands
from repo_graph_pack.config import RunConfig
from repo_graph_pack.eval.artifacts import write_context_report, write_evaluation_bundle
from repo_graph_pack.eval.interfaces import BenchmarkAdapter, ConditionStrategy, ModelAdapter
from repo_graph_pack.eval.task import EvaluationResult, TaskInstance
from repo_graph_pack.python_test_env import (
    PythonTestEnvResult,
    prepare_python_test_env,
    should_prepare_repair_env,
)
from repo_graph_pack.schemas import RetrievedArtifact, RunRecord
from repo_graph_pack.telemetry import JsonlTelemetrySink


@dataclass(slots=True)
class EvaluationRunner:
    """
    Shared orchestrator for all benchmark conditions.

    The main design goal is fairness: every condition should run through the
    same outer control flow so that differences come from context-management
    strategy, not from hidden harness changes.
    """

    benchmark: BenchmarkAdapter
    condition: ConditionStrategy
    model: ModelAdapter
    config: RunConfig
    run_root: Path
    telemetry: JsonlTelemetrySink | None = None

    def run_task(self, task: TaskInstance) -> EvaluationResult:
        task_run_root = self.run_root / task.task_id
        task_run_root.mkdir(parents=True, exist_ok=True)

        workspace = self.benchmark.prepare_workspace(task, task_run_root)
        repair_env = maybe_prepare_repair_env(task=task, workspace=workspace)
        if self.telemetry and repair_env.attempted:
            self.telemetry.emit(
                "repair_env_prepared",
                {
                    "task_id": task.task_id,
                    "benchmark": task.benchmark_name,
                    "condition": self.condition.name,
                    **repair_env.to_dict(),
                },
            )

        previous_test_env_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH")
        if repair_env.success and repair_env.python_path:
            os.environ["RGP_TEST_ENV_PYTHON_PATH"] = repair_env.python_path
        try:
            prepared_context = self.condition.build_initial_context(
                task=task,
                workspace=workspace,
                config=self.config,
            )

            if self.telemetry:
                self.telemetry.emit(
                    "context_prepared",
                    {
                        "task_id": task.task_id,
                        "benchmark": task.benchmark_name,
                        "condition": self.condition.name,
                        "section_count": len(prepared_context.sections),
                        "retrieved_artifact_count": len(prepared_context.retrieved_artifacts),
                        "injected_chars": len(prepared_context.injected_text),
                    },
                )

            run_record = self.model.run_task(
                task=task,
                workspace=workspace,
                prepared_context=prepared_context,
                config=self.config,
            )
            run_record.retrieved_artifacts = merge_retrieved_artifacts(
                prepared_context.retrieved_artifacts,
                run_record.retrieved_artifacts,
            )
            if repair_env.attempted:
                run_record.metadata["repair_env"] = repair_env.to_dict()

            if self.telemetry:
                tool_counts = count_tool_calls(run_record)
                claude_result = dict(run_record.metadata.get("claude_result", {}) or {})
                self.telemetry.emit(
                    "model_run_completed",
                    {
                        "task_id": task.task_id,
                        "run_id": run_record.run_id,
                        "turn_count": len(run_record.turns),
                        "retrieved_artifact_count": len(run_record.retrieved_artifacts),
                        "input_tokens": run_record.total_input_tokens,
                        "output_tokens": run_record.total_output_tokens,
                        "cached_input_tokens": run_record.total_cached_input_tokens,
                        "cost_usd": run_record.total_cost_usd,
                        "latency_seconds": run_record.total_latency_seconds,
                        "tool_call_count": sum(tool_counts.values()),
                        "tool_counts": tool_counts,
                        "patch_nonempty": bool(run_record.patch_text.strip()),
                        "patch_chars": len(run_record.patch_text),
                        "diff_guard_failed": bool(run_record.metadata.get("diff_guard_failed", False)),
                        "diff_guard_attempts": int(run_record.metadata.get("diff_guard_attempts", 0) or 0),
                        "claude_is_error": bool(claude_result.get("is_error", False)),
                        "claude_terminal_reason": claude_result.get("terminal_reason"),
                        "claude_api_error_status": claude_result.get("api_error_status"),
                        "claude_num_turns": int(claude_result.get("num_turns", 0) or 0),
                        "subprocess_returncode": run_record.metadata.get("subprocess_returncode"),
                        "runner_stderr_tail": str(run_record.metadata.get("stderr_tail", ""))[-500:],
                        "runner_stdout_tail": str(run_record.metadata.get("stdout_tail", ""))[-500:],
                    },
                )

            result = self.benchmark.evaluate_run(
                task=task,
                workspace=workspace,
                run_record=run_record,
            )
            if repair_env.attempted:
                result.metadata["repair_env"] = repair_env.to_dict()
            artifact_dir = workspace / f".{self.config.artifact_dir_name}"
            bundle_path = write_evaluation_bundle(
                task=task,
                prepared_context=prepared_context,
                result=result,
                output_path=artifact_dir / "evaluation_bundle.json",
            )
            result.metadata.setdefault("artifact_bundle_path", str(bundle_path))
            context_report_path = write_context_report(
                task=task,
                prepared_context=prepared_context,
                result=result,
                output_path=artifact_dir / "context_report.md",
            )
            result.metadata.setdefault("context_report_path", str(context_report_path))

            if self.telemetry:
                test_summary = summarize_test_commands(result)
                self.telemetry.emit(
                    "task_evaluated",
                    {
                        "task_id": task.task_id,
                        "resolved": result.resolved,
                        "tests_passed": result.tests_passed,
                        "metrics": result.metrics,
                        "patch_nonempty": bool(result.run_record.patch_text.strip()),
                        "patch_chars": len(result.run_record.patch_text),
                        "patch_applied": result.run_record.patch_applied,
                        "patch_apply": result.metadata.get("patch_apply", {}),
                        **test_summary,
                        "notes": result.notes,
                    },
                )
        finally:
            if previous_test_env_python is None:
                os.environ.pop("RGP_TEST_ENV_PYTHON_PATH", None)
            else:
                os.environ["RGP_TEST_ENV_PYTHON_PATH"] = previous_test_env_python

        return result

    def run_suite(self, tasks: list[TaskInstance]) -> list[EvaluationResult]:
        results: list[EvaluationResult] = []
        skipped_workspace_setup: list[dict] = []
        suite_id = uuid.uuid4().hex
        if self.telemetry:
            self.telemetry.emit(
                "suite_started",
                {
                    "suite_id": suite_id,
                    "task_count": len(tasks),
                    "benchmark": self.benchmark.name,
                    "condition": self.condition.name,
                    "model": self.config.model_name,
                },
            )

        for task in tasks:
            try:
                results.append(self.run_task(task))
            except WorkspacePreparationError as exc:
                error_info = exc.to_dict()
                skipped_workspace_setup.append(error_info)
                if self.telemetry:
                    self.telemetry.emit("workspace_setup_failed", error_info)
                skipped_result = self._create_skipped_result(task, exc)
                results.append(skipped_result)

        if self.telemetry:
            self.telemetry.emit(
                "suite_completed",
                {
                    "suite_id": suite_id,
                    "task_count": len(tasks),
                    "completed_count": len(tasks) - len(skipped_workspace_setup),
                    "skipped_workspace_setup_count": len(skipped_workspace_setup),
                    "resolved_count": sum(1 for result in results if result.resolved),
                    "skipped_task_ids": [s["task_id"] for s in skipped_workspace_setup],
                },
            )
        return results

    def _create_skipped_result(
        self, task: TaskInstance, exc: WorkspacePreparationError
    ) -> EvaluationResult:
        task_run_root = self.run_root / task.task_id
        task_run_root.mkdir(parents=True, exist_ok=True)
        empty_run_record = RunRecord(
            run_id=uuid.uuid4().hex,
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=self.condition.name,
            model_name=self.config.model_name,
        )
        return EvaluationResult(
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=self.condition.name,
            resolved=False,
            tests_passed=False,
            workspace=task_run_root,
            run_record=empty_run_record,
            metrics={},
            notes=["workspace_setup_failed", f"{exc.phase}: {exc.message}"],
            metadata={
                "workspace_setup_failed": True,
                "error_phase": exc.phase,
                "error_message": exc.message,
                "error_repo": exc.repo,
                "error_patch_files": exc.patch_files,
            },
        )


def merge_retrieved_artifacts(
    prepared: list[RetrievedArtifact],
    observed: list[RetrievedArtifact],
) -> list[RetrievedArtifact]:
    merged: list[RetrievedArtifact] = []
    seen: set[tuple[str, str, int | None, int | None]] = set()
    for artifact in [*prepared, *observed]:
        key = (
            artifact.kind,
            artifact.file_path,
            artifact.span.start_line if artifact.span else None,
            artifact.span.end_line if artifact.span else None,
        )
        if key in seen:
            continue
        seen.add(key)
        merged.append(artifact)
    return merged


def maybe_prepare_repair_env(task: TaskInstance, workspace: Path) -> PythonTestEnvResult:
    if not should_prepare_repair_env():
        return PythonTestEnvResult(
            attempted=False,
            success=False,
            python_path="",
            message="Repair environment setup disabled.",
        )
    if not extract_test_commands(task):
        return PythonTestEnvResult(
            attempted=False,
            success=False,
            python_path="",
            message="No benchmark test commands available.",
        )
    return prepare_python_test_env(workspace)


def count_tool_calls(run_record: RunRecord) -> dict[str, int]:
    counts: dict[str, int] = {}
    for turn in run_record.turns:
        for call in turn.tool_calls:
            name = call.split("(", 1)[0].strip() or "unknown"
            counts[name] = counts.get(name, 0) + 1
    return counts


def summarize_test_commands(result: EvaluationResult) -> dict[str, object]:
    commands = result.metadata.get("test_commands", [])
    if not isinstance(commands, list):
        commands = []

    normalized = [item for item in commands if isinstance(item, dict)]
    failed = [item for item in normalized if int(item.get("returncode", 0) or 0) != 0]
    first_failed = failed[0] if failed else {}

    stdout_tail = tail_text(str(first_failed.get("stdout", ""))) if first_failed else ""
    stderr_tail = tail_text(str(first_failed.get("stderr", ""))) if first_failed else ""

    return {
        "test_command_count": len(normalized),
        "failed_test_command_count": len(failed),
        "first_failed_test_command": str(first_failed.get("command", "")) if first_failed else "",
        "first_failed_test_returncode": first_failed.get("returncode", "") if first_failed else "",
        "first_failed_test_summary": summarize_failure_text(stderr_tail, stdout_tail),
        "first_failed_test_stdout_tail": stdout_tail,
        "first_failed_test_stderr_tail": stderr_tail,
    }


def tail_text(value: str, limit: int = 500) -> str:
    return value[-limit:] if len(value) > limit else value


def summarize_failure_text(stderr_tail: str, stdout_tail: str) -> str:
    text = "\n".join(part for part in [stderr_tail, stdout_tail] if part.strip())
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    for line in reversed(lines):
        if line.startswith("E   ") or line.startswith("E\t"):
            return line[:240]
    for line in reversed(lines):
        upper = line.upper()
        if "FAILED" in upper or "ERROR" in upper or "ASSERT" in upper:
            return line[:240]
    return lines[-1][:240]

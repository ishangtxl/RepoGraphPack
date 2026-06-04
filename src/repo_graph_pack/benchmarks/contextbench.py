from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from repo_graph_pack.benchmarks.common import (
    apply_patch_text,
    benchmark_test_patch_files,
    commands_succeeded,
    compute_retrieval_metrics,
    ensure_repo_workspace,
    extract_test_commands,
    run_shell_commands,
    strip_patch_files,
)
from repo_graph_pack.eval.task import TaskComplexity, TaskGroundTruth, TaskInstance
from repo_graph_pack.eval.task import EvaluationResult
from repo_graph_pack.schemas import CodeSpan
from repo_graph_pack.schemas import RunRecord


@dataclass(slots=True)
class ContextBenchAdapter:
    """
    Metadata adapter for ContextBench-style tasks.

    The first milestone keeps this adapter intentionally narrow: it loads a
    local manifest and exposes gold spans so the evaluation pipeline can score
    retrieval quality later.
    """

    manifest_path: Path
    name: str = "contextbench"

    def load_tasks(self) -> list[TaskInstance]:
        if not self.manifest_path.exists():
            raise FileNotFoundError(
                "ContextBench manifest not found. Generate a local JSONL manifest first."
            )

        tasks: list[TaskInstance] = []
        with self.manifest_path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                row = json.loads(line)
                tasks.append(
                    TaskInstance(
                        benchmark_name=self.name,
                        task_id=row["task_id"],
                        repo=row["repo"],
                        base_commit=row["base_commit"],
                        problem_statement=row["problem_statement"],
                        language=row.get("language", "python"),
                        complexity=TaskComplexity(row.get("complexity", "medium")),
                        metadata=row,
                    )
                )
        return tasks

    def load_ground_truth(self, task: TaskInstance) -> TaskGroundTruth:
        spans = [
            CodeSpan(
                file_path=item["file"],
                start_line=item["start_line"],
                end_line=item["end_line"],
                content=item.get("content", ""),
            )
            for item in task.metadata.get("gold_context", [])
        ]
        return TaskGroundTruth(
            gold_files=sorted({span.file_path for span in spans}),
            gold_spans=spans,
        )

    def prepare_workspace(self, task: TaskInstance, run_root: Path) -> Path:
        return ensure_repo_workspace(task=task, run_root=run_root)

    def evaluate_run(
        self,
        task: TaskInstance,
        workspace: Path,
        run_record: RunRecord,
    ) -> EvaluationResult:
        notes = [
            "Local proxy retrieval metrics are reported here. Official ContextBench evaluation will be integrated separately."
        ]
        metadata: dict[str, object] = {}

        tests_ran_in_loop = bool(run_record.metadata.get("tests_ran_in_loop"))
        tests_passed_in_loop = bool(run_record.metadata.get("tests_passed_in_loop"))
        if tests_ran_in_loop and tests_passed_in_loop and run_record.patch_text.strip():
            patch_result = _already_applied_patch_result()
            run_record.patch_applied = True
            metadata["patch_apply"] = {
                "applied": True,
                "message": patch_result.message,
            }
            command_results = []
            metadata["test_commands"] = []
            tests_passed = True
            notes.append("Trusted in-loop passing test result; skipped duplicate patch apply.")
        elif run_record.metadata.get("workspace_diff_already_applied") and run_record.patch_text.strip():
            original_patch = run_record.patch_text
            filtered_patch = strip_patch_files(
                patch_text=original_patch,
                excluded_files=benchmark_test_patch_files(task),
            )
            patch_result = _workspace_already_applied_patch_result(
                has_candidate_patch=bool(filtered_patch.strip())
            )
            run_record.patch_applied = patch_result.applied
            run_record.patch_text = filtered_patch
            metadata["patch_apply"] = {
                "applied": patch_result.applied,
                "message": patch_result.message,
                "source": "workspace_diff",
            }
            if filtered_patch != original_patch:
                notes.append("Stripped benchmark test_patch file edits before evaluating workspace diff.")
            notes.append("Trusted already-applied diff from workspace-editing runner; skipped duplicate patch apply.")

            command_results = run_shell_commands(
                commands=extract_test_commands(task),
                cwd=workspace,
            )
            metadata["test_commands"] = [item.to_dict() for item in command_results]
            tests_passed = commands_succeeded(command_results)
        else:
            original_patch = run_record.patch_text
            filtered_patch = strip_patch_files(
                patch_text=original_patch,
                excluded_files=benchmark_test_patch_files(task),
            )
            patch_result = apply_patch_text(workspace=workspace, patch_text=filtered_patch)
            run_record.patch_applied = patch_result.applied
            run_record.patch_text = filtered_patch
            metadata["patch_apply"] = {
                "applied": patch_result.applied,
                "message": patch_result.message,
            }
            if filtered_patch != original_patch:
                notes.append("Stripped benchmark test_patch file edits before replay.")
            if filtered_patch and not patch_result.applied:
                notes.append(patch_result.message)

            command_results = run_shell_commands(
                commands=extract_test_commands(task),
                cwd=workspace,
            )
            metadata["test_commands"] = [item.to_dict() for item in command_results]
            tests_passed = commands_succeeded(command_results)

        metrics = compute_retrieval_metrics(
            workspace=workspace,
            run_record=run_record,
            ground_truth=self.load_ground_truth(task),
        )

        resolved = patch_result.applied and tests_passed
        return EvaluationResult(
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=run_record.condition_name,
            resolved=resolved,
            tests_passed=tests_passed,
            workspace=workspace,
            run_record=run_record,
            metrics=metrics,
            notes=notes,
            metadata=metadata,
        )


def _already_applied_patch_result():
    from repo_graph_pack.benchmarks.common import PatchApplicationResult

    return PatchApplicationResult(
        applied=True,
        message="Patch was already applied and verified inside the runner loop.",
    )


def _workspace_already_applied_patch_result(has_candidate_patch: bool):
    from repo_graph_pack.benchmarks.common import PatchApplicationResult

    if has_candidate_patch:
        return PatchApplicationResult(
            applied=True,
            message="Patch was already applied by a workspace-editing runner.",
        )
    return PatchApplicationResult(
        applied=False,
        message="Workspace-editing runner produced no candidate source patch after filtering.",
    )

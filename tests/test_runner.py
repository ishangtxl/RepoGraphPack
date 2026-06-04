from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.benchmarks.common import WorkspacePreparationError
from repo_graph_pack.config import ConditionName, RunConfig
from repo_graph_pack.eval.runner import EvaluationRunner, summarize_failure_text
from repo_graph_pack.eval.task import EvaluationResult, TaskComplexity, TaskGroundTruth, TaskInstance
from repo_graph_pack.methods.strategies import NoRetrievalStrategy
from repo_graph_pack.python_test_env import PythonTestEnvResult
from repo_graph_pack.schemas import RunRecord, TurnTrace, TurnUsage
from repo_graph_pack.telemetry import JsonlTelemetrySink


class FakeBenchmarkAdapter:
    name = "fakebench"

    def load_tasks(self) -> list[TaskInstance]:
        raise NotImplementedError

    def load_ground_truth(self, task: TaskInstance) -> TaskGroundTruth:
        return TaskGroundTruth(gold_files=["src/example.py"])

    def prepare_workspace(self, task: TaskInstance, run_root: Path) -> Path:
        workspace = run_root / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        return workspace

    def evaluate_run(
        self,
        task: TaskInstance,
        workspace: Path,
        run_record: RunRecord,
    ) -> EvaluationResult:
        return EvaluationResult(
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=run_record.condition_name,
            resolved=True,
            tests_passed=True,
            workspace=workspace,
            run_record=run_record,
            metrics={"context_precision": 1.0},
            metadata={
                "test_commands": [
                    {
                        "command": "python3 -m pytest tests/test_example.py",
                        "returncode": 0,
                        "stdout": "1 passed",
                        "stderr": "",
                    }
                ]
            },
        )


class FakeModelAdapter:
    saw_test_env_python_path: str | None = None

    def run_task(
        self,
        task: TaskInstance,
        workspace: Path,
        prepared_context,
        config: RunConfig,
    ) -> RunRecord:
        self.saw_test_env_python_path = os.environ.get("RGP_TEST_ENV_PYTHON_PATH")
        trace = TurnTrace(
            turn_index=1,
            prompt_text=prepared_context.injected_text,
            assistant_text="Proposed fix",
            tool_calls=["Read(src/example.py)", "Edit(src/example.py)"],
            usage=TurnUsage(
                input_tokens=123,
                output_tokens=45,
                cost_usd=0.0123,
                latency_seconds=1.2,
            ),
        )
        return RunRecord(
            run_id="run-1",
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=str(config.condition),
            model_name=config.model_name,
            turns=[trace],
            patch_text="diff --git a/src/example.py b/src/example.py",
            patch_applied=True,
            metadata={
                "diff_guard_failed": False,
                "diff_guard_attempts": 1,
                "claude_result": {"is_error": False, "terminal_reason": "end_turn", "num_turns": 1},
            },
        )


class FakeBenchmarkAdapterWithFailure:
    """Adapter that fails workspace prep for specific task IDs."""
    name = "fakebench"

    def __init__(self, fail_task_ids: set[str]):
        self.fail_task_ids = fail_task_ids

    def load_tasks(self) -> list[TaskInstance]:
        raise NotImplementedError

    def load_ground_truth(self, task: TaskInstance) -> TaskGroundTruth:
        return TaskGroundTruth(gold_files=["src/example.py"])

    def prepare_workspace(self, task: TaskInstance, run_root: Path) -> Path:
        if task.task_id in self.fail_task_ids:
            raise WorkspacePreparationError(
                task_id=task.task_id,
                repo=task.repo,
                base_commit=task.base_commit,
                phase="test_patch_application",
                message="error: corrupt patch at line 12",
                patch_files=["test/test_example.py"],
            )
        workspace = run_root / "workspace"
        workspace.mkdir(parents=True, exist_ok=True)
        return workspace

    def evaluate_run(
        self,
        task: TaskInstance,
        workspace: Path,
        run_record: RunRecord,
    ) -> EvaluationResult:
        return EvaluationResult(
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=run_record.condition_name,
            resolved=True,
            tests_passed=True,
            workspace=workspace,
            run_record=run_record,
            metrics={"context_precision": 1.0},
        )


class EvaluationRunnerTest(unittest.TestCase):
    def test_summarize_failure_text_prefers_exception_line(self) -> None:
        stdout_tail = (
            "xarray/__init__.py:1: in <module>\n"
            "    import pkg_resources\n"
            "E   ModuleNotFoundError: No module named 'pkg_resources'\n"
            "=========================== short test summary info ============================\n"
            "ERROR xarray/tests/test_coding.py\n"
            "=============================== 1 error in 0.04s ===============================\n"
        )

        self.assertEqual(
            summarize_failure_text("", stdout_tail),
            "E   ModuleNotFoundError: No module named 'pkg_resources'",
        )

    def test_runner_executes_full_flow_and_writes_telemetry(self) -> None:
        task = TaskInstance(
            benchmark_name="fakebench",
            task_id="task-1",
            repo="example/repo",
            base_commit="abc123",
            problem_statement="Fix the failing test.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
        )
        config = RunConfig(
            benchmark_name="fakebench",
            condition=ConditionName.NO_RETRIEVAL,
            model_name="gpt-5-mini",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            telemetry = JsonlTelemetrySink(root / "telemetry.jsonl")
            runner = EvaluationRunner(
                benchmark=FakeBenchmarkAdapter(),
                condition=NoRetrievalStrategy(),
                model=FakeModelAdapter(),
                config=config,
                run_root=root / "runs",
                telemetry=telemetry,
            )

            result = runner.run_task(task)

            self.assertTrue(result.resolved)
            self.assertTrue(result.tests_passed)
            self.assertEqual(result.run_record.total_input_tokens, 123)
            self.assertTrue((root / "telemetry.jsonl").exists())
            self.assertTrue(
                (root / "runs" / "task-1" / "workspace" / ".artifacts" / "evaluation_bundle.json").exists()
            )
            self.assertTrue(
                (root / "runs" / "task-1" / "workspace" / ".artifacts" / "context_report.md").exists()
            )
            events = [
                json.loads(line)
                for line in (root / "telemetry.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            model_event = next(event for event in events if event["event_type"] == "model_run_completed")
            self.assertTrue(model_event["payload"]["patch_nonempty"])
            self.assertEqual(model_event["payload"]["patch_chars"], 44)
            self.assertEqual(model_event["payload"]["tool_call_count"], 2)
            self.assertEqual(model_event["payload"]["tool_counts"], {"Read": 1, "Edit": 1})
            self.assertEqual(model_event["payload"]["cached_input_tokens"], 0)
            self.assertEqual(model_event["payload"]["claude_terminal_reason"], "end_turn")
            self.assertIsNone(model_event["payload"]["claude_api_error_status"])
            task_event = next(event for event in events if event["event_type"] == "task_evaluated")
            self.assertTrue(task_event["payload"]["patch_nonempty"])
            self.assertTrue(task_event["payload"]["patch_applied"])
            self.assertEqual(task_event["payload"]["test_command_count"], 1)
            self.assertEqual(task_event["payload"]["failed_test_command_count"], 0)

    def test_runner_prepares_repair_env_before_model_when_enabled(self) -> None:
        task = TaskInstance(
            benchmark_name="fakebench",
            task_id="task-1",
            repo="example/repo",
            base_commit="abc123",
            problem_statement="Fix the failing test.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
            metadata={"test_command": "python3 -m pytest tests/test_example.py"},
        )
        config = RunConfig(
            benchmark_name="fakebench",
            condition=ConditionName.NO_RETRIEVAL,
            model_name="gpt-5-mini",
        )
        model = FakeModelAdapter()

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            old_prepare = os.environ.get("RGP_PREPARE_REPAIR_ENV")
            old_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH")
            os.environ["RGP_PREPARE_REPAIR_ENV"] = "true"
            os.environ.pop("RGP_TEST_ENV_PYTHON_PATH", None)
            try:
                with patch(
                    "repo_graph_pack.eval.runner.prepare_python_test_env",
                    return_value=PythonTestEnvResult(
                        attempted=True,
                        success=True,
                        python_path="/tmp/repair-env/bin/python",
                        message="ready",
                        command_count=2,
                    ),
                ):
                    runner = EvaluationRunner(
                        benchmark=FakeBenchmarkAdapter(),
                        condition=NoRetrievalStrategy(),
                        model=model,
                        config=config,
                        run_root=root / "runs",
                    )
                    runner.run_task(task)
            finally:
                if old_prepare is None:
                    os.environ.pop("RGP_PREPARE_REPAIR_ENV", None)
                else:
                    os.environ["RGP_PREPARE_REPAIR_ENV"] = old_prepare
                if old_python is None:
                    os.environ.pop("RGP_TEST_ENV_PYTHON_PATH", None)
                else:
                    os.environ["RGP_TEST_ENV_PYTHON_PATH"] = old_python

        self.assertEqual(model.saw_test_env_python_path, "/tmp/repair-env/bin/python")

    def test_workspace_setup_failure_does_not_abort_suite(self) -> None:
        """Corrupt test_patch should not abort the entire run_suite."""
        tasks = [
            TaskInstance(
                benchmark_name="fakebench",
                task_id=f"task-{i}",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the failing test.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            )
            for i in range(3)
        ]
        config = RunConfig(
            benchmark_name="fakebench",
            condition=ConditionName.NO_RETRIEVAL,
            model_name="gpt-5-mini",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            telemetry = JsonlTelemetrySink(root / "telemetry.jsonl")
            runner = EvaluationRunner(
                benchmark=FakeBenchmarkAdapterWithFailure(fail_task_ids={"task-1"}),
                condition=NoRetrievalStrategy(),
                model=FakeModelAdapter(),
                config=config,
                run_root=root / "runs",
                telemetry=telemetry,
            )

            results = runner.run_suite(tasks)

            self.assertEqual(len(results), 3)
            self.assertTrue(results[0].resolved)
            self.assertFalse(results[1].resolved)
            self.assertTrue(results[1].metadata.get("workspace_setup_failed"))
            self.assertIn("workspace_setup_failed", results[1].notes)
            self.assertTrue(results[2].resolved)

    def test_telemetry_records_workspace_setup_failure(self) -> None:
        """Telemetry should emit workspace_setup_failed event."""
        import json

        tasks = [
            TaskInstance(
                benchmark_name="fakebench",
                task_id="task-fail",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the failing test.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            )
        ]
        config = RunConfig(
            benchmark_name="fakebench",
            condition=ConditionName.NO_RETRIEVAL,
            model_name="gpt-5-mini",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            telemetry_path = root / "telemetry.jsonl"
            telemetry = JsonlTelemetrySink(telemetry_path)
            runner = EvaluationRunner(
                benchmark=FakeBenchmarkAdapterWithFailure(fail_task_ids={"task-fail"}),
                condition=NoRetrievalStrategy(),
                model=FakeModelAdapter(),
                config=config,
                run_root=root / "runs",
                telemetry=telemetry,
            )

            runner.run_suite(tasks)

            telemetry_lines = telemetry_path.read_text().strip().split("\n")
            events = [json.loads(line) for line in telemetry_lines]
            event_types = [e["event_type"] for e in events]

            self.assertIn("workspace_setup_failed", event_types)
            failure_event = next(e for e in events if e["event_type"] == "workspace_setup_failed")
            self.assertEqual(failure_event["payload"]["task_id"], "task-fail")
            self.assertEqual(failure_event["payload"]["phase"], "test_patch_application")
            self.assertIn("corrupt patch", failure_event["payload"]["message"])

    def test_successful_tasks_run_after_skipped_task(self) -> None:
        """Tasks after a workspace failure should still execute successfully."""
        tasks = [
            TaskInstance(
                benchmark_name="fakebench",
                task_id="task-0",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the failing test.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            ),
            TaskInstance(
                benchmark_name="fakebench",
                task_id="task-fail",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the failing test.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            ),
            TaskInstance(
                benchmark_name="fakebench",
                task_id="task-2",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the failing test.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            ),
        ]
        config = RunConfig(
            benchmark_name="fakebench",
            condition=ConditionName.NO_RETRIEVAL,
            model_name="gpt-5-mini",
        )

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            runner = EvaluationRunner(
                benchmark=FakeBenchmarkAdapterWithFailure(fail_task_ids={"task-fail"}),
                condition=NoRetrievalStrategy(),
                model=FakeModelAdapter(),
                config=config,
                run_root=root / "runs",
            )

            results = runner.run_suite(tasks)

            completed = [r for r in results if not r.metadata.get("workspace_setup_failed")]
            skipped = [r for r in results if r.metadata.get("workspace_setup_failed")]

            self.assertEqual(len(completed), 2)
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0].task_id, "task-fail")
            self.assertTrue(all(r.resolved for r in completed))


if __name__ == "__main__":
    unittest.main()

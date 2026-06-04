from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.eval.artifacts import (
    build_context_report_markdown,
    build_evaluation_bundle,
    estimate_workspace_text_stats,
    write_context_report,
    write_evaluation_bundle,
)
from repo_graph_pack.eval.task import EvaluationResult, TaskComplexity, TaskInstance
from repo_graph_pack.eval.trajectory import build_contextbench_prediction
from repo_graph_pack.schemas import (
    ArtifactKind,
    CodeSpan,
    PreparedContext,
    RetrievedArtifact,
    RunRecord,
    TurnTrace,
)


class EvaluationArtifactsTest(unittest.TestCase):
    def test_contextbench_prediction_tracks_initial_and_turn_level_context(self) -> None:
        task = TaskInstance(
            benchmark_name="contextbench",
            task_id="ctx-1",
            repo="org/repo",
            base_commit="abc123",
            problem_statement="Fix the issue.",
            language="python",
            complexity=TaskComplexity.MEDIUM,
            metadata={"repo_url": "https://github.com/org/repo.git"},
        )
        initial_artifact = RetrievedArtifact(
            artifact_id="seed:src/core.py",
            kind=ArtifactKind.FILE,
            file_path="src/core.py",
            rationale="initial pack",
            span=CodeSpan(
                file_path="src/core.py",
                start_line=10,
                end_line=30,
                content="",
            ),
        )
        observed_artifact = RetrievedArtifact(
            artifact_id="search:tests/test_core.py:7",
            kind=ArtifactKind.SNIPPET,
            file_path="tests/test_core.py",
            rationale="search hit",
            span=CodeSpan(
                file_path="tests/test_core.py",
                start_line=7,
                end_line=7,
                content="assert x == 1",
            ),
        )
        prepared_context = PreparedContext(retrieved_artifacts=[initial_artifact])
        run_record = RunRecord(
            run_id="run-1",
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name="graph_pack",
            model_name="opus",
            turns=[
                TurnTrace(
                    turn_index=1,
                    prompt_text="prompt",
                    retrieved_artifact_ids=[observed_artifact.artifact_id],
                    injected_section_titles=["Likely Change Regions"],
                    tool_calls=["search(plot finalize)"],
                    assistant_text='{"action":"search","query":"plot finalize"}',
                )
            ],
            retrieved_artifacts=[initial_artifact, observed_artifact],
            patch_text="diff --git a/src/core.py b/src/core.py",
        )

        payload = build_contextbench_prediction(
            task=task,
            prepared_context=prepared_context,
            run_record=run_record,
        )

        self.assertEqual(payload["instance_id"], "ctx-1")
        self.assertEqual(payload["repo_url"], "https://github.com/org/repo.git")
        self.assertEqual(payload["commit"], "abc123")
        self.assertEqual(payload["condition"], "graph_pack")
        self.assertEqual(payload["traj_data"]["pred_steps"][0]["files"], ["src/core.py"])
        self.assertEqual(payload["traj_data"]["pred_steps"][1]["files"], ["tests/test_core.py"])
        self.assertEqual(
            payload["traj_data"]["pred_spans"]["src/core.py"],
            [{"start": 10, "end": 30}],
        )
        self.assertEqual(
            payload["traj_data"]["pred_spans"]["tests/test_core.py"],
            [{"start": 7, "end": 7}],
        )

    def test_bundle_writer_embeds_contextbench_prediction(self) -> None:
        task = TaskInstance(
            benchmark_name="contextbench",
            task_id="ctx-2",
            repo="org/repo",
            base_commit="def456",
            problem_statement="Fix the issue.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
            metadata={"repo_url": "https://github.com/org/repo.git"},
        )
        prepared_context = PreparedContext()
        run_record = RunRecord(
            run_id="run-2",
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name="no_retrieval",
            model_name="opus",
            turns=[TurnTrace(turn_index=1, prompt_text="prompt", assistant_text="done")],
            patch_text="diff --git a/a.py b/a.py",
        )
        result = EvaluationResult(
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name=run_record.condition_name,
            resolved=True,
            tests_passed=True,
            workspace=Path("/tmp/workspace"),
            run_record=run_record,
            metrics={"context_precision": 1.0},
        )

        bundle = build_evaluation_bundle(
            task=task,
            prepared_context=prepared_context,
            result=result,
        )
        self.assertIn("contextbench_prediction", bundle)
        self.assertEqual(bundle["contextbench_prediction"]["instance_id"], "ctx-2")

        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "evaluation_bundle.json"
            write_evaluation_bundle(
                task=task,
                prepared_context=prepared_context,
                result=result,
                output_path=output_path,
            )
            written = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(written["evaluation"]["resolved"], True)
            self.assertEqual(written["contextbench_prediction"]["instance_id"], "ctx-2")

    def test_context_report_includes_evidence_and_token_accounting(self) -> None:
        task = TaskInstance(
            benchmark_name="contextbench",
            task_id="ctx-report",
            repo="org/repo",
            base_commit="abc123",
            problem_statement="Fix the issue.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
        )
        artifact = RetrievedArtifact(
            artifact_id="graph:src/core.py:1",
            kind=ArtifactKind.SNIPPET,
            file_path="src/core.py",
            score=2.5,
            rationale="symbol match and call edge",
            span=CodeSpan(
                file_path="src/core.py",
                start_line=1,
                end_line=3,
                content="def f():\n    return 1\n",
                metadata={
                    "snippet_anchor_line": 2,
                    "snippet_anchor_reason": "task_terms:line=2",
                },
            ),
            metadata={
                "retriever": "graph_pack",
                "snippet_anchor_line": 2,
                "snippet_anchor_reason": "task_terms:line=2",
            },
        )
        prepared_context = PreparedContext(
            retrieved_artifacts=[artifact],
            injected_text="context text",
            metadata={"retriever": "graph_pack", "ranking_debug": {"symbol_hints": ["f"]}},
        )
        run_record = RunRecord(
            run_id="run-report",
            task_id=task.task_id,
            benchmark_name=task.benchmark_name,
            condition_name="graph_pack",
            model_name="opus",
            patch_text="diff --git a/src/core.py b/src/core.py",
            patch_applied=True,
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "src").mkdir()
            (workspace / "src" / "core.py").write_text("def f():\n    return 1\n", encoding="utf-8")
            result = EvaluationResult(
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="graph_pack",
                resolved=True,
                tests_passed=True,
                workspace=workspace,
                run_record=run_record,
            )
            report = build_context_report_markdown(
                task=task,
                prepared_context=prepared_context,
                result=result,
            )
            output_path = write_context_report(
                task=task,
                prepared_context=prepared_context,
                result=result,
                output_path=workspace / ".artifacts" / "context_report.md",
            )

        self.assertIn("# Context Report: ctx-report", report)
        self.assertIn("Approx compression ratio", report)
        self.assertIn("## Token Budget Breakdown", report)
        self.assertIn("## Evidence Legend", report)
        self.assertIn("Snippet tokens", report)
        self.assertIn("direct_snippet", report)
        self.assertIn("call_graph", report)
        self.assertIn("line_anchor", report)
        self.assertIn("task_terms:line=2", report)
        self.assertIn("graph_pack, snippet, symbol, call", report)
        self.assertIn("src/core.py", report)
        self.assertEqual(output_path.name, "context_report.md")

    def test_workspace_text_stats_skips_artifact_dirs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "src").mkdir()
            (workspace / "src" / "core.py").write_text("print('x')\n", encoding="utf-8")
            (workspace / ".artifacts").mkdir()
            (workspace / ".artifacts" / "evaluation_bundle.json").write_text("x" * 10000, encoding="utf-8")

            stats = estimate_workspace_text_stats(workspace)

        self.assertEqual(stats["file_count"], 1)
        self.assertLess(stats["estimated_chars"], 100)


if __name__ == "__main__":
    unittest.main()

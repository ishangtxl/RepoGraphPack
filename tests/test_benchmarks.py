from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.benchmarks.common import (
    benchmark_test_patch_files,
    ensure_repo_mirror,
    extract_changed_files_from_patch,
    mirror_name_for_url,
    normalize_patch_text,
    strip_patch_files,
)
from repo_graph_pack.benchmarks.contextbench import ContextBenchAdapter
from repo_graph_pack.benchmarks.swebench_verified import SweBenchVerifiedAdapter
from repo_graph_pack.schemas import ArtifactKind, CodeSpan, RetrievedArtifact, RunRecord


def _run(command: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        cwd=str(cwd),
        check=True,
        capture_output=True,
        text=True,
    )


def _init_git_repo(root: Path) -> str:
    _run(["git", "init"], cwd=root)
    _run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=root)
    _run(["git", "config", "user.name", "Repo Graph Pack"], cwd=root)
    (root / "value.txt").write_text("1\n", encoding="utf-8")
    (root / "check.py").write_text(
        "from pathlib import Path\nassert Path('value.txt').read_text().strip() == '2'\n",
        encoding="utf-8",
    )
    _run(["git", "add", "."], cwd=root)
    _run(["git", "commit", "-m", "initial"], cwd=root)
    commit = _run(["git", "rev-parse", "HEAD"], cwd=root).stdout.strip()
    return commit


def _make_patch(source_repo: Path) -> str:
    with tempfile.TemporaryDirectory() as tmpdir:
        clone_dir = Path(tmpdir) / "clone"
        _run(["git", "clone", str(source_repo), str(clone_dir)], cwd=Path(tmpdir))
        (clone_dir / "value.txt").write_text("2\n", encoding="utf-8")
        diff = subprocess.run(
            ["git", "diff"],
            cwd=str(clone_dir),
            check=True,
            capture_output=True,
            text=True,
        )
        return diff.stdout


class BenchmarkAdapterIntegrationTest(unittest.TestCase):
    def test_patch_normalizer_adds_diff_header_and_trailing_newline(self) -> None:
        raw_patch = "--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-1\n+2"
        normalized = normalize_patch_text(raw_patch)
        self.assertTrue(normalized.startswith("diff --git a/value.txt b/value.txt"))
        self.assertTrue(normalized.endswith("\n"))

    def test_swebench_adapter_prepares_workspace_and_evaluates_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)
            patch_text = _make_patch(source_repo)

            manifest_path = root / "swebench.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "swe-1",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Change value to 2.",
                        "language": "python",
                        "complexity": "simple",
                        "test_command": "python3 check.py",
                        "gold_files": ["value.txt"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = SweBenchVerifiedAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")
            self.assertEqual((workspace / "value.txt").read_text(encoding="utf-8"), "1\n")

            run_record = RunRecord(
                run_id="run-1",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="no_retrieval",
                model_name="test-model",
                retrieved_artifacts=[
                    RetrievedArtifact(
                        artifact_id="file-1",
                        kind=ArtifactKind.FILE,
                        file_path="value.txt",
                    )
                ],
                patch_text=patch_text,
            )
            result = adapter.evaluate_run(task, workspace, run_record)

            self.assertTrue(result.tests_passed)
            self.assertTrue(result.resolved)
            self.assertTrue(run_record.patch_applied)
            self.assertEqual(result.metrics["file_context_f1"], 1.0)

    def test_swebench_adapter_respects_in_loop_passing_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)

            manifest_path = root / "swebench.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "swe-in-loop",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Change value to 2.",
                        "language": "python",
                        "complexity": "simple",
                        "test_command": "python3 check.py",
                        "gold_files": ["value.txt"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = SweBenchVerifiedAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")
            (workspace / "value.txt").write_text("2\n", encoding="utf-8")

            run_record = RunRecord(
                run_id="run-in-loop",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="no_retrieval",
                model_name="test-model",
                patch_text="--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-1\n+2",
                metadata={
                    "tests_ran_in_loop": True,
                    "tests_passed_in_loop": True,
                },
            )
            result = adapter.evaluate_run(task, workspace, run_record)

            self.assertTrue(result.resolved)
            self.assertTrue(result.tests_passed)
            self.assertTrue(run_record.patch_applied)
            self.assertIn("Trusted in-loop passing test result", " ".join(result.notes))

    def test_swebench_adapter_accepts_workspace_diff_already_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)
            patch_text = _make_patch(source_repo)

            manifest_path = root / "swebench.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "swe-workspace-applied",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Change value to 2.",
                        "language": "python",
                        "complexity": "simple",
                        "test_command": "python3 check.py",
                        "gold_files": ["value.txt"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = SweBenchVerifiedAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")
            (workspace / "value.txt").write_text("2\n", encoding="utf-8")

            run_record = RunRecord(
                run_id="run-workspace-applied",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="graph_pack",
                model_name="test-model",
                patch_text=patch_text,
                metadata={"workspace_diff_already_applied": True},
            )
            result = adapter.evaluate_run(task, workspace, run_record)

            self.assertTrue(result.resolved)
            self.assertTrue(result.tests_passed)
            self.assertTrue(run_record.patch_applied)
            self.assertIn("workspace-editing runner", " ".join(result.notes))

    def test_patch_normalizer_repairs_bad_hunk_counts(self) -> None:
        raw_patch = (
            "--- a/value.txt\n"
            "+++ b/value.txt\n"
            "@@ -1,2 +1,4 @@\n"
            "-1\n"
            "+2\n"
        )
        normalized = normalize_patch_text(raw_patch)
        self.assertIn("@@ -1,1 +1,1 @@", normalized)

    def test_contextbench_adapter_scores_retrieval_overlap(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)

            manifest_path = root / "contextbench.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "ctx-1",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Inspect the value logic.",
                        "language": "python",
                        "complexity": "simple",
                        "gold_context": [
                            {
                                "file": "value.txt",
                                "start_line": 1,
                                "end_line": 1,
                                "content": "1",
                            }
                        ],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = ContextBenchAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")

            run_record = RunRecord(
                run_id="run-1",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="no_retrieval",
                model_name="test-model",
                retrieved_artifacts=[
                    RetrievedArtifact(
                        artifact_id="span-1",
                        kind=ArtifactKind.SNIPPET,
                        file_path="value.txt",
                        span=CodeSpan(
                            file_path="value.txt",
                            start_line=1,
                            end_line=1,
                            content="1",
                        ),
                    )
                ],
            )
            result = adapter.evaluate_run(task, workspace, run_record)

            self.assertFalse(result.resolved)
            self.assertFalse(result.tests_passed)
            self.assertEqual(result.metrics["file_context_f1"], 1.0)
            self.assertEqual(result.metrics["line_context_f1"], 1.0)

    def test_contextbench_prepare_workspace_applies_test_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            _run(["git", "init"], cwd=source_repo)
            _run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=source_repo)
            _run(["git", "config", "user.name", "Repo Graph Pack"], cwd=source_repo)
            tests_dir = source_repo / "tests"
            tests_dir.mkdir()
            (tests_dir / "sample.py").write_text("def existing():\n    pass\n", encoding="utf-8")
            _run(["git", "add", "."], cwd=source_repo)
            _run(["git", "commit", "-m", "initial"], cwd=source_repo)
            commit = _run(["git", "rev-parse", "HEAD"], cwd=source_repo).stdout.strip()

            test_patch = (
                "diff --git a/tests/sample.py b/tests/sample.py\n"
                "--- a/tests/sample.py\n"
                "+++ b/tests/sample.py\n"
                "@@ -1,2 +1,5 @@\n"
                " def existing():\n"
                "     pass\n"
                "+\n"
                "+def generated_test():\n"
                "+    assert True\n"
            )

            manifest_path = root / "contextbench_patch.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "ctx-patch",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Apply test patch during workspace prep.",
                        "language": "python",
                        "complexity": "simple",
                        "gold_context": [
                            {
                                "file": "tests/sample.py",
                                "start_line": 1,
                                "end_line": 2,
                                "content": "def existing():\\n    pass\\n",
                            }
                        ],
                        "test_patch": test_patch,
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = ContextBenchAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")
            contents = (workspace / "tests" / "sample.py").read_text(encoding="utf-8")
            self.assertIn("generated_test", contents)

    def test_extract_changed_files_from_patch_and_strip_patch_files(self) -> None:
        patch_text = (
            "diff --git a/src/app.py b/src/app.py\n"
            "--- a/src/app.py\n"
            "+++ b/src/app.py\n"
            "@@ -1 +1 @@\n"
            "-value = 1\n"
            "+value = 2\n"
            "diff --git a/tests/test_app.py b/tests/test_app.py\n"
            "--- a/tests/test_app.py\n"
            "+++ b/tests/test_app.py\n"
            "@@ -1 +1 @@\n"
            "-x\n"
            "+y\n"
        )
        self.assertEqual(
            extract_changed_files_from_patch(patch_text),
            {"src/app.py", "tests/test_app.py"},
        )
        filtered = strip_patch_files(patch_text, {"tests/test_app.py"})
        self.assertIn("src/app.py", filtered)
        self.assertNotIn("tests/test_app.py", filtered)

    def test_contextbench_evaluation_strips_duplicate_test_patch_file_edits(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            _run(["git", "init"], cwd=source_repo)
            _run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=source_repo)
            _run(["git", "config", "user.name", "Repo Graph Pack"], cwd=source_repo)
            (source_repo / "src").mkdir()
            (source_repo / "tests").mkdir()
            (source_repo / "src" / "app.py").write_text("value = 1\n", encoding="utf-8")
            (source_repo / "tests" / "test_app.py").write_text(
                "def old_test():\n    pass\n",
                encoding="utf-8",
            )
            _run(["git", "add", "."], cwd=source_repo)
            _run(["git", "commit", "-m", "initial"], cwd=source_repo)
            commit = _run(["git", "rev-parse", "HEAD"], cwd=source_repo).stdout.strip()

            test_patch = (
                "diff --git a/tests/test_app.py b/tests/test_app.py\n"
                "--- a/tests/test_app.py\n"
                "+++ b/tests/test_app.py\n"
                "@@ -1,2 +1,5 @@\n"
                " def old_test():\n"
                "     pass\n"
                "+\n"
                "+def test_added_by_benchmark():\n"
                "+    assert True\n"
            )
            manifest_path = root / "contextbench_patch.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "ctx-strip",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Change the source value.",
                        "language": "python",
                        "complexity": "simple",
                        "gold_context": [
                            {
                                "file": "src/app.py",
                                "start_line": 1,
                                "end_line": 1,
                                "content": "value = 1",
                            }
                        ],
                        "test_patch": test_patch,
                        "test_commands": ["python3 -m pytest tests/test_app.py::test_added_by_benchmark"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            adapter = ContextBenchAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            self.assertEqual(benchmark_test_patch_files(task), {"tests/test_app.py"})
            workspace = adapter.prepare_workspace(task, root / "run")
            run_record = RunRecord(
                run_id="run-strip",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="hybrid_flat",
                model_name="test-model",
                patch_text=(
                    "diff --git a/src/app.py b/src/app.py\n"
                    "--- a/src/app.py\n"
                    "+++ b/src/app.py\n"
                    "@@ -1 +1 @@\n"
                    "-value = 1\n"
                    "+value = 2\n"
                    "diff --git a/tests/test_app.py b/tests/test_app.py\n"
                    "--- a/tests/test_app.py\n"
                    "+++ b/tests/test_app.py\n"
                    "@@ -2,3 +2,3 @@\n"
                    "     pass\n"
                    "-\n"
                    "+\n"
                    " def test_added_by_benchmark():\n"
                    "     assert True\n"
                ),
            )
            result = adapter.evaluate_run(task, workspace, run_record)
            self.assertTrue(run_record.patch_applied)
            self.assertIn("Stripped benchmark test_patch file edits before replay.", result.notes)

    def test_contextbench_adapter_accepts_workspace_diff_already_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)
            patch_text = _make_patch(source_repo)

            manifest_path = root / "contextbench.jsonl"
            manifest_path.write_text(
                json.dumps(
                    {
                        "task_id": "ctx-workspace-applied",
                        "repo": "example/repo",
                        "local_repo_path": str(source_repo),
                        "base_commit": commit,
                        "problem_statement": "Change value to 2.",
                        "language": "python",
                        "complexity": "simple",
                        "test_command": "python3 check.py",
                        "gold_context": [
                            {
                                "file": "value.txt",
                                "start_line": 1,
                                "end_line": 1,
                                "content": "1",
                            }
                        ],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            adapter = ContextBenchAdapter(manifest_path=manifest_path)
            task = adapter.load_tasks()[0]
            workspace = adapter.prepare_workspace(task, root / "run")
            (workspace / "value.txt").write_text("2\n", encoding="utf-8")

            run_record = RunRecord(
                run_id="run-workspace-applied",
                task_id=task.task_id,
                benchmark_name=task.benchmark_name,
                condition_name="graph_pack",
                model_name="test-model",
                patch_text=patch_text,
                metadata={"workspace_diff_already_applied": True},
            )
            result = adapter.evaluate_run(task, workspace, run_record)

            self.assertTrue(result.resolved)
            self.assertTrue(result.tests_passed)
            self.assertTrue(run_record.patch_applied)
            self.assertIn("workspace-editing runner", " ".join(result.notes))

    def test_remote_repo_uses_local_mirror_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            source_repo = root / "source-repo"
            source_repo.mkdir()
            commit = _init_git_repo(source_repo)
            cache_dir = root / "mirror-cache"
            previous_cache = os.environ.get("RGP_REPO_CACHE_DIR")
            os.environ["RGP_REPO_CACHE_DIR"] = str(cache_dir)
            try:
                mirror_path = ensure_repo_mirror(str(source_repo))
                self.assertTrue(mirror_path.exists())
                self.assertEqual(mirror_path.name, mirror_name_for_url(str(source_repo)))

                manifest_path = root / "remoteish.jsonl"
                manifest_path.write_text(
                    json.dumps(
                        {
                            "task_id": "mirror-1",
                            "repo": "example/repo",
                            "repo_url": str(source_repo),
                            "base_commit": commit,
                            "problem_statement": "Read from cached mirror.",
                            "language": "python",
                            "complexity": "simple",
                            "gold_files": ["value.txt"],
                        }
                    )
                    + "\n",
                    encoding="utf-8",
                )

                adapter = SweBenchVerifiedAdapter(manifest_path=manifest_path)
                task = adapter.load_tasks()[0]
                workspace = adapter.prepare_workspace(task, root / "run")
                self.assertTrue((workspace / ".git").exists())
                self.assertEqual((workspace / "value.txt").read_text(encoding="utf-8"), "1\n")
            finally:
                if previous_cache is None:
                    os.environ.pop("RGP_REPO_CACHE_DIR", None)
                else:
                    os.environ["RGP_REPO_CACHE_DIR"] = previous_cache


if __name__ == "__main__":
    unittest.main()

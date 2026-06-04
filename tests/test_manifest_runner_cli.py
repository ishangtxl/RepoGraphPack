from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ManifestRunnerCliTest(unittest.TestCase):
    def test_dry_run_lists_tasks_and_conditions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            manifest = root / "tasks.jsonl"
            rows = [
                {
                    "task_id": "t1",
                    "repo": "org/repo-a",
                    "repo_url": "https://github.com/org/repo-a.git",
                    "base_commit": "a1",
                    "problem_statement": "Task one",
                    "language": "python",
                    "complexity": "simple",
                    "gold_context": [{"file": "a.py", "start_line": 1, "end_line": 2, "content": ""}],
                },
                {
                    "task_id": "t2",
                    "repo": "org/repo-b",
                    "repo_url": "https://github.com/org/repo-b.git",
                    "base_commit": "b1",
                    "problem_statement": "Task two",
                    "language": "python",
                    "complexity": "simple",
                    "gold_context": [{"file": "b.py", "start_line": 1, "end_line": 2, "content": ""}],
                },
            ]
            manifest.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "repo_graph_pack.cli.run_manifest",
                    "--benchmark",
                    "contextbench",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "no_retrieval",
                    "bm25_flat",
                    "--model-name",
                    "opus",
                    "--built-in-runner",
                    "claude_foundry",
                    "--run-root",
                    str(root / "runs"),
                    "--max-tasks",
                    "1",
                    "--dry-run",
                ],
                cwd=str(Path(__file__).resolve().parents[1]),
                env={"PYTHONPATH": "src"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["task_count"], 1)
            self.assertEqual(payload["task_ids"], ["t1"])
            self.assertEqual(payload["conditions"], ["no_retrieval", "bm25_flat"])

    def test_dry_run_accepts_claude_code_runner(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            manifest = root / "tasks.jsonl"
            row = {
                "task_id": "t1",
                "repo": "org/repo-a",
                "repo_url": "https://github.com/org/repo-a.git",
                "base_commit": "a1",
                "problem_statement": "Task one",
                "language": "python",
                "complexity": "simple",
                "gold_context": [{"file": "a.py", "start_line": 1, "end_line": 2, "content": ""}],
            }
            manifest.write_text(json.dumps(row) + "\n", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "repo_graph_pack.cli.run_manifest",
                    "--benchmark",
                    "contextbench",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack",
                    "--model-name",
                    "opus",
                    "--built-in-runner",
                    "claude_code",
                    "--run-root",
                    str(root / "runs"),
                    "--dry-run",
                ],
                cwd=str(Path(__file__).resolve().parents[1]),
                env={"PYTHONPATH": "src"},
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_dry_run_records_graph_ablation_knobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            manifest = root / "tasks.jsonl"
            row = {
                "task_id": "t1",
                "repo": "org/repo-a",
                "repo_url": "https://github.com/org/repo-a.git",
                "base_commit": "a1",
                "problem_statement": "Task one",
                "language": "python",
                "complexity": "simple",
                "gold_context": [{"file": "a.py", "start_line": 1, "end_line": 2, "content": ""}],
            }
            manifest.write_text(json.dumps(row) + "\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "repo_graph_pack.cli.run_manifest",
                    "--benchmark",
                    "contextbench",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack",
                    "--model-name",
                    "gpt-5.5",
                    "--model-command",
                    "python -m fake.runner",
                    "--run-root",
                    str(root / "runs"),
                    "--disable-call-expansion",
                    "--disable-line-anchoring",
                    "--disable-local-retrieval-gate",
                    "--max-input-tokens",
                    "4000",
                    "--max-injected-files",
                    "3",
                    "--max-snippets-per-file",
                    "2",
                    "--dry-run",
                ],
                cwd=str(Path(__file__).resolve().parents[1]),
                env={"PYTHONPATH": "src"},
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            payload = json.loads(result.stdout)
            self.assertTrue(payload["disable_call_expansion"])
            self.assertTrue(payload["disable_line_anchoring"])
            self.assertTrue(payload["disable_local_retrieval_gate"])
            self.assertEqual(payload["max_input_tokens"], 4000)
            self.assertEqual(payload["max_injected_files"], 3)
            self.assertEqual(payload["max_snippets_per_file"], 2)


if __name__ == "__main__":
    unittest.main()

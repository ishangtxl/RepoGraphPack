from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path


class DeployParallelBenchmarkScriptTest(unittest.TestCase):
    def test_dry_run_accepts_claude_code_backend_without_secrets(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "tasks.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "task_id": "task-a",
                        "repo": "org/repo",
                        "base_commit": "abc123",
                        "problem_statement": "Fix bug",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "bash",
                    "scripts/deploy_parallel_benchmark.sh",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack",
                    "--tasks-per-container",
                    "1",
                    "--run-name",
                    "dry_claude_code",
                    "--container-prefix",
                    "dry-claude-code",
                    "--model-backend",
                    "claude_code",
                    "--model-name",
                    "opus",
                    "--max-turns",
                    "40",
                    "--dry-run",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("Model backend: claude_code", result.stdout)
            self.assertIn("Model: opus", result.stdout)
            self.assertIn("Max turns: 40", result.stdout)
            self.assertIn("Repair env setup: true", result.stdout)
            self.assertIn("[DRY RUN] Would deploy 1 containers", result.stdout)
            self.assertNotIn("ANTHROPIC_FOUNDRY_API_KEY", result.stdout)

    def test_dry_run_accepts_swebench_verified_benchmark(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "tasks.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "task_id": "task-a",
                        "repo": "org/repo",
                        "base_commit": "abc123",
                        "problem_statement": "Fix bug",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "bash",
                    "scripts/deploy_parallel_benchmark.sh",
                    "--benchmark",
                    "swebench_verified",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack",
                    "--tasks-per-container",
                    "1",
                    "--run-name",
                    "dry_swebench",
                    "--container-prefix",
                    "dry-swebench",
                    "--model-backend",
                    "codex_cli",
                    "--model-name",
                    "gpt-5.5",
                    "--dry-run",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("Benchmark: swebench_verified", result.stdout)
            self.assertIn("Model backend: codex_cli", result.stdout)
            self.assertIn("Model: gpt-5.5", result.stdout)
            self.assertIn("Repair env setup: true", result.stdout)
            self.assertIn("BENCHMARK=swebench_verified", result.stdout)
            self.assertIn("RGP_PREPARE_REPAIR_ENV=true", result.stdout)

    def test_dry_run_accepts_low_risk_graph_ablation_conditions(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "tasks.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "task_id": "task-a",
                        "repo": "org/repo",
                        "base_commit": "abc123",
                        "problem_statement": "Fix bug",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "bash",
                    "scripts/deploy_parallel_benchmark.sh",
                    "--benchmark",
                    "swebench_verified",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack_no_line_anchoring,graph_pack_smaller_budget,graph_pack_larger_budget",
                    "--tasks-per-container",
                    "1",
                    "--run-name",
                    "dry_graph_ablation",
                    "--container-prefix",
                    "dry-graph-ablation",
                    "--model-backend",
                    "codex_cli",
                    "--model-name",
                    "gpt-5.5",
                    "--dry-run",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("graph_pack_no_line_anchoring: 1 containers", result.stdout)
            self.assertIn("graph_pack_smaller_budget: 1 containers", result.stdout)
            self.assertIn("graph_pack_larger_budget: 1 containers", result.stdout)

    def test_dry_run_accepts_equal_budget_flat_conditions(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "tasks.jsonl"
            manifest.write_text(
                json.dumps(
                    {
                        "task_id": "task-a",
                        "repo": "org/repo",
                        "base_commit": "abc123",
                        "problem_statement": "Fix bug",
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = subprocess.run(
                [
                    "bash",
                    "scripts/deploy_parallel_benchmark.sh",
                    "--benchmark",
                    "swebench_verified",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "bm25_flat_equal_budget,hybrid_flat_equal_budget",
                    "--tasks-per-container",
                    "1",
                    "--run-name",
                    "dry_equal_budget",
                    "--container-prefix",
                    "dry-equal-budget",
                    "--model-backend",
                    "codex_cli",
                    "--model-name",
                    "gpt-5.5",
                    "--dry-run",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertEqual(result.returncode, 0, msg=result.stderr)
            self.assertIn("bm25_flat_equal_budget: 1 containers", result.stdout)
            self.assertIn("hybrid_flat_equal_budget: 1 containers", result.stdout)
            self.assertIn("EQUAL_BUDGET_MAX_INJECTED_FILES=3", result.stdout)
            self.assertIn("EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE=2", result.stdout)

    def test_dry_run_rejects_unsupported_graph_ablation_condition(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmpdir:
            manifest = Path(tmpdir) / "tasks.jsonl"
            manifest.write_text('{"task_id": "task-a"}\n', encoding="utf-8")

            result = subprocess.run(
                [
                    "bash",
                    "scripts/deploy_parallel_benchmark.sh",
                    "--manifest",
                    str(manifest),
                    "--conditions",
                    "graph_pack_no_ast_symbols",
                    "--dry-run",
                ],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("Unsupported condition", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()

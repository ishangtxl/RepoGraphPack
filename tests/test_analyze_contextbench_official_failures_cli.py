from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.cli.analyze_contextbench_official_failures import main


class AnalyzeContextBenchOfficialFailuresCliTest(unittest.TestCase):
    def test_writes_official_failure_buckets_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            manifest = root / "manifest.jsonl"
            tasks = [
                ("task-a", "repo/a"),
                ("task-b", "repo/a"),
                ("task-c", "repo/b"),
                ("task-d", "repo/b"),
                ("task-e", "repo/c"),
            ]
            with manifest.open("w", encoding="utf-8") as handle:
                for task_id, repo in tasks:
                    handle.write(
                        json.dumps(
                            {
                                "task_id": task_id,
                                "repo": repo,
                                "language": "python",
                                "complexity": "simple",
                            }
                        )
                        + "\n"
                    )

            official_dir = root / "official"
            official_dir.mkdir()
            write_condition(
                official_dir / "official_bm25_flat.jsonl",
                {
                    "task-a": 0.0,
                    "task-b": 0.2,
                    "task-c": 0.8,
                    "task-d": 0.0,
                    "task-e": 0.0,
                },
            )
            write_condition(
                official_dir / "official_hybrid_flat.jsonl",
                {
                    "task-a": 0.0,
                    "task-b": 0.1,
                    "task-c": 0.3,
                    "task-d": 0.9,
                    "task-e": 0.0,
                },
            )
            write_condition(
                official_dir / "official_graph_pack_no_call.jsonl",
                {
                    "task-a": 0.0,
                    "task-b": 0.6,
                    "task-c": 0.0,
                    "task-d": 0.0,
                    "task-e": 0.0,
                },
            )
            write_condition(
                official_dir / "official_graph_pack.jsonl",
                {
                    "task-a": 0.0,
                    "task-b": 0.9,
                    "task-c": 0.0,
                    "task-d": 0.0,
                    "task-e": None,
                },
                error_task_ids={"task-e"},
            )
            write_condition(
                official_dir / "official_no_retrieval.jsonl",
                {task_id: None for task_id, _repo in tasks},
                error_task_ids={task_id for task_id, _repo in tasks},
            )

            output_dir = root / "out"
            report = root / "report.md"
            stdout = io.StringIO()
            with patch(
                "sys.argv",
                [
                    "analyze_contextbench_official_failures",
                    "--manifest",
                    str(manifest),
                    "--official-dir",
                    str(official_dir),
                    "--output-dir",
                    str(output_dir),
                    "--report-output",
                    str(report),
                ],
            ):
                with redirect_stdout(stdout):
                    main()

            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["primary_valid_tasks"], 4)
            self.assertEqual(summary["zero_score_all_methods"], 1)
            self.assertEqual(summary["graph_only_wins"], 1)
            self.assertEqual(summary["bm25_only_wins"], 1)
            self.assertEqual(summary["hybrid_only_wins"], 1)
            self.assertEqual(summary["call_expansion_wins"], 1)
            self.assertEqual(summary["call_expansion_losses"], 0)

            self.assertEqual(csv_row_count(output_dir / "zero_score_all_methods_official.csv"), 1)
            self.assertEqual(csv_row_count(output_dir / "graph_only_wins_official.csv"), 1)
            self.assertEqual(csv_row_count(output_dir / "bm25_only_wins_official.csv"), 1)
            self.assertEqual(csv_row_count(output_dir / "hybrid_only_wins_official.csv"), 1)
            self.assertEqual(csv_row_count(output_dir / "call_expansion_wins_official.csv"), 1)
            self.assertEqual(csv_row_count(output_dir / "skipped_or_invalid_official_rows.csv"), 6)

            report_text = report.read_text(encoding="utf-8")
            self.assertIn("retrieval/localization evidence only", report_text)
            self.assertIn("not repair `Pass@1`", report_text)


def write_condition(path: Path, scores: dict[str, float | None], error_task_ids: set[str] | None = None) -> None:
    errors = error_task_ids or set()
    with path.open("w", encoding="utf-8") as handle:
        for task_id, score in scores.items():
            if task_id in errors:
                handle.write(json.dumps({"instance_id": task_id, "error": "no_context_extracted"}) + "\n")
                continue
            handle.write(
                json.dumps(
                    {
                        "instance_id": task_id,
                        "final": {
                            "file": {"coverage": score, "precision": score},
                            "line": {"coverage": score, "precision": score},
                        },
                        "trajectory": {
                            "auc_coverage": {"file": score, "line": score},
                            "redundancy": {"file": 0.0, "line": 0.0},
                        },
                    }
                )
                + "\n"
            )


def csv_row_count(path: Path) -> int:
    lines = path.read_text(encoding="utf-8").splitlines()
    return max(0, len(lines) - 1)


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.cli.summarize_contextbench_official import main


class SummarizeContextBenchOfficialCliTest(unittest.TestCase):
    def test_summary_aggregates_valid_rows_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "official.jsonl"
            rows = [
                {
                    "instance_id": "a",
                    "final": {"file": {"coverage": 1.0, "precision": 0.5}},
                    "trajectory": {"auc_coverage": {"file": 0.75}, "redundancy": {"file": 0.25}},
                    "editloc": {"recall": 0.0, "precision": 0.0},
                },
                {
                    "instance_id": "b",
                    "final": {"file": {"coverage": 0.0, "precision": 0.25}},
                    "trajectory": {"auc_coverage": {"file": 0.5}, "redundancy": {"file": 0.75}},
                    "editloc": {"recall": 1.0, "precision": 0.5},
                },
                {"instance_id": "c", "error": "checkout_failed"},
            ]
            with path.open("w", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")

            stdout = io.StringIO()
            with patch("sys.argv", ["summarize_contextbench_official", "--input", str(path)]):
                with redirect_stdout(stdout):
                    main()

            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["num_total"], 3)
            self.assertEqual(payload["num_valid"], 2)
            self.assertEqual(payload["error_counts"], {"checkout_failed": 1})
            self.assertEqual(payload["averages"]["final_file_coverage"], 0.5)
            self.assertEqual(payload["averages"]["final_file_precision"], 0.375)
            self.assertEqual(payload["averages"]["traj_auc_file"], 0.625)
            self.assertEqual(payload["averages"]["traj_redundancy_file"], 0.5)
            self.assertEqual(payload["averages"]["editloc_recall"], 0.5)


if __name__ == "__main__":
    unittest.main()

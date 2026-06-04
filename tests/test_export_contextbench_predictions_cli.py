from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.cli.export_contextbench_predictions import main


class ExportContextBenchPredictionsCliTest(unittest.TestCase):
    def test_exporter_collects_contextbench_predictions_from_bundles(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            first_bundle = root / "graph_pack" / "task-a" / "workspace" / ".artifacts" / "evaluation_bundle.json"
            first_bundle.parent.mkdir(parents=True, exist_ok=True)
            first_bundle.write_text(
                json.dumps(
                    {
                        "contextbench_prediction": {
                            "instance_id": "ctx-a",
                            "traj_data": {
                                "pred_steps": [],
                                "pred_files": ["a.py"],
                                "pred_spans": {"a.py": [{"start": 1, "end": 3}]},
                            },
                            "model_patch": "",
                            "condition": "graph_pack",
                        }
                    },
                    ensure_ascii=True,
                ),
                encoding="utf-8",
            )

            second_bundle = root / "graph_pack" / "task-b" / "workspace" / ".artifacts" / "evaluation_bundle.json"
            second_bundle.parent.mkdir(parents=True, exist_ok=True)
            second_bundle.write_text(json.dumps({"evaluation": {"resolved": True}}), encoding="utf-8")

            third_bundle = root / "hybrid_flat" / "task-c" / "workspace" / ".artifacts" / "evaluation_bundle.json"
            third_bundle.parent.mkdir(parents=True, exist_ok=True)
            third_bundle.write_text(
                json.dumps(
                    {
                        "contextbench_prediction": {
                            "instance_id": "ctx-c",
                            "traj_data": {
                                "pred_steps": [],
                                "pred_files": ["c.py"],
                                "pred_spans": {},
                            },
                            "model_patch": "",
                            "condition": "hybrid_flat",
                        }
                    },
                    ensure_ascii=True,
                ),
                encoding="utf-8",
            )

            output_path = root / "pred.jsonl"
            stdout = io.StringIO()
            with patch(
                "sys.argv",
                [
                    "export_contextbench_predictions",
                    "--input-root",
                    str(root),
                    "--output",
                    str(output_path),
                ],
            ):
                with redirect_stdout(stdout):
                    main()

            rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual([row["instance_id"] for row in rows], ["ctx-a", "ctx-c"])
            self.assertEqual([row["condition"] for row in rows], ["graph_pack", "hybrid_flat"])
            summary = json.loads(stdout.getvalue())
            self.assertEqual(summary["prediction_count"], 2)
            self.assertEqual(summary["skipped_without_contextbench_prediction"], 1)

    def test_exporter_preserves_underlying_condition_for_ablation_relabeling(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            bundle = root / "graph_pack" / "task-a" / "workspace" / ".artifacts" / "evaluation_bundle.json"
            bundle.parent.mkdir(parents=True, exist_ok=True)
            bundle.write_text(
                json.dumps(
                    {
                        "contextbench_prediction": {
                            "instance_id": "ctx-a",
                            "traj_data": {"pred_steps": [], "pred_files": ["a.py"], "pred_spans": {}},
                            "model_patch": "",
                            "condition": "graph_pack",
                        }
                    },
                    ensure_ascii=True,
                ),
                encoding="utf-8",
            )

            output_path = root / "pred.jsonl"
            stdout = io.StringIO()
            with patch(
                "sys.argv",
                [
                    "export_contextbench_predictions",
                    "--input-root",
                    str(root),
                    "--output",
                    str(output_path),
                ],
            ):
                with redirect_stdout(stdout):
                    main()

            rows = [json.loads(line) for line in output_path.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["condition"], "graph_pack")


if __name__ == "__main__":
    unittest.main()

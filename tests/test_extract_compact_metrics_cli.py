from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.cli.extract_compact_metrics import extract_compact_metrics


class ExtractCompactMetricsCliTest(unittest.TestCase):
    def test_extracts_retrieval_repair_and_token_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            telemetry = Path(tmpdir) / "telemetry.jsonl"
            telemetry.write_text(
                "\n".join(
                    json.dumps(event, ensure_ascii=True)
                    for event in [
                        {
                            "event_type": "context_prepared",
                            "payload": {
                                "task_id": "task-a",
                                "section_count": 4,
                                "retrieved_artifact_count": 6,
                                "injected_chars": 1200,
                            },
                        },
                        {
                            "event_type": "model_run_completed",
                            "payload": {
                                "task_id": "task-a",
                                "turn_count": 2,
                                "input_tokens": 100,
                                "output_tokens": 20,
                                "cached_input_tokens": 10,
                                "cost_usd": 0.12,
                                "latency_seconds": 3.5,
                                "tool_call_count": 3,
                                "tool_counts": {"Read": 2, "Edit": 1},
                                "patch_nonempty": True,
                                "patch_chars": 55,
                                "diff_guard_failed": False,
                                "diff_guard_attempts": 1,
                                "claude_is_error": False,
                                "claude_terminal_reason": "end_turn",
                                "claude_api_error_status": None,
                                "claude_num_turns": 2,
                                "subprocess_returncode": 0,
                                "runner_stderr_tail": "",
                                "runner_stdout_tail": "{\"type\":\"result\"}",
                            },
                        },
                        {
                            "event_type": "repair_env_prepared",
                            "payload": {
                                "task_id": "task-a",
                                "attempted": True,
                                "success": True,
                                "python_path": "/tmp/repair-env/bin/python",
                                "message": "ready",
                                "command_count": 3,
                            },
                        },
                        {
                            "event_type": "task_evaluated",
                            "payload": {
                                "task_id": "task-a",
                                "resolved": True,
                                "tests_passed": True,
                                "patch_applied": True,
                                "patch_apply": {"applied": True, "message": "ok"},
                                "test_command_count": 2,
                                "failed_test_command_count": 1,
                                "first_failed_test_command": "python3 -m pytest tests/test_bug.py",
                                "first_failed_test_returncode": 1,
                                "first_failed_test_summary": "=============================== 1 error in 0.04s ===============================",
                                "first_failed_test_stdout_tail": (
                                    "tests/test_bug.py:1: in <module>\n"
                                    "E   ModuleNotFoundError: No module named 'pkg_resources'\n"
                                    "=============================== 1 error in 0.04s ==============================="
                                ),
                                "first_failed_test_stderr_tail": "",
                                "metrics": {
                                    "file_context_precision": 0.5,
                                    "file_context_recall": 1.0,
                                    "file_context_f1": 0.667,
                                    "line_context_precision": 0.1,
                                    "line_context_recall": 0.2,
                                    "line_context_f1": 0.133,
                                },
                            },
                        },
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            rows = extract_compact_metrics(telemetry)

        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["task_id"], "task-a")
        self.assertEqual(row["file_f1"], 0.667)
        self.assertEqual(row["line_f1"], 0.133)
        self.assertTrue(row["resolved"])
        self.assertTrue(row["tests_passed"])
        self.assertTrue(row["patch_nonempty"])
        self.assertTrue(row["patch_applied"])
        self.assertEqual(row["patch_apply_message"], "ok")
        self.assertEqual(row["input_tokens"], 100)
        self.assertEqual(row["output_tokens"], 20)
        self.assertEqual(row["injected_chars"], 1200)
        self.assertEqual(row["injected_tokens_est"], 300)
        self.assertEqual(row["tool_counts"], {"Read": 2, "Edit": 1})
        self.assertEqual(row["subprocess_returncode"], 0)
        self.assertEqual(row["runner_stdout_tail"], "{\"type\":\"result\"}")
        self.assertEqual(row["test_command_count"], 2)
        self.assertEqual(row["failed_test_command_count"], 1)
        self.assertEqual(row["first_failed_test_command"], "python3 -m pytest tests/test_bug.py")
        self.assertEqual(row["first_failed_test_returncode"], 1)
        self.assertEqual(row["first_failed_test_summary"], "E   ModuleNotFoundError: No module named 'pkg_resources'")
        self.assertTrue(row["repair_env_attempted"])
        self.assertTrue(row["repair_env_success"])
        self.assertEqual(row["repair_env_python_path"], "/tmp/repair-env/bin/python")


if __name__ == "__main__":
    unittest.main()

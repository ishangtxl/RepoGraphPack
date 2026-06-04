from __future__ import annotations

import os
import tempfile
import textwrap
import unittest
from pathlib import Path

from repo_graph_pack.config import ConditionName, RunConfig
from repo_graph_pack.eval.subprocess_model import (
    SubprocessModelAdapter,
    _normalize_pythonpath_for_subprocess,
)
from repo_graph_pack.eval.task import TaskComplexity, TaskInstance
from repo_graph_pack.schemas import ContextSection, PreparedContext


class SubprocessModelAdapterTest(unittest.TestCase):
    def test_subprocess_model_contract_writes_and_reads_json_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            workspace = root / "workspace"
            workspace.mkdir()

            script_path = root / "runner.py"
            script_path.write_text(
                textwrap.dedent(
                    """
                    import json
                    import os
                    from pathlib import Path

                    output_path = Path(os.environ["RGP_OUTPUT_PATH"])
                    payload = {
                        "assistant_text": "done",
                        "patch_text": "diff --git a/a b/a",
                        "turns": [
                            {
                                "turn_index": 1,
                                "assistant_text": "done",
                                "usage": {
                                    "input_tokens": 10,
                                    "output_tokens": 4,
                                    "cached_input_tokens": 3,
                                    "cost_usd": 0.001,
                                    "latency_seconds": 0.5,
                                },
                            }
                        ],
                    }
                    output_path.write_text(json.dumps(payload), encoding="utf-8")
                    """
                ),
                encoding="utf-8",
            )

            adapter = SubprocessModelAdapter(command=["python3", str(script_path)])
            task = TaskInstance(
                benchmark_name="fakebench",
                task_id="task-1",
                repo="example/repo",
                base_commit="abc123",
                problem_statement="Fix the bug.",
                language="python",
                complexity=TaskComplexity.SIMPLE,
            )
            context = PreparedContext(
                sections=[
                    ContextSection(
                        title="Task",
                        purpose="Test payload writing.",
                        body="Fix the bug.",
                    )
                ],
                injected_text="Fix the bug.",
            )
            config = RunConfig(
                benchmark_name="fakebench",
                condition=ConditionName.NO_RETRIEVAL,
                model_name="test-model",
            )

            record = adapter.run_task(task, workspace, context, config)

            self.assertEqual(record.patch_text, "diff --git a/a b/a")
            self.assertEqual(record.total_input_tokens, 10)
            self.assertEqual(record.total_cached_input_tokens, 3)
            self.assertEqual(len(record.turns), 1)

    def test_pythonpath_is_made_absolute_for_workspace_subprocesses(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            previous = Path.cwd()
            try:
                os.chdir(root)
                normalized = _normalize_pythonpath_for_subprocess("src")
            finally:
                os.chdir(previous)
            self.assertTrue(
                all(Path(part).is_absolute() for part in normalized.split(os.pathsep))
            )


if __name__ == "__main__":
    unittest.main()

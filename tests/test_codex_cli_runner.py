from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.runners import codex_cli


class CodexCliRunnerContractTest(unittest.TestCase):
    def test_load_contract_payload_reads_rgp_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            task_path = root / "task.json"
            context_json_path = root / "context.json"
            context_text_path = root / "context.txt"
            run_config_path = root / "run_config.json"
            output_path = root / "model_output.json"
            workspace = root / "workspace"
            workspace.mkdir()

            task_path.write_text(
                json.dumps(
                    {
                        "task_id": "task-1",
                        "benchmark_name": "swebench_verified",
                        "repo": "org/repo",
                        "base_commit": "abc123",
                        "problem_statement": "Fix bug.",
                        "metadata": {
                            "test_commands": ["python -m pytest tests/test_bug.py"]
                        },
                    }
                ),
                encoding="utf-8",
            )
            context_json_path.write_text(
                json.dumps({"metadata": {"retriever": "graph_pack"}}),
                encoding="utf-8",
            )
            context_text_path.write_text(
                "FILE: src/app.py\nLINES: 1-3\nbuggy code",
                encoding="utf-8",
            )
            run_config_path.write_text(
                json.dumps(
                    {
                        "model_name": "gpt-5.5",
                        "condition": "graph_pack",
                        "max_turns": 1,
                    }
                ),
                encoding="utf-8",
            )

            env = {
                "RGP_TASK_PATH": str(task_path),
                "RGP_CONTEXT_JSON_PATH": str(context_json_path),
                "RGP_CONTEXT_TEXT_PATH": str(context_text_path),
                "RGP_RUN_CONFIG_PATH": str(run_config_path),
                "RGP_WORKSPACE": str(workspace),
                "RGP_OUTPUT_PATH": str(output_path),
            }
            with patch.dict(os.environ, env, clear=True):
                payload = codex_cli.load_contract_payload()

            self.assertEqual(payload["task"]["task_id"], "task-1")
            self.assertEqual(
                payload["context_text"],
                "FILE: src/app.py\nLINES: 1-3\nbuggy code",
            )
            self.assertEqual(payload["run_config"]["model_name"], "gpt-5.5")
            self.assertEqual(payload["workspace"], str(workspace))
            self.assertEqual(payload["output_path"], str(output_path))

    def test_render_codex_config_uses_container_catalog_path(self) -> None:
        text = codex_cli.render_codex_config(
            model_name="gpt-5.5",
            model_catalog_json="/app/model-catalogs/gpt-5.5-400k.json",
            approval_policy="on-request",
        )
        self.assertIn('model = "gpt-5.5"', text)
        self.assertIn('model_provider = "azure"', text)
        self.assertIn(
            'model_catalog_json = "/app/model-catalogs/gpt-5.5-400k.json"',
            text,
        )
        self.assertIn('wire_api = "responses"', text)

    def test_build_codex_command_uses_exec_json_and_workspace(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            command = codex_cli.build_codex_command(
                codex_bin="/usr/local/bin/codex",
                workspace=Path("/workspace"),
                model_name="gpt-5.5",
                output_last_message=Path("/tmp/last.txt"),
            )
        self.assertEqual(command[:2], ["/usr/local/bin/codex", "exec"])
        self.assertIn("--json", command)
        self.assertIn("--model", command)
        self.assertIn("gpt-5.5", command)
        self.assertIn("--cd", command)
        self.assertIn("/workspace", command)
        self.assertIn("--full-auto", command)

    def test_build_codex_command_can_use_explicit_dangerous_bypass(self) -> None:
        with patch.dict(os.environ, {"RGP_CODEX_BYPASS_APPROVALS": "true"}, clear=True):
            command = codex_cli.build_codex_command(
                codex_bin="/usr/local/bin/codex",
                workspace=Path("/workspace"),
                model_name="gpt-5.5",
                output_last_message=Path("/tmp/last.txt"),
            )
        self.assertIn("--dangerously-bypass-approvals-and-sandbox", command)
        self.assertNotIn("--full-auto", command)

    def test_build_output_payload_records_workspace_diff_and_codex_events(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            payload = codex_cli.build_output_payload(
                task={"task_id": "task-1", "benchmark_name": "swebench_verified"},
                run_config={"condition": "graph_pack", "model_name": "gpt-5.5"},
                prompt_text="fix bug",
                assistant_text="done",
                patch_text=(
                    "diff --git a/a.py b/a.py\n"
                    "--- a/a.py\n"
                    "+++ b/a.py\n"
                    "@@ -1 +1 @@\n"
                    "-a\n"
                    "+b\n"
                ),
                events=[{"type": "message"}, {"type": "turn_context"}],
                process_returncode=0,
                stderr="",
            )
        self.assertEqual(payload["task_id"], "task-1")
        self.assertEqual(payload["model_name"], "gpt-5.5")
        self.assertTrue(payload["patch_text"].startswith("diff --git"))
        self.assertTrue(payload["metadata"]["workspace_diff_already_applied"])
        self.assertEqual(payload["metadata"]["codex_event_count"], 2)
        self.assertTrue(payload["metadata"]["codex_full_auto"])
        self.assertEqual(payload["metadata"]["codex_approval_policy"], "never")

    def test_build_repair_prompt_derives_test_command_from_patch_when_manifest_list_empty(self) -> None:
        prompt = codex_cli.build_repair_prompt(
            task={
                "problem_statement": "Fix Sympy lambdify.",
                "metadata": {
                    "test_commands": [],
                    "test_patch": "\n".join(
                        [
                            "diff --git a/sympy/utilities/tests/test_lambdify.py b/sympy/utilities/tests/test_lambdify.py",
                            "--- a/sympy/utilities/tests/test_lambdify.py",
                            "+++ b/sympy/utilities/tests/test_lambdify.py",
                            "@@ -1 +1 @@",
                            "-x",
                            "+y",
                        ]
                    ),
                },
            },
            context_text="FILE: sympy/utilities/lambdify.py",
            workspace=Path("/workspace"),
        )

        self.assertIn(
            "python3 -m pytest sympy/utilities/tests/test_lambdify.py",
            prompt,
        )

    def test_run_contract_writes_output_path_from_workspace_diff(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            task_path = root / "task.json"
            context_json_path = root / "context.json"
            context_text_path = root / "context.txt"
            run_config_path = root / "run_config.json"
            output_path = root / "model_output.json"
            workspace = root / "workspace"
            workspace.mkdir()
            subprocess.run(["git", "init"], cwd=workspace, check=True, capture_output=True)
            subprocess.run(
                ["git", "config", "user.email", "repo-graph-pack@example.com"],
                cwd=workspace,
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Repo Graph Pack"],
                cwd=workspace,
                check=True,
                capture_output=True,
            )
            (workspace / "app.py").write_text("bad\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=workspace, check=True, capture_output=True)
            subprocess.run(
                ["git", "commit", "-m", "initial"],
                cwd=workspace,
                check=True,
                capture_output=True,
            )

            task_path.write_text(
                json.dumps(
                    {
                        "task_id": "task-1",
                        "benchmark_name": "swebench_verified",
                        "problem_statement": "Fix bad return value.",
                        "metadata": {
                            "test_commands": ["python -m pytest tests/test_app.py"]
                        },
                    }
                ),
                encoding="utf-8",
            )
            context_json_path.write_text(json.dumps({}), encoding="utf-8")
            context_text_path.write_text("FILE: app.py\nreturn 'bad'", encoding="utf-8")
            run_config_path.write_text(
                json.dumps({"model_name": "gpt-5.5", "condition": "graph_pack"}),
                encoding="utf-8",
            )
            fake_codex = root / "fake_codex"
            fake_codex.write_text(
                "#!/usr/bin/env python3\n"
                "import json\n"
                "from pathlib import Path\n"
                "Path('app.py').write_text('good\\n')\n"
                "print(json.dumps({'type': 'message', 'role': 'assistant'}))\n",
                encoding="utf-8",
            )
            fake_codex.chmod(0o755)
            env = {
                "RGP_TASK_PATH": str(task_path),
                "RGP_CONTEXT_JSON_PATH": str(context_json_path),
                "RGP_CONTEXT_TEXT_PATH": str(context_text_path),
                "RGP_RUN_CONFIG_PATH": str(run_config_path),
                "RGP_WORKSPACE": str(workspace),
                "RGP_OUTPUT_PATH": str(output_path),
                "AZURE_OPENAI_DEPLOYMENT": "gpt-5.5",
                "RGP_CODEX_BIN": str(fake_codex),
            }

            with patch.dict(os.environ, env, clear=True):
                codex_cli.run_contract()

            output = json.loads(output_path.read_text(encoding="utf-8"))
            self.assertEqual(output["task_id"], "task-1")
            self.assertIn("diff --git", output["patch_text"])
            self.assertTrue(output["metadata"]["workspace_diff_already_applied"])


if __name__ == "__main__":
    unittest.main()

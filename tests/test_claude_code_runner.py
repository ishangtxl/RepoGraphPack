from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.runners.claude_code import (
    artifacts_from_bash_result,
    artifacts_from_read_result,
    build_claude_code_command,
    build_diff_guard_followup_prompt,
    build_claude_code_prompt,
    merge_claude_code_payloads,
    parse_claude_code_stream,
    resolve_claude_code_model_name,
    run_claude_code_session,
)


class ClaudeCodeRunnerTest(unittest.TestCase):
    def test_resolve_claude_code_model_name_uses_opus_env_for_alias(self) -> None:
        import os

        old = os.environ.get("ANTHROPIC_DEFAULT_OPUS_MODEL")
        os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"] = "claude-opus-4-5"
        try:
            self.assertEqual(resolve_claude_code_model_name("opus"), "claude-opus-4-5")
        finally:
            if old is None:
                del os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"]
            else:
                os.environ["ANTHROPIC_DEFAULT_OPUS_MODEL"] = old

    def test_build_prompt_mentions_workspace_and_tests(self) -> None:
        import os

        old_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH")
        os.environ["RGP_TEST_ENV_PYTHON_PATH"] = "/tmp/repair-env/bin/python"
        prompt = build_claude_code_prompt(
            task={"problem_statement": "Fix the bug.", "metadata": {}},
            prepared_context={"injected_text": "FILE: a.py"},
            workspace=Path("/tmp/workspace"),
            test_commands=["python3 -m pytest tests/test_bug.py::test_bug"],
        )
        if old_python is None:
            os.environ.pop("RGP_TEST_ENV_PYTHON_PATH", None)
        else:
            os.environ["RGP_TEST_ENV_PYTHON_PATH"] = old_python
        self.assertIn("Workspace root: /tmp/workspace", prompt)
        self.assertIn("Fix the bug.", prompt)
        self.assertIn("FILE: a.py", prompt)
        self.assertIn("python3 -m pytest tests/test_bug.py::test_bug", prompt)
        self.assertIn("/tmp/repair-env/bin/python", prompt)

    def test_build_command_adds_resume_only_when_present(self) -> None:
        base = build_claude_code_command("/tmp/claude", "claude-opus-4-5", 20)
        resumed = build_claude_code_command("/tmp/claude", "claude-opus-4-5", 20, resume_session_id="sess-1")
        self.assertNotIn("--resume", base)
        self.assertIn("--max-turns", base)
        self.assertIn("20", base)
        self.assertIn("--resume", resumed)
        self.assertEqual(resumed[-1], "sess-1")

    def test_diff_guard_followup_prompt_mentions_non_empty_diff(self) -> None:
        prompt = build_diff_guard_followup_prompt()
        self.assertIn("non-empty git diff", prompt)
        self.assertIn("Continue working", prompt)

    def test_run_session_marks_synthesized_workspace_diff_as_already_applied(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir) / "workspace"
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
            (workspace / "value.txt").write_text("1\n", encoding="utf-8")
            subprocess.run(["git", "add", "."], cwd=workspace, check=True, capture_output=True)
            subprocess.run(["git", "commit", "-m", "initial"], cwd=workspace, check=True, capture_output=True)

            fake_claude = Path(tmpdir) / "claude"
            fake_claude.write_text(
                "#!/usr/bin/env python3\n"
                "import json\n"
                "from pathlib import Path\n"
                "Path('value.txt').write_text('2\\n')\n"
                "print(json.dumps({'type': 'assistant', 'message': {'id': 'msg1', 'content': [{'type': 'text', 'text': 'done'}]}, 'session_id': 'sess-1'}))\n"
                "print(json.dumps({'type': 'result', 'session_id': 'sess-1', 'result': 'done', 'duration_ms': 1, 'total_cost_usd': 0, 'usage': {'input_tokens': 1, 'output_tokens': 1}}))\n",
                encoding="utf-8",
            )
            fake_claude.chmod(0o755)

            old_bin = os.environ.get("RGP_CLAUDE_CODE_BIN")
            os.environ["RGP_CLAUDE_CODE_BIN"] = str(fake_claude)
            try:
                payload = run_claude_code_session(
                    prompt="change value",
                    workspace=workspace,
                    model_name="claude-opus-4-5",
                    prepared_context={},
                    max_turns=1,
                )
            finally:
                if old_bin is None:
                    os.environ.pop("RGP_CLAUDE_CODE_BIN", None)
                else:
                    os.environ["RGP_CLAUDE_CODE_BIN"] = old_bin

            self.assertIn("+2", payload["patch_text"])
            self.assertTrue(payload["metadata"]["workspace_diff_already_applied"])

    def test_artifacts_from_read_result_builds_snippet(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            result = artifacts_from_read_result(
                {"file_path": str(workspace / "src" / "a.py")},
                {
                    "file": {
                        "filePath": str(workspace / "src" / "a.py"),
                        "content": "line1\nline2",
                        "numLines": 2,
                        "startLine": 10,
                    }
                },
                workspace=workspace,
            )
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["file_path"], "src/a.py")
            self.assertEqual(result[0]["span"]["start_line"], 10)
            self.assertEqual(result[0]["span"]["end_line"], 11)

    def test_artifacts_from_bash_result_parses_rg_output(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            result = artifacts_from_bash_result(
                {"command": "rg -n READY ."},
                {"stdout": "src/a.py:7:READY here\n"},
                workspace=workspace,
            )
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["file_path"], "src/a.py")
            self.assertEqual(result[0]["span"]["start_line"], 7)

    def test_artifacts_from_bash_result_accepts_plain_string_result(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            result = artifacts_from_bash_result(
                {"command": "rg -n READY ."},
                "src/a.py:7:READY here\n",
                workspace=workspace,
            )
            self.assertEqual(len(result), 1)
            self.assertEqual(result[0]["file_path"], "src/a.py")

    def test_parse_stream_collects_turns_and_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            hosts = workspace / "hosts.txt"
            hosts.parent.mkdir(parents=True, exist_ok=True)
            hosts.write_text("hello\nworld\n", encoding="utf-8")
            stream = [
                {
                    "type": "assistant",
                    "message": {
                        "id": "msg1",
                        "content": [
                            {"type": "tool_use", "id": "tool1", "name": "Read", "input": {"file_path": str(hosts)}}
                        ],
                    },
                    "session_id": "sess-1",
                },
                {
                    "type": "user",
                    "message": {
                        "content": [
                            {"tool_use_id": "tool1", "type": "tool_result", "content": "1\thello"}
                        ]
                    },
                    "tool_use_result": {
                        "file": {
                            "filePath": str(hosts),
                            "content": "hello\nworld\n",
                            "numLines": 2,
                            "startLine": 1,
                        }
                    },
                    "session_id": "sess-1",
                },
                {
                    "type": "assistant",
                    "message": {
                        "id": "msg2",
                        "content": [{"type": "text", "text": "READY"}],
                    },
                    "session_id": "sess-1",
                },
                {
                    "type": "result",
                    "session_id": "sess-1",
                    "result": "READY",
                    "duration_ms": 2000,
                    "total_cost_usd": 0.5,
                    "usage": {
                        "input_tokens": 10,
                        "output_tokens": 20,
                        "cache_read_input_tokens": 3,
                    },
                },
            ]
            payload = parse_claude_code_stream(
                stdout="\n".join(json.dumps(item) for item in stream),
                workspace=workspace,
                initial_section_titles=["Task", "Retrieved Files"],
                initial_prompt="prompt",
                command=["claude"],
                process_returncode=0,
                stderr="",
            )
            self.assertEqual(payload["assistant_text"], "READY")
            self.assertEqual(len(payload["turns"]), 2)
            self.assertEqual(payload["turns"][0]["tool_calls"], [f"Read({hosts})"])
            self.assertEqual(payload["turns"][0]["retrieved_artifact_ids"], ["claude_read:hosts.txt:1:2"])
            self.assertEqual(payload["turns"][0]["injected_section_titles"], ["Task", "Retrieved Files"])
            self.assertEqual(payload["turns"][-1]["usage"]["input_tokens"], 10)
            self.assertEqual(payload["turns"][-1]["usage"]["output_tokens"], 20)
            self.assertEqual(payload["turns"][-1]["usage"]["cached_input_tokens"], 3)

    def test_merge_payloads_offsets_turn_indices_and_dedupes_artifacts(self) -> None:
        base = {
            "assistant_text": "FIRST",
            "retrieved_artifacts": [{"artifact_id": "a1"}, {"artifact_id": "a2"}],
            "turns": [{"turn_index": 1}, {"turn_index": 2}],
            "metadata": {"session_id": "sess-1"},
        }
        update = {
            "assistant_text": "SECOND",
            "retrieved_artifacts": [{"artifact_id": "a2"}, {"artifact_id": "a3"}],
            "turns": [{"turn_index": 1}, {"turn_index": 2}],
            "metadata": {"diff_guard_failed": True},
        }
        merged = merge_claude_code_payloads(base, update)
        self.assertEqual(merged["assistant_text"], "SECOND")
        self.assertEqual([a["artifact_id"] for a in merged["retrieved_artifacts"]], ["a1", "a2", "a3"])
        self.assertEqual([t["turn_index"] for t in merged["turns"]], [1, 2, 3, 4])
        self.assertTrue(merged["metadata"]["diff_guard_failed"])

from __future__ import annotations

import tempfile
import unittest
from email.message import Message
from pathlib import Path
from unittest.mock import patch

from repo_graph_pack.execution import ShellCommandResult
from repo_graph_pack.runners.claude_foundry import (
    _build_initial_user_prompt,
    ObservationMaskMode,
    apply_patch_safely,
    apply_edit_observation,
    build_graph_reminder,
    choose_test_env_python,
    extract_patch_from_text,
    extract_runner_test_commands,
    build_graph_commitment_observation,
    graph_commitment_ready,
    maybe_append_graph_nudge,
    maybe_mask_observation,
    normalize_foundry_base_url,
    normalize_patch_text_local,
    normalize_shell_text,
    maybe_rewrite_to_repo_runtests,
    python_env_cache_key,
    normalize_test_command,
    parse_agent_action,
    rate_limit_wait_seconds,
    run_shell_commands_local,
    run_tests_observation,
    resolve_foundry_model_name,
    safe_workspace_path,
    should_block_graph_exploration,
)


class ClaudeFoundryRunnerTest(unittest.TestCase):
    def test_normalize_foundry_base_url_strips_curl_wrapper(self) -> None:
        raw = 'curl -X POST "https://example.services.ai.azure.com/anthropic/v1/messages"'
        self.assertEqual(
            normalize_foundry_base_url(raw),
            "https://example.services.ai.azure.com/anthropic/v1/messages",
        )

    def test_normalize_shell_text_strips_smart_quotes(self) -> None:
        self.assertEqual(normalize_shell_text('“claude-sonnet-4-5”'), "claude-sonnet-4-5")

    def test_parse_agent_action_accepts_fenced_json(self) -> None:
        payload = parse_agent_action(
            '```json\n{"action":"search","query":"auth","message":"find auth"}\n```'
        )
        assert payload is not None
        self.assertEqual(payload["action"], "search")

    def test_extract_patch_from_text_prefers_diff_fence(self) -> None:
        text = "```diff\ndiff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n```"
        self.assertTrue(extract_patch_from_text(text).startswith("diff --git"))

    def test_safe_workspace_path_rejects_escape(self) -> None:
        from pathlib import Path
        workspace = Path("/tmp/workspace").resolve()
        self.assertIsNone(safe_workspace_path(workspace, "../secret.txt"))

    def test_rate_limit_wait_prefers_header(self) -> None:
        headers = Message()
        headers["Retry-After"] = "17"
        wait = rate_limit_wait_seconds(
            body='{"error":{"message":"Please wait 60 seconds before retrying."}}',
            headers=headers,
        )
        self.assertEqual(wait, 17)

    def test_rate_limit_wait_parses_body_when_header_missing(self) -> None:
        wait = rate_limit_wait_seconds(
            body='{"error":{"message":"Please wait 43 seconds before retrying."}}',
            headers=None,
        )
        self.assertEqual(wait, 43)

    def test_extract_runner_test_commands_reads_metadata(self) -> None:
        task = {"metadata": {"test_commands": ["python3 -m pytest tests/test_file.py"]}}
        self.assertEqual(
            extract_runner_test_commands(task),
            ["python3 -m pytest tests/test_file.py"],
        )

    def test_normalize_patch_text_local_adds_diff_header(self) -> None:
        raw_patch = "--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-1\n+2"
        normalized = normalize_patch_text_local(raw_patch)
        self.assertTrue(normalized.startswith("diff --git a/value.txt b/value.txt"))

    def test_apply_patch_safely_and_run_tests_observation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subprocess_run = __import__("subprocess").run
            subprocess_run(["git", "init"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.name", "Repo Graph Pack"], cwd=str(root), check=True, capture_output=True, text=True)
            (root / "value.txt").write_text("1\n", encoding="utf-8")
            (root / "check.py").write_text(
                "from pathlib import Path\nassert Path('value.txt').read_text().strip() == '2'\n",
                encoding="utf-8",
            )
            subprocess_run(["git", "add", "."], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "commit", "-m", "initial"], cwd=str(root), check=True, capture_output=True, text=True)

            patch = "--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-1\n+2"
            result = apply_patch_safely(root, patch)
            self.assertTrue(result["applied"])

        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subprocess_run = __import__("subprocess").run
            subprocess_run(["git", "init"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.name", "Repo Graph Pack"], cwd=str(root), check=True, capture_output=True, text=True)
            (root / "value.txt").write_text("1\n", encoding="utf-8")
            (root / "check.py").write_text(
                "from pathlib import Path\nassert Path('value.txt').read_text().strip() == '2'\n",
                encoding="utf-8",
            )
            subprocess_run(["git", "add", "."], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "commit", "-m", "initial"], cwd=str(root), check=True, capture_output=True, text=True)

            patch = "--- a/value.txt\n+++ b/value.txt\n@@ -1 +1 @@\n-1\n+2"
            observation = run_tests_observation(
                workspace=root,
                patch_text=patch,
                commands=["python3 check.py"],
                limit_chars=None,
                mode=ObservationMaskMode.HEAD_TAIL,
            )
            self.assertIn("TESTS PASSED", observation)

    def test_apply_edit_observation_updates_file_and_emits_diff_preview(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subprocess_run = __import__("subprocess").run
            subprocess_run(["git", "init"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.name", "Repo Graph Pack"], cwd=str(root), check=True, capture_output=True, text=True)
            (root / "sample.py").write_text(
                "if flag:\n    raise ValueError(\"bad\")\n",
                encoding="utf-8",
            )
            subprocess_run(["git", "add", "."], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "commit", "-m", "initial"], cwd=str(root), check=True, capture_output=True, text=True)

            observation = apply_edit_observation(
                workspace=root,
                path="sample.py",
                old_text="if flag:\n    raise ValueError(\"bad\")",
                new_text="if not flag:\n    raise ValueError(\"bad\")",
                limit_chars=None,
                mode=ObservationMaskMode.HEAD_TAIL,
            )
            self.assertIn("EDIT APPLIED", observation)
            self.assertIn("diff --git", observation)

    def test_maybe_mask_observation_keeps_plain_text_when_limit_is_none(self) -> None:
        text = "hello world"
        self.assertEqual(maybe_mask_observation(text, None, ObservationMaskMode.HEAD), text)

    def test_initial_prompt_mentions_edit_file_and_run_tests(self) -> None:
        prompt = _build_initial_user_prompt(
            task={"problem_statement": "Fix the bug."},
            prepared_context={"injected_text": "Fix the bug."},
            workspace=Path("/tmp/workspace"),
            test_commands=["python3 -m pytest tests/test_demo.py::test_case"],
        )
        self.assertIn('"action":"edit_file"', prompt)
        self.assertIn("prefer run_tests before finish", prompt)

    def test_initial_prompt_includes_graph_guidance_for_graph_pack(self) -> None:
        prompt = _build_initial_user_prompt(
            task={"problem_statement": "Fix the bug."},
            prepared_context={
                "injected_text": "Fix the bug.",
                "metadata": {
                    "retriever": "graph_pack",
                    "graph_primary_files": ["src/flask/blueprints.py", "tests/test_blueprints.py"],
                },
            },
            workspace=Path("/tmp/workspace"),
            test_commands=["python3 -m pytest tests/test_demo.py::test_case"],
        )
        self.assertIn("Graph-guided guidance", prompt)
        self.assertIn("src/flask/blueprints.py", prompt)

    def test_build_graph_reminder_formats_regions(self) -> None:
        reminder = build_graph_reminder(
            [
                {
                    "file_path": "src/flask/blueprints.py",
                    "start_line": 190,
                    "end_line": 198,
                    "focus": "def __init__(...)",
                }
            ]
        )
        self.assertIn("src/flask/blueprints.py:190-198", reminder)
        self.assertIn("def __init__", reminder)

    def test_maybe_append_graph_nudge_for_repeated_primary_read(self) -> None:
        observation = maybe_append_graph_nudge(
            observation="OBSERVATION\nFILE: src/flask/blueprints.py",
            prepared_context={
                "metadata": {
                    "retriever": "graph_pack",
                    "graph_primary_files": ["src/flask/blueprints.py"],
                    "graph_primary_regions": [
                        {
                            "file_path": "src/flask/blueprints.py",
                            "start_line": 190,
                            "end_line": 198,
                            "focus": "def __init__(...)",
                        }
                    ],
                }
            },
            action="read_file",
            read_counts={"src/flask/blueprints.py": 2},
            last_path="src/flask/blueprints.py",
            search_turns_without_edit=0,
            workspace_has_live_edits=False,
        )
        self.assertIn("GRAPH GUIDANCE", observation)
        self.assertIn("src/flask/blueprints.py:190-198", observation)

    def test_graph_commitment_ready_after_primary_and_test_reads(self) -> None:
        ready = graph_commitment_ready(
            {
                "metadata": {
                    "retriever": "graph_pack",
                    "graph_primary_files": ["src/flask/blueprints.py"],
                }
            },
            {
                "src/flask/blueprints.py": 1,
                "tests/test_blueprints.py": 1,
            },
        )
        self.assertTrue(ready)

    def test_graph_commitment_ready_with_injected_test_regions_even_without_test_read(self) -> None:
        ready = graph_commitment_ready(
            {
                "metadata": {
                    "retriever": "graph_pack",
                    "graph_primary_files": ["src/flask/blueprints.py"],
                    "graph_test_regions": [
                        {
                            "file_path": "tests/test_blueprints.py",
                            "start_line": 256,
                            "end_line": 263,
                            "node_id": "tests/test_blueprints.py::test_empty_name_not_allowed",
                        }
                    ],
                }
            },
            {
                "src/flask/blueprints.py": 1,
            },
        )
        self.assertTrue(ready)

    def test_should_block_graph_exploration_after_notification(self) -> None:
        blocked = should_block_graph_exploration(
            prepared_context={
                "metadata": {
                    "retriever": "graph_pack",
                    "graph_primary_files": ["src/flask/blueprints.py"],
                }
            },
            read_counts={
                "src/flask/blueprints.py": 1,
                "tests/test_blueprints.py": 1,
            },
            graph_commitment_notified=True,
            workspace_has_live_edits=False,
        )
        self.assertTrue(blocked)

    def test_build_graph_commitment_observation_mentions_edit_when_no_edits_exist(self) -> None:
        observation = build_graph_commitment_observation(
            primary_regions=[
                {
                    "file_path": "src/flask/blueprints.py",
                    "start_line": 190,
                    "end_line": 198,
                    "focus": "def __init__(...)",
                }
            ],
            workspace_has_live_edits=False,
        )
        self.assertIn("GRAPH COMMITMENT REQUIRED", observation)
        self.assertIn("edit_file", observation)

    def test_normalize_test_command_rewrites_pytest_to_current_interpreter(self) -> None:
        command = normalize_test_command(
            "python3 -m pytest tests/test_demo.py::test_case",
            workspace=Path("/tmp/workspace"),
        )
        self.assertIn(" -m pytest tests/test_demo.py::test_case", command)
        self.assertIn("PYTHONPATH=", command)
        self.assertIn(str(Path(__import__("sys").executable)), command)

    def test_normalize_test_command_uses_container_python_in_docker_mode(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "src").mkdir()
            command = normalize_test_command(
                "python3 -m pytest tests/test_demo.py::test_case",
                workspace=workspace,
                docker_mode=True,
            )
        self.assertIn("PYTHONPATH='/workspace/src:/workspace:${PYTHONPATH}'", command)
        self.assertIn("python -m pytest tests/test_demo.py::test_case", command)
        self.assertNotIn(str(Path(__import__("sys").executable)), command)

    def test_normalize_test_command_quotes_parametrized_pytest_node_ids(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            command = normalize_test_command(
                "python3 -m pytest tests/test_demo.py::test_case[(1, 2)]",
                workspace=workspace,
                docker_mode=True,
            )
        self.assertIn("python -m pytest", command)
        self.assertIn("'tests/test_demo.py::test_case[(1,'", command)
        self.assertIn("'2)]'", command)

    def test_normalize_test_command_falls_back_when_quotes_are_malformed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            command = normalize_test_command(
                "python3 -m pytest test_example User isn't active",
                workspace=workspace,
                docker_mode=True,
            )
        self.assertIn("python -m pytest", command)
        self.assertIn("User", command)
        self.assertIn("isn", command)

    def test_maybe_rewrite_to_repo_runtests_for_tests_py_module(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            tests_dir = workspace / "tests"
            tests_dir.mkdir()
            (tests_dir / "runtests.py").write_text("print('ok')\n", encoding="utf-8")
            rewritten = maybe_rewrite_to_repo_runtests(
                workspace=workspace,
                python_exec="python",
                args=["tests/validators/tests.py"],
            )
        self.assertEqual(rewritten, ["python", "tests/runtests.py", "validators"])

    def test_normalize_test_command_rewrites_to_repo_runtests_when_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            tests_dir = workspace / "tests"
            tests_dir.mkdir()
            (tests_dir / "runtests.py").write_text("print('ok')\n", encoding="utf-8")
            command = normalize_test_command(
                "python3 -m pytest tests/validators/tests.py",
                workspace=workspace,
                docker_mode=True,
            )
        self.assertIn("python tests/runtests.py validators", command)

    def test_run_shell_commands_local_skips_host_env_when_docker_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "src").mkdir()
            captured: dict[str, list[str]] = {}

            def fake_run_shell_commands_docker(commands, cwd):
                captured["commands"] = commands
                return [
                    ShellCommandResult(
                        command=commands[0],
                        returncode=0,
                        stdout="ok",
                        stderr="",
                    )
                ]

            with patch(
                "repo_graph_pack.runners.claude_foundry.should_use_docker_tests",
                return_value=True,
            ), patch(
                "repo_graph_pack.runners.claude_foundry.ensure_python_test_env",
                side_effect=AssertionError("host env should not be created for docker runs"),
            ), patch(
                "repo_graph_pack.runners.claude_foundry.run_shell_commands_docker",
                side_effect=fake_run_shell_commands_docker,
            ):
                results = run_shell_commands_local(
                    ["python3 -m pytest tests/test_demo.py::test_case"],
                    cwd=workspace,
                )

        self.assertEqual(results[0]["returncode"], 0)
        self.assertIn(
            "PYTHONPATH='/workspace/src:/workspace:${PYTHONPATH}'",
            captured["commands"][0],
        )
        self.assertIn("python -m pytest tests/test_demo.py::test_case", captured["commands"][0])
        self.assertNotIn(str(Path.home()), captured["commands"][0])

    def test_choose_test_env_python_prefers_python312_when_available(self) -> None:
        with patch("repo_graph_pack.runners.claude_foundry.resolve_python_candidate") as mock_resolve, patch(
            "repo_graph_pack.runners.claude_foundry.python_interpreter_version"
        ) as mock_version:
            def resolve_side_effect(candidate):
                mapping = {
                    "python3.12": "/opt/homebrew/bin/python3.12",
                    "python3.11": "/opt/homebrew/bin/python3.11",
                    "python3.10": None,
                }
                if candidate in mapping:
                    return mapping[candidate]
                return candidate

            def version_side_effect(path):
                if "3.12" in path:
                    return "3.12.11"
                if "3.11" in path:
                    return "3.11.11"
                return "3.13.3"

            mock_resolve.side_effect = resolve_side_effect
            mock_version.side_effect = version_side_effect
            chosen = choose_test_env_python()
            self.assertEqual(chosen, "/opt/homebrew/bin/python3.12")

    def test_python_env_cache_key_includes_python_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            subprocess_run = __import__("subprocess").run
            subprocess_run(["git", "init"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.email", "repo-graph-pack@example.com"], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "config", "user.name", "Repo Graph Pack"], cwd=str(root), check=True, capture_output=True, text=True)
            (root / "sample.py").write_text("print('ok')\n", encoding="utf-8")
            subprocess_run(["git", "add", "."], cwd=str(root), check=True, capture_output=True, text=True)
            subprocess_run(["git", "commit", "-m", "initial"], cwd=str(root), check=True, capture_output=True, text=True)
            key = python_env_cache_key(root, "/opt/homebrew/bin/python3.12")
            self.assertIn("python3.12", key)


if __name__ == "__main__":
    unittest.main()

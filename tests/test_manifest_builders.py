from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.benchmarks.manifests import (
    build_contextbench_slice,
    derive_test_commands_from_test_patch,
    derive_test_commands_from_record,
    load_records_from_file,
    looks_like_pytest_target,
    parse_node_id_list,
    write_contextbench_manifest,
    write_swebench_verified_manifest,
)
from repo_graph_pack.benchmarks.common import extract_test_commands
from repo_graph_pack.eval.task import TaskComplexity, TaskInstance


class ManifestBuilderTest(unittest.TestCase):
    def test_contextbench_manifest_normalizes_gold_files_and_complexity(self) -> None:
        records = [
            {
                "instance_id": "ctx-1",
                "repo": "org/repo",
                "repo_url": "https://github.com/org/repo.git",
                "base_commit": "abc123",
                "problem_statement": "Fix the bug.",
                "language": "python",
                "gold_context": [
                    {"file": "a.py", "start_line": 1, "end_line": 3, "content": "a"},
                    {"file": "b.py", "start_line": 4, "end_line": 6, "content": "b"},
                ],
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            output = Path(tmpdir) / "contextbench.jsonl"
            summary = write_contextbench_manifest(records, output)
            self.assertEqual(summary.record_count, 1)
            row = json.loads(output.read_text(encoding="utf-8").strip())
            self.assertEqual(row["gold_files"], ["a.py", "b.py"])
            self.assertEqual(row["complexity"], "medium")

    def test_contextbench_manifest_parses_string_encoded_gold_context(self) -> None:
        records = [
            {
                "instance_id": "ctx-2",
                "repo": "org/repo",
                "repo_url": "https://github.com/org/repo.git",
                "base_commit": "abc123",
                "problem_statement": "Fix the bug.",
                "language": "python",
                "gold_context": json.dumps(
                    [
                        {
                            "file": "only.py",
                            "start_line": 10,
                            "end_line": 12,
                            "content": "x = 1",
                        }
                    ]
                ),
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            output = Path(tmpdir) / "contextbench.jsonl"
            write_contextbench_manifest(records, output)
            row = json.loads(output.read_text(encoding="utf-8").strip())
            self.assertEqual(row["gold_files"], ["only.py"])
            self.assertEqual(row["complexity"], "simple")

    def test_swebench_manifest_extracts_changed_files_from_patch(self) -> None:
        records = [
            {
                "instance_id": "swe-1",
                "repo": "org/repo",
                "base_commit": "def456",
                "problem_statement": "Change two files.",
                "patch": "\n".join(
                    [
                        "diff --git a/a.py b/a.py",
                        "--- a/a.py",
                        "+++ b/a.py",
                        "@@ -1 +1 @@",
                        "-x",
                        "+y",
                        "diff --git a/b.py b/b.py",
                        "--- a/b.py",
                        "+++ b/b.py",
                        "@@ -1 +1 @@",
                        "-x",
                        "+y",
                    ]
                ),
            }
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            output = Path(tmpdir) / "swebench.jsonl"
            summary = write_swebench_verified_manifest(records, output)
            self.assertEqual(summary.record_count, 1)
            row = json.loads(output.read_text(encoding="utf-8").strip())
            self.assertEqual(row["gold_files"], ["a.py", "b.py"])
            self.assertEqual(row["complexity"], "medium")

    def test_jsonl_loader_round_trips_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "records.jsonl"
            path.write_text(
                json.dumps({"task_id": "1"}) + "\n" + json.dumps({"task_id": "2"}) + "\n",
                encoding="utf-8",
            )
            rows = load_records_from_file(path)
            self.assertEqual([row["task_id"] for row in rows], ["1", "2"])

    def test_contextbench_slice_prefers_diverse_repos_and_complexities(self) -> None:
        records = [
            {
                "instance_id": "s1",
                "repo": "org/repo-a",
                "repo_url": "https://github.com/org/repo-a.git",
                "base_commit": "a1",
                "problem_statement": "simple one",
                "language": "python",
                "gold_context": [{"file": "a.py", "start_line": 1, "end_line": 2, "content": ""}],
            },
            {
                "instance_id": "m1",
                "repo": "org/repo-b",
                "repo_url": "https://github.com/org/repo-b.git",
                "base_commit": "b1",
                "problem_statement": "medium one",
                "language": "python",
                "gold_context": [
                    {"file": "a.py", "start_line": 1, "end_line": 2, "content": ""},
                    {"file": "b.py", "start_line": 1, "end_line": 2, "content": ""},
                ],
            },
            {
                "instance_id": "c1",
                "repo": "org/repo-c",
                "repo_url": "https://github.com/org/repo-c.git",
                "base_commit": "c1",
                "problem_statement": "complex one",
                "language": "python",
                "gold_context": [
                    {"file": "a.py", "start_line": 1, "end_line": 2, "content": ""},
                    {"file": "b.py", "start_line": 1, "end_line": 2, "content": ""},
                    {"file": "c.py", "start_line": 1, "end_line": 2, "content": ""},
                    {"file": "d.py", "start_line": 1, "end_line": 2, "content": ""},
                    {"file": "e.py", "start_line": 1, "end_line": 2, "content": ""},
                ],
            },
            {
                "instance_id": "s2",
                "repo": "org/repo-a",
                "repo_url": "https://github.com/org/repo-a.git",
                "base_commit": "a2",
                "problem_statement": "simple two",
                "language": "python",
                "gold_context": [{"file": "x.py", "start_line": 1, "end_line": 2, "content": ""}],
            },
        ]
        selected = build_contextbench_slice(records, target_count=3)
        self.assertEqual(len(selected), 3)
        self.assertEqual({row["complexity"] for row in selected}, {"simple", "medium", "complex"})
        self.assertEqual(len({row["repo"] for row in selected}), 3)

    def test_parse_node_id_list_handles_json_string(self) -> None:
        value = '["tests/test_blueprints.py::test_empty_name_not_allowed"]'
        self.assertEqual(
            parse_node_id_list(value),
            ["tests/test_blueprints.py::test_empty_name_not_allowed"],
        )

    def test_derive_test_commands_from_contextbench_python_record(self) -> None:
        row = {
            "language": "python",
            "f2p": '["tests/test_blueprints.py::test_empty_name_not_allowed"]',
        }
        self.assertEqual(
            derive_test_commands_from_record(row),
            ["python3 -m pytest tests/test_blueprints.py::test_empty_name_not_allowed"],
        )

    def test_looks_like_pytest_target_rejects_human_label(self) -> None:
        self.assertFalse(looks_like_pytest_target("Named URLs should be reversible"))
        self.assertFalse(
            looks_like_pytest_target(
                "test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests)"
            )
        )

    def test_derive_test_commands_from_test_patch_prefers_python_test_files(self) -> None:
        patch = "\n".join(
            [
                "diff --git a/tests/test_blueprints.py b/tests/test_blueprints.py",
                "--- a/tests/test_blueprints.py",
                "+++ b/tests/test_blueprints.py",
                "@@ -1 +1 @@",
                "-x",
                "+y",
            ]
        )
        self.assertEqual(
            derive_test_commands_from_test_patch(patch),
            ["python3 -m pytest tests/test_blueprints.py"],
        )

    def test_derive_test_commands_from_test_patch_detects_nested_test_package(self) -> None:
        patch = "\n".join(
            [
                "diff --git a/sympy/utilities/tests/test_lambdify.py b/sympy/utilities/tests/test_lambdify.py",
                "--- a/sympy/utilities/tests/test_lambdify.py",
                "+++ b/sympy/utilities/tests/test_lambdify.py",
                "@@ -1192,6 +1192,8 @@ def test_issue_14941():",
                "-x",
                "+y",
            ]
        )
        self.assertEqual(
            derive_test_commands_from_test_patch(patch),
            ["python3 -m pytest sympy/utilities/tests/test_lambdify.py::test_issue_14941"],
        )

    def test_derive_test_commands_from_test_patch_falls_back_to_test_directory(self) -> None:
        patch = "\n".join(
            [
                "diff --git a/tests/validators/invalid_urls.txt b/tests/validators/invalid_urls.txt",
                "--- a/tests/validators/invalid_urls.txt",
                "+++ b/tests/validators/invalid_urls.txt",
                "@@ -1 +1 @@",
                "-x",
                "+y",
                "diff --git a/tests/validators/valid_urls.txt b/tests/validators/valid_urls.txt",
                "--- a/tests/validators/valid_urls.txt",
                "+++ b/tests/validators/valid_urls.txt",
                "@@ -1 +1 @@",
                "-x",
                "+y",
            ]
        )
        self.assertEqual(
            derive_test_commands_from_test_patch(patch),
            ["python3 -m pytest tests/validators/tests.py"],
        )

    def test_derive_test_commands_from_record_falls_back_when_f2p_is_not_pytest_shape(self) -> None:
        row = {
            "language": "python",
            "f2p": json.dumps(
                [
                    "test_ascii_validator (auth_tests.test_validators.UsernameValidatorsTests)",
                    "Named URLs should be reversible",
                ]
            ),
            "test_patch": "\n".join(
                [
                    "diff --git a/tests/validators/invalid_urls.txt b/tests/validators/invalid_urls.txt",
                    "--- a/tests/validators/invalid_urls.txt",
                    "+++ b/tests/validators/invalid_urls.txt",
                    "@@ -1 +1 @@",
                    "-x",
                    "+y",
                ]
            ),
        }
        self.assertEqual(
            derive_test_commands_from_record(row),
            ["python3 -m pytest tests/validators/tests.py"],
        )

    def test_extract_test_commands_derives_from_test_patch_when_manifest_commands_empty(self) -> None:
        task = TaskInstance(
            benchmark_name="swebench_verified",
            task_id="sympy-task",
            repo="sympy/sympy",
            base_commit="abc123",
            problem_statement="Fix nested test command derivation.",
            language="python",
            complexity=TaskComplexity.SIMPLE,
            metadata={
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
        )

        self.assertEqual(
            extract_test_commands(task),
            ["python3 -m pytest sympy/utilities/tests/test_lambdify.py"],
        )


if __name__ == "__main__":
    unittest.main()

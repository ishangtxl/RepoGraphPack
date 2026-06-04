from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest import mock
from pathlib import Path

from repo_graph_pack.execution import run_shell_commands_host, timeout_result
from repo_graph_pack.python_test_env import (
    DEFAULT_TEST_ENV_CONSTRAINTS,
    PythonTestEnvResult,
    choose_test_env_python,
    django_test_labels_from_pytest_args,
    normalize_python_test_command,
    python_test_env_install_commands,
    repo_specific_setup_env,
    repo_specific_dependency_specs,
    should_prepare_repair_env,
    write_repo_test_config_files,
)


class PythonTestEnvTest(unittest.TestCase):
    def test_should_prepare_repair_env_reads_truthy_env(self) -> None:
        old = os.environ.get("RGP_PREPARE_REPAIR_ENV")
        os.environ["RGP_PREPARE_REPAIR_ENV"] = "true"
        try:
            self.assertTrue(should_prepare_repair_env())
        finally:
            if old is None:
                os.environ.pop("RGP_PREPARE_REPAIR_ENV", None)
            else:
                os.environ["RGP_PREPARE_REPAIR_ENV"] = old

    def test_normalize_python_test_command_uses_env_python_and_pythonpath(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            command = normalize_python_test_command(
                "pytest tests/test_app.py::test_bug -x",
                env_python="/tmp/venv/bin/python",
                workspace=workspace,
            )

        self.assertIn("PYTHONPATH=", command)
        self.assertIn("PYTHONWARNINGS=ignore::DeprecationWarning", command)
        self.assertIn("/tmp/venv/bin/python -m pytest", command)
        self.assertIn("-W ignore::DeprecationWarning", command)
        self.assertIn("tests/test_app.py::test_bug", command)

    def test_matplotlib_pytest_command_ignores_user_warning_collection_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "lib" / "matplotlib").mkdir(parents=True)
            command = normalize_python_test_command(
                "pytest lib/matplotlib/tests/test_category.py::test_case",
                env_python="/tmp/venv/bin/python",
                workspace=workspace,
            )

        self.assertIn("-W ignore::UserWarning", command)

    def test_python_test_env_result_serializes_without_large_logs(self) -> None:
        result = PythonTestEnvResult(
            attempted=True,
            success=False,
            python_path="",
            message="failed",
            command_count=2,
            failed_command="python -m pip install -r requirements.txt",
            stdout_tail="x" * 1000,
            stderr_tail="y" * 1000,
        )
        data = result.to_dict()

        self.assertEqual(data["command_count"], 2)
        self.assertEqual(data["failed_command"], "python -m pip install -r requirements.txt")
        self.assertLessEqual(len(data["stdout_tail"]), 500)
        self.assertLessEqual(len(data["stderr_tail"]), 500)

    def test_install_commands_reinstall_setuptools_after_repo_requirements(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            commands = python_test_env_install_commands(
                workspace=workspace,
                python_path=Path("/tmp/venv/bin/python"),
                pip_path=Path("/tmp/venv/bin/pip"),
            )

        final_command = [str(part) for part in commands[-1]]
        self.assertIn("setuptools", final_command)
        self.assertIn("pytest>=8.3", final_command)

    def test_default_constraints_keep_pkg_resources_available(self) -> None:
        self.assertIn("setuptools<81", DEFAULT_TEST_ENV_CONSTRAINTS)

    def test_django_pytest_command_uses_runtests_with_labels(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "django").mkdir()
            (workspace / "tests").mkdir()
            (workspace / "tests" / "runtests.py").write_text("", encoding="utf-8")
            command = normalize_python_test_command(
                "python3 -m pytest tests/queries/test_bulk_update.py tests/template_tests/test_custom.py::Case",
                env_python="/tmp/venv/bin/python",
                workspace=workspace,
            )

        self.assertIn("/tmp/venv/bin/python tests/runtests.py", command)
        self.assertIn("--settings=test_sqlite", command)
        self.assertIn("queries.test_bulk_update", command)
        self.assertIn("template_tests.test_custom", command)
        self.assertIn("--parallel=1", command)
        self.assertNotIn("-m pytest", command)

    def test_django_test_labels_ignore_flags_and_method_suffixes(self) -> None:
        labels = django_test_labels_from_pytest_args([
            "-x",
            "tests/schema/tests.py::SchemaTests::test_rename",
            "tests/custom_lookups/tests.py",
        ])

        self.assertEqual(labels, ["schema.tests", "custom_lookups.tests"])

    def test_sphinx_repo_installs_docutils(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "sphinx").mkdir()
            (workspace / "tests").mkdir()
            (workspace / "tests" / "conftest.py").write_text("", encoding="utf-8")

            specs = repo_specific_dependency_specs(workspace)

        self.assertIn("docutils<0.22", specs)
        self.assertIn("Jinja2<3.1", specs)
        self.assertIn("requests", specs)
        self.assertIn("sphinxcontrib-serializinghtml", specs)

    def test_sympy_repo_installs_mpmath(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "sympy").mkdir()

            specs = repo_specific_dependency_specs(workspace)

        self.assertIn("mpmath", specs)

    def test_astropy_repo_installs_build_dependencies_and_builds_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "astropy").mkdir()
            (workspace / "astropy" / "logger.py").write_text("", encoding="utf-8")
            specs = repo_specific_dependency_specs(workspace)
            commands = python_test_env_install_commands(
                workspace=workspace,
                python_path=Path("/tmp/venv/bin/python"),
                pip_path=Path("/tmp/venv/bin/pip"),
            )

        rendered = [" ".join(str(part) for part in command) for command in commands]
        self.assertIn("extension-helpers", specs)
        self.assertIn("hypothesis", specs)
        self.assertFalse(any("pip install --force-reinstall setuptools<60" in command for command in rendered))
        self.assertTrue(any("pip install --force-reinstall setuptools>=64,<65" in command for command in rendered))
        self.assertTrue(any("setup.py build_ext --inplace" in command for command in rendered))

    def test_matplotlib_repo_installs_numpy(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "lib" / "matplotlib").mkdir(parents=True)

            specs = repo_specific_dependency_specs(workspace)
            commands = python_test_env_install_commands(
                workspace=workspace,
                python_path=Path("/tmp/venv/bin/python"),
                pip_path=Path("/tmp/venv/bin/pip"),
            )

        rendered = [" ".join(str(part) for part in command) for command in commands]
        self.assertIn("numpy<2", specs)
        self.assertTrue(any("setup.py build_ext --inplace" in command for command in rendered))

    def test_astropy_repo_writes_config_and_command_uses_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "astropy").mkdir()
            (workspace / "astropy" / "logger.py").write_text("", encoding="utf-8")

            write_repo_test_config_files(workspace)
            command = normalize_python_test_command(
                "pytest astropy/tests/test_example.py",
                env_python="/tmp/venv/bin/python",
                workspace=workspace,
            )

            config_path = workspace / ".repo_graph_pack_config" / "astropy" / "astropy.cfg"
            self.assertTrue(config_path.exists())
            self.assertIn("log_warnings = False", config_path.read_text(encoding="utf-8"))
            self.assertIn("XDG_CONFIG_HOME=", command)

    def test_sklearn_repo_builds_extensions_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "sklearn").mkdir()
            commands = python_test_env_install_commands(
                workspace=workspace,
                python_path=Path("/tmp/venv/bin/python"),
                pip_path=Path("/tmp/venv/bin/pip"),
            )

        rendered = [" ".join(str(part) for part in command) for command in commands]
        self.assertTrue(any("cython<3" in command for command in rendered))
        self.assertTrue(any("pip install --force-reinstall setuptools<60" in command for command in rendered))
        self.assertTrue(any("setup.py build_ext --inplace" in command for command in rendered))

    def test_sklearn_repo_uses_stdlib_distutils_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "sklearn").mkdir()

            env = repo_specific_setup_env(workspace)

        self.assertEqual(env, {"SETUPTOOLS_USE_DISTUTILS": "stdlib"})

    def test_astropy_repo_prefers_python_311_when_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "astropy").mkdir()
            (workspace / "astropy" / "logger.py").write_text("", encoding="utf-8")

            with mock.patch("repo_graph_pack.python_test_env.resolve_python_candidate") as resolve:
                resolve.side_effect = lambda candidate: f"/usr/bin/{candidate}" if candidate == "python3.11" else None
                with mock.patch("repo_graph_pack.python_test_env.python_interpreter_version", return_value="3.11.9"):
                    selected = choose_test_env_python(workspace)

        self.assertEqual(selected, "/usr/bin/python3.11")

    def test_astropy_repo_uses_stdlib_distutils_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "astropy").mkdir()
            (workspace / "astropy" / "logger.py").write_text("", encoding="utf-8")

            env = repo_specific_setup_env(workspace)

        self.assertEqual(env, {"SETUPTOOLS_USE_DISTUTILS": "stdlib"})

    def test_sklearn_repo_prefers_python_311_when_available(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            workspace = Path(tmpdir)
            (workspace / "sklearn").mkdir()

            with mock.patch("repo_graph_pack.python_test_env.resolve_python_candidate") as resolve:
                resolve.side_effect = lambda candidate: f"/usr/bin/{candidate}" if candidate == "python3.11" else None
                with mock.patch("repo_graph_pack.python_test_env.python_interpreter_version", return_value="3.11.9"):
                    selected = choose_test_env_python(workspace)

        self.assertEqual(selected, "/usr/bin/python3.11")

    def test_timeout_result_returns_failed_command_result(self) -> None:
        exc = subprocess.TimeoutExpired(
            cmd="pytest slow_test.py",
            timeout=3,
            output=b"partial stdout",
            stderr=b"partial stderr",
        )

        result = timeout_result("pytest slow_test.py", exc=exc, timeout_seconds=3)

        self.assertEqual(result.returncode, 124)
        self.assertEqual(result.stdout, "partial stdout")
        self.assertIn("partial stderr", result.stderr)
        self.assertIn("Timed out after 3 seconds", result.stderr)

    def test_run_shell_commands_host_records_timeout_instead_of_raising(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            results = run_shell_commands_host(
                ["sleep 2"],
                cwd=Path(tmpdir),
                timeout_seconds=1,
            )

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].returncode, 124)
        self.assertIn("Timed out after 1 seconds", results[0].stderr)


if __name__ == "__main__":
    unittest.main()

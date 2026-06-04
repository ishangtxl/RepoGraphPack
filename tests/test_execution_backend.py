from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from repo_graph_pack.execution import (
    DockerExecutionConfig,
    build_docker_command,
    detect_bootstrap_dependency_specs,
    detect_build_system_specs,
    detect_dependency_specs,
    detect_python_requires,
    detect_requirements_files,
    docker_image_matches_python_requires,
    docker_bootstrap_script,
    looks_like_legacy_setup_py_repo,
    looks_like_compiled_repo,
    select_docker_image,
    should_use_docker_tests,
)


class ExecutionBackendTest(unittest.TestCase):
    def test_detect_requirements_files_finds_test_and_dev_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            req_dir = root / "requirements"
            req_dir.mkdir()
            (req_dir / "tests.txt").write_text("pytest\n", encoding="utf-8")
            files = detect_requirements_files(root)
            self.assertIn("requirements/tests.txt", files)
            self.assertEqual(len(files), 1)

    def test_detect_requirements_files_prefers_tests_txt_over_min_floor_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            req_dir = root / "requirements"
            req_dir.mkdir()
            (req_dir / "tests.txt").write_text("pytest==7.2.2\n", encoding="utf-8")
            (req_dir / "tests-pallets-min.txt").write_text("click==8.0.0\n", encoding="utf-8")
            files = detect_requirements_files(root)
            self.assertEqual(files, ["requirements/tests.txt"])

    def test_detect_dependency_specs_reads_pyproject_and_test_optional_deps(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pyproject.toml").write_text(
                """
[project]
dependencies = ["Werkzeug>=2.2.2", "Jinja2>=3.0"]

[project.optional-dependencies]
test = ["pytest-asyncio>=0.24"]
""".strip()
                + "\n",
                encoding="utf-8",
            )
            specs = detect_dependency_specs(root)
            self.assertEqual(
                specs,
                ["Werkzeug>=2.2.2,<3", "Jinja2>=3.0,<4", "pytest-asyncio>=0.24"],
            )

    def test_detect_dependency_specs_does_not_cap_tooling_packages(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.cfg").write_text(
                """
[options]
install_requires =
    packaging>=19.0
    setuptools-scm>=6.2
""".strip()
                + "\n",
                encoding="utf-8",
            )
            specs = detect_dependency_specs(root)
            self.assertEqual(specs, ["packaging>=19.0", "setuptools-scm>=6.2"])

    def test_detect_dependency_specs_reads_setup_cfg_test_extras(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.cfg").write_text(
                """
[options]
install_requires =
    numpy>=1.22
tests_require =
    pytest-astropy

[options.extras_require]
test =
    pytest-xdist
test_all =
    hypothesis>=6
""".strip()
                + "\n",
                encoding="utf-8",
            )
            specs = detect_dependency_specs(root)
            self.assertEqual(
                specs,
                [
                    "numpy>=1.22,<2",
                    "pytest-astropy",
                    "pytest-xdist",
                    "hypothesis>=6,<7",
                ],
            )

    def test_detect_dependency_specs_skips_packages_already_pinned_in_selected_requirements(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            req_dir = root / "requirements"
            req_dir.mkdir()
            (req_dir / "tests-pallets-min.txt").write_text(
                "Werkzeug==2.0.0\nJinja2==3.0.0\n",
                encoding="utf-8",
            )
            (root / "pyproject.toml").write_text(
                """
[project]
dependencies = ["Werkzeug>=2.2.2", "Jinja2>=3.0", "itsdangerous>=2.0"]
""".strip()
                + "\n",
                encoding="utf-8",
            )
            specs = detect_dependency_specs(
                root,
                selected_requirement_files=["requirements/tests-pallets-min.txt"],
            )
            self.assertEqual(specs, ["itsdangerous>=2.0,<3"])

    def test_detect_python_requires_reads_pyproject(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pyproject.toml").write_text(
                "[project]\nrequires-python = \">=3.12\"\n",
                encoding="utf-8",
            )
            self.assertEqual(detect_python_requires(root), ">=3.12")

    def test_select_docker_image_prefers_compatible_python_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.cfg").write_text(
                "[options]\npython_requires = >=3.12\n",
                encoding="utf-8",
            )
            config = DockerExecutionConfig(
                image="python:3.11-slim",
                image_candidates=("python:3.11-slim", "python:3.12-slim", "python:3.10-slim"),
            )
            self.assertEqual(select_docker_image(root, config), "python:3.12-slim")

    def test_docker_image_matches_python_requires(self) -> None:
        self.assertTrue(docker_image_matches_python_requires("python:3.11-slim", ">=3.8"))
        self.assertFalse(docker_image_matches_python_requires("python:3.10-slim", ">=3.11"))

    def test_detect_build_system_specs_reads_pyproject_requires(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pyproject.toml").write_text(
                """
[build-system]
requires = ["setuptools", "cython==0.29.22", "extension-helpers"]
build-backend = "setuptools.build_meta"
""".strip()
                + "\n",
                encoding="utf-8",
            )
            self.assertEqual(
                detect_build_system_specs(root),
                ["setuptools", "cython==0.29.22", "extension-helpers"],
            )

    def test_detect_bootstrap_dependency_specs_adds_numpy_for_legacy_setup_py_extension_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.py").write_text(
                "import setupext\nx = setupext.Numpy()\n",
                encoding="utf-8",
            )
            specs = detect_bootstrap_dependency_specs(
                root,
                compiled_repo=True,
                build_system_specs=[],
            )
            self.assertEqual(specs, ["numpy"])

    def test_looks_like_compiled_repo_when_build_markers_present(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pyproject.toml").write_text(
                """
[build-system]
requires = ["setuptools", "cython==0.29.22"]
""".strip()
                + "\n",
                encoding="utf-8",
            )
            self.assertTrue(looks_like_compiled_repo(root))

    def test_looks_like_compiled_repo_when_cextern_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "cextern").mkdir()
            self.assertTrue(looks_like_compiled_repo(root))

    def test_looks_like_compiled_repo_when_setup_py_mentions_extensions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.py").write_text(
                "from setuptools import setup, Extension\nsetup(ext_modules=[Extension('x', [])])\n",
                encoding="utf-8",
            )
            self.assertTrue(looks_like_compiled_repo(root))

    def test_looks_like_legacy_setup_py_repo_for_pure_python_setup(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.py").write_text("from setuptools import setup\nsetup()\n", encoding="utf-8")
            self.assertTrue(looks_like_legacy_setup_py_repo(root, compiled_repo=False))

    def test_docker_bootstrap_mentions_pytest_and_pythonpath_for_pure_python_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
            (root / "src").mkdir()
            script = docker_bootstrap_script(root)
            self.assertIn("pytest>=8.3", script)
            self.assertIn("export PYTHONPATH", script)
            self.assertIn("/workspace/src", script)
            self.assertNotIn("apt-get install", script)
            self.assertNotIn("--no-build-isolation .", script)

    def test_docker_bootstrap_adds_build_tools_and_project_install_for_compiled_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "src").mkdir()
            (root / "cextern").mkdir()
            (root / "pyproject.toml").write_text(
                """
[build-system]
requires = ["setuptools", "cython==0.29.22", "extension-helpers"]
build-backend = "setuptools.build_meta"
""".strip()
                + "\n",
                encoding="utf-8",
            )
            script = docker_bootstrap_script(root)
            self.assertIn("apt-get install -y -qq build-essential git", script)
            self.assertIn("cython==0.29.22", script)
            self.assertIn("extension-helpers", script)
            self.assertIn("python -m pip install --quiet --no-deps --no-build-isolation .", script)

    def test_docker_bootstrap_installs_legacy_setup_py_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            (root / "setup.py").write_text("from setuptools import setup\nsetup(name='demo')\n", encoding="utf-8")
            script = docker_bootstrap_script(root)
            self.assertIn("python -m pip install --quiet .", script)

    def test_build_docker_command_contains_workspace_mount_and_limits(self) -> None:
        config = DockerExecutionConfig(
            image="python:3.12-slim",
            cpus="2",
            memory="6g",
            pids_limit="256",
            pip_cache_dir=Path("/tmp/pip-cache"),
        )
        cmd = build_docker_command(
            workspace=Path("/tmp/workspace"),
            shell_body="echo hello",
            config=config,
        )
        rendered = " ".join(cmd)
        self.assertIn("docker run", rendered)
        self.assertIn("--memory 6g", rendered)
        self.assertIn("/tmp/workspace:/workspace", rendered)
        self.assertIn("/tmp/pip-cache:/root/.cache/pip", rendered)

    def test_build_docker_command_includes_platform_when_configured(self) -> None:
        config = DockerExecutionConfig(
            image="python:3.11-slim",
            platform="linux/amd64",
        )
        cmd = build_docker_command(
            workspace=Path("/tmp/workspace"),
            shell_body="echo hello",
            config=config,
        )
        rendered = " ".join(cmd)
        self.assertIn("--platform linux/amd64", rendered)

    def test_should_use_docker_tests_reads_env_flag(self) -> None:
        previous = os.environ.get("RGP_USE_DOCKER_TESTS")
        os.environ["RGP_USE_DOCKER_TESTS"] = "1"
        try:
            self.assertTrue(should_use_docker_tests())
        finally:
            if previous is None:
                os.environ.pop("RGP_USE_DOCKER_TESTS", None)
            else:
                os.environ["RGP_USE_DOCKER_TESTS"] = previous


if __name__ == "__main__":
    unittest.main()

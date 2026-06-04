from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path

from repo_graph_pack.execution import (
    build_workspace_pythonpath,
    detect_dependency_specs,
    detect_requirements_files,
    requirement_name_for_spec,
)


DEFAULT_TEST_ENV_LAYOUT_VERSION = "v10"
DEFAULT_TEST_ENV_TIMEOUT_SECONDS = 1200
DEFAULT_TEST_ENV_CONSTRAINTS = ("numpy<2", "setuptools<81")


@dataclass(slots=True)
class PythonTestEnvResult:
    attempted: bool
    success: bool
    python_path: str
    message: str
    command_count: int = 0
    failed_command: str = ""
    stdout_tail: str = ""
    stderr_tail: str = ""

    def to_dict(self) -> dict[str, object]:
        return {
            "attempted": self.attempted,
            "success": self.success,
            "python_path": self.python_path,
            "message": self.message,
            "command_count": self.command_count,
            "failed_command": self.failed_command,
            "stdout_tail": tail_text(self.stdout_tail),
            "stderr_tail": tail_text(self.stderr_tail),
        }


def should_prepare_repair_env() -> bool:
    return os.environ.get("RGP_PREPARE_REPAIR_ENV", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def prepare_python_test_env(workspace: Path) -> PythonTestEnvResult:
    workspace = workspace.resolve()
    write_repo_test_config_files(workspace)
    cache_root = python_test_env_cache_root()
    bootstrap_python = choose_test_env_python(workspace)
    env_dir = cache_root / python_env_cache_key(workspace, bootstrap_python)
    python_path = env_dir / "bin" / "python"
    ready_marker = env_dir / ".repo_graph_pack_ready"
    if python_path.exists() and ready_marker.exists():
        return PythonTestEnvResult(
            attempted=True,
            success=True,
            python_path=str(python_path),
            message="Reused cached Python test environment.",
        )

    timeout = test_env_timeout_seconds()
    try:
        env_dir.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [bootstrap_python, "-m", "venv", str(env_dir)],
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
        return failed_env_result(command=f"{bootstrap_python} -m venv {env_dir}", exc=exc)

    pip_path = env_dir / "bin" / "pip"
    constraints_path = write_constraints_file(env_dir)
    install_commands = python_test_env_install_commands(
        workspace=workspace,
        python_path=python_path,
        pip_path=pip_path,
    )
    env = os.environ.copy()
    env["PIP_CONSTRAINT"] = str(constraints_path)
    env.setdefault("PIP_DISABLE_PIP_VERSION_CHECK", "1")
    env.update(repo_specific_setup_env(workspace))

    for index, command in enumerate(install_commands, start=1):
        try:
            subprocess.run(
                [str(part) for part in command],
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
                cwd=str(workspace),
            )
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as exc:
            return failed_env_result(
                command=" ".join(shlex.quote(str(part)) for part in command),
                exc=exc,
                command_count=index,
            )

    ready_marker.write_text("ready\n", encoding="utf-8")
    return PythonTestEnvResult(
        attempted=True,
        success=True,
        python_path=str(python_path),
        message="Prepared Python test environment.",
        command_count=len(install_commands),
    )


def python_test_env_install_commands(
    workspace: Path,
    python_path: Path,
    pip_path: Path,
) -> list[list[str | Path]]:
    commands: list[list[str | Path]] = [
        [python_path, "-m", "pip", "install", "--upgrade", "pip", "setuptools", "wheel"],
        [pip_path, "install", "pytest>=8.3"],
    ]
    selected_requirements = detect_requirements_files(workspace)
    for relative_req in selected_requirements:
        commands.append([pip_path, "install", "-r", workspace / relative_req])

    dependency_specs = detect_dependency_specs(
        workspace,
        selected_requirement_files=selected_requirements,
    )
    dependency_specs = ensure_base_dependency_specs(dependency_specs)
    dependency_specs = ensure_repo_specific_dependency_specs(workspace, dependency_specs)
    if dependency_specs:
        commands.append([pip_path, "install", *dependency_specs])

    commands.append([pip_path, "install", "--upgrade", "setuptools", "pytest>=8.3"])
    commands.extend(repo_specific_build_commands(workspace, python_path))
    return commands


def ensure_base_dependency_specs(specs: list[str]) -> list[str]:
    names = {requirement_name_for_spec(spec) for spec in specs}
    result = list(specs)
    if "setuptools" not in names:
        result.append("setuptools")
    if "numpy" not in names:
        result.append("numpy<2")
    return result


def ensure_repo_specific_dependency_specs(workspace: Path, specs: list[str]) -> list[str]:
    result = list(specs)
    names = {requirement_name_for_spec(spec) for spec in result}
    for spec in repo_specific_dependency_specs(workspace):
        name = requirement_name_for_spec(spec)
        if name and name in names:
            continue
        result.append(spec)
        if name:
            names.add(name)
    return result


def repo_specific_dependency_specs(workspace: Path) -> list[str]:
    specs: list[str] = []
    if is_sphinx_repo(workspace):
        specs.extend([
            "docutils<0.22",
            "Jinja2<3.1",
            "Pygments<3",
            "snowballstemmer",
            "babel",
            "alabaster",
            "imagesize",
            "requests",
            "sphinxcontrib-applehelp",
            "sphinxcontrib-devhelp",
            "sphinxcontrib-htmlhelp",
            "sphinxcontrib-jsmath",
            "sphinxcontrib-qthelp",
            "sphinxcontrib-serializinghtml",
        ])
    if is_sympy_repo(workspace):
        specs.append("mpmath")
    if is_django_repo(workspace):
        specs.extend(["asgiref", "sqlparse", "pytz"])
    if is_astropy_repo(workspace):
        specs.extend([
            "numpy<2",
            "cython<3",
            "extension-helpers",
            "setuptools_scm",
            "packaging",
            "PyYAML",
            "hypothesis",
        ])
    if is_matplotlib_repo(workspace):
        specs.extend([
            "numpy<2",
            "pyparsing<4",
            "cycler",
            "kiwisolver",
            "python-dateutil",
            "pillow",
            "setuptools_scm",
        ])
    if is_sklearn_repo(workspace):
        specs.extend([
            "numpy<2",
            "scipy<2",
            "joblib",
            "threadpoolctl",
            "cython<3",
        ])
    return specs


def repo_specific_setup_env(workspace: Path) -> dict[str, str]:
    if is_astropy_repo(workspace) or is_sklearn_repo(workspace):
        return {"SETUPTOOLS_USE_DISTUTILS": "stdlib"}
    return {}


def repo_specific_build_commands(workspace: Path, python_path: Path) -> list[list[str | Path]]:
    if is_astropy_repo(workspace):
        return [
            [python_path, "-m", "pip", "install", "--force-reinstall", "setuptools>=64,<65"],
            [python_path, "setup.py", "build_ext", "--inplace"],
        ]
    if is_matplotlib_repo(workspace):
        return [[python_path, "setup.py", "build_ext", "--inplace"]]
    if is_sklearn_repo(workspace):
        return [[python_path, "-m", "pip", "install", "--force-reinstall", "setuptools<60"], [python_path, "setup.py", "build_ext", "--inplace"]]
    return []


def normalize_python_test_command(
    command: str,
    env_python: str | None,
    workspace: Path,
    docker_mode: bool = False,
) -> str:
    normalized = command.strip()
    if needs_pytest_env(command) and env_python:
        try:
            tokens = shlex.split(normalized)
        except ValueError:
            tokens = normalized.split()
        env_tokens: list[str] = []
        while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", tokens[0]):
            env_tokens.append(tokens.pop(0))
        if len(tokens) >= 3 and tokens[0] in {"python3", "python"} and tokens[1] == "-m" and tokens[2] == "pytest":
            args = tokens[3:]
        elif tokens and tokens[0] == "pytest":
            args = tokens[1:]
        else:
            args = tokens
        env_tokens.extend(repo_specific_command_env_tokens(workspace))
        warning_args = repo_specific_pytest_warning_args(workspace)
        if is_django_repo(workspace):
            labels = django_test_labels_from_pytest_args(args)
            normalized = " ".join(
                shlex.quote(token)
                for token in [
                    *env_tokens,
                    "PYTHONWARNINGS=ignore::DeprecationWarning",
                    env_python,
                    "tests/runtests.py",
                    "--settings=test_sqlite",
                    "--verbosity=1",
                    "--parallel=1",
                    *labels,
                ]
            )
            prefix = build_workspace_pythonpath(workspace, docker_mode=docker_mode)
            return f"PYTHONPATH={shlex.quote(prefix)} {normalized}"
        normalized = " ".join(
            shlex.quote(token)
            for token in [
                *env_tokens,
                "PYTHONWARNINGS=ignore::DeprecationWarning",
                env_python,
                "-m",
                "pytest",
                "-W",
                "ignore::DeprecationWarning",
                *warning_args,
                *args,
            ]
        )
    prefix = build_workspace_pythonpath(workspace, docker_mode=docker_mode)
    return f"PYTHONPATH={shlex.quote(prefix)} {normalized}"


def needs_pytest_env(command: str) -> bool:
    lowered = command.strip().lower()
    return (
        lowered.startswith("python3 -m pytest")
        or lowered.startswith("python -m pytest")
        or lowered.startswith("pytest ")
    )


def repo_specific_command_env_tokens(workspace: Path) -> list[str]:
    if is_astropy_repo(workspace):
        return [f"XDG_CONFIG_HOME={workspace / '.repo_graph_pack_config'}"]
    return []


def repo_specific_pytest_warning_args(workspace: Path) -> list[str]:
    if is_matplotlib_repo(workspace):
        return ["-W", "ignore::UserWarning"]
    return []


def django_test_labels_from_pytest_args(args: list[str]) -> list[str]:
    labels: list[str] = []
    for arg in args:
        if not arg or arg.startswith("-"):
            continue
        target = arg.split("::", 1)[0]
        if not target.endswith(".py"):
            continue
        if target.startswith("./"):
            target = target[2:]
        if target.startswith("tests/"):
            target = target.removeprefix("tests/")
        if target.startswith("test/"):
            target = target.removeprefix("test/")
        label = target.removesuffix(".py").replace("/", ".")
        if label and label not in labels:
            labels.append(label)
    return labels


def write_repo_test_config_files(workspace: Path) -> None:
    if is_astropy_repo(workspace):
        config_dir = workspace / ".repo_graph_pack_config" / "astropy"
        config_dir.mkdir(parents=True, exist_ok=True)
        config_path = config_dir / "astropy.cfg"
        if not config_path.exists():
            config_path.write_text(
                "[logger]\n"
                "log_warnings = False\n"
                "log_exceptions = False\n"
                "log_to_file = False\n",
                encoding="utf-8",
            )


def is_django_repo(workspace: Path) -> bool:
    return (workspace / "django").is_dir() and (workspace / "tests" / "runtests.py").exists()


def is_astropy_repo(workspace: Path) -> bool:
    return (workspace / "astropy").is_dir() and (workspace / "astropy" / "logger.py").exists()


def is_sphinx_repo(workspace: Path) -> bool:
    return (workspace / "sphinx").is_dir() and (workspace / "tests" / "conftest.py").exists()


def is_sympy_repo(workspace: Path) -> bool:
    return (workspace / "sympy").is_dir()


def is_matplotlib_repo(workspace: Path) -> bool:
    return (workspace / "lib" / "matplotlib").is_dir() or (workspace / "matplotlib").is_dir()


def is_sklearn_repo(workspace: Path) -> bool:
    return (workspace / "sklearn").is_dir()


def python_test_env_cache_root() -> Path:
    configured = os.environ.get("RGP_TEST_ENV_CACHE_DIR")
    root = Path(configured).expanduser().resolve() if configured else Path.home() / ".cache" / "repo_graph_pack" / "python_test_envs"
    root.mkdir(parents=True, exist_ok=True)
    return root


def python_env_cache_key(workspace: Path, bootstrap_python: str) -> str:
    repo_name = workspace.name
    head = current_workspace_head(workspace)
    digest = sha1(str(workspace.resolve()).encode("utf-8")).hexdigest()[:8]
    version = python_interpreter_version(bootstrap_python).replace(".", "")
    py_name = Path(bootstrap_python).name
    return f"{repo_name}-{head[:12]}-{py_name}{version}-{digest}-{DEFAULT_TEST_ENV_LAYOUT_VERSION}"


def current_workspace_head(workspace: Path) -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode == 0:
        return result.stdout.strip()
    return "nohead"


def choose_test_env_python(workspace: Path | None = None) -> str:
    override = os.environ.get("RGP_TEST_ENV_PYTHON")
    candidates: list[str] = []
    if override:
        candidates.append(override)
    if workspace is not None and (is_astropy_repo(workspace) or is_sklearn_repo(workspace)):
        candidates.extend(["python3.11", "python3.10", "python3.12", sys.executable])
    else:
        candidates.extend(["python3.12", "python3.11", "python3.10", sys.executable])

    for candidate in candidates:
        resolved = resolve_python_candidate(candidate)
        if resolved is None:
            continue
        version = python_interpreter_version(resolved)
        if version.startswith(("3.12", "3.11", "3.10")):
            return resolved

    resolved_self = resolve_python_candidate(sys.executable)
    if resolved_self is None:
        raise RuntimeError("Could not resolve a Python interpreter for test environments.")
    return resolved_self


def resolve_python_candidate(candidate: str) -> str | None:
    if os.path.isabs(candidate) and Path(candidate).exists():
        return candidate
    return shutil.which(candidate)


def python_interpreter_version(python_exec: str) -> str:
    try:
        result = subprocess.run(
            [
                python_exec,
                "-c",
                "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "unknown"
    if result.returncode == 0:
        return result.stdout.strip()
    return "unknown"


def test_env_timeout_seconds() -> int:
    raw = os.environ.get("RGP_TEST_ENV_SETUP_TIMEOUT_SECONDS", str(DEFAULT_TEST_ENV_TIMEOUT_SECONDS))
    try:
        return max(30, int(raw))
    except ValueError:
        return DEFAULT_TEST_ENV_TIMEOUT_SECONDS


def write_constraints_file(env_dir: Path) -> Path:
    constraints = env_dir / "constraints.txt"
    values = list(DEFAULT_TEST_ENV_CONSTRAINTS)
    extra = os.environ.get("RGP_TEST_ENV_CONSTRAINTS", "").strip()
    if extra:
        values.extend(item.strip() for item in extra.split(",") if item.strip())
    constraints.write_text("\n".join(dict.fromkeys(values)) + "\n", encoding="utf-8")
    return constraints


def failed_env_result(
    command: str,
    exc: subprocess.CalledProcessError | subprocess.TimeoutExpired | OSError,
    command_count: int = 0,
) -> PythonTestEnvResult:
    stdout = getattr(exc, "stdout", "") or ""
    stderr = getattr(exc, "stderr", "") or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    if isinstance(exc, subprocess.TimeoutExpired):
        message = f"Timed out after {exc.timeout} seconds."
    else:
        message = str(exc)
    return PythonTestEnvResult(
        attempted=True,
        success=False,
        python_path="",
        message=message,
        command_count=command_count,
        failed_command=command,
        stdout_tail=str(stdout),
        stderr_tail=str(stderr),
    )


def tail_text(value: str, limit: int = 500) -> str:
    return value[-limit:] if len(value) > limit else value

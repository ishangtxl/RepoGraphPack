from __future__ import annotations

import configparser
import os
import re
import shlex
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
import tomllib


DEFAULT_DOCKER_IMAGE = "python:3.11-slim"
DEFAULT_DOCKER_IMAGE_CANDIDATES = (
    "python:3.11-slim",
    "python:3.12-slim",
    "python:3.10-slim",
)
DEFAULT_DOCKER_CPUS = "2"
DEFAULT_DOCKER_MEMORY = "6g"
DEFAULT_DOCKER_PIDS_LIMIT = "256"
DEFAULT_DOCKER_TIMEOUT_SECONDS = 1_800
DEFAULT_DOCKER_SYSTEM_PACKAGES = ("build-essential", "git")
NO_MAJOR_CAP_DEPENDENCIES = {
    "packaging",
    "pip",
    "setuptools",
    "setuptools-scm",
    "wheel",
    "extension-helpers",
    "oldest-supported-numpy",
}


@dataclass(slots=True)
class ShellCommandResult:
    command: str
    returncode: int
    stdout: str
    stderr: str


@dataclass(slots=True)
class DockerExecutionConfig:
    image: str = DEFAULT_DOCKER_IMAGE
    image_candidates: tuple[str, ...] = DEFAULT_DOCKER_IMAGE_CANDIDATES
    platform: str | None = None
    cpus: str = DEFAULT_DOCKER_CPUS
    memory: str = DEFAULT_DOCKER_MEMORY
    pids_limit: str = DEFAULT_DOCKER_PIDS_LIMIT
    pip_cache_dir: Path | None = None

    @classmethod
    def from_env(cls) -> "DockerExecutionConfig":
        cache_dir_env = os.environ.get("RGP_DOCKER_PIP_CACHE_DIR")
        cache_dir = Path(cache_dir_env).expanduser().resolve() if cache_dir_env else None
        if cache_dir is not None:
            cache_dir.mkdir(parents=True, exist_ok=True)
        image = os.environ.get("RGP_DOCKER_IMAGE", DEFAULT_DOCKER_IMAGE)
        candidates_env = os.environ.get("RGP_DOCKER_IMAGE_CANDIDATES", "")
        if candidates_env.strip():
            image_candidates = tuple(
                candidate.strip()
                for candidate in candidates_env.split(",")
                if candidate.strip()
            )
        else:
            ordered = [image, *DEFAULT_DOCKER_IMAGE_CANDIDATES]
            image_candidates = tuple(dict.fromkeys(ordered))
        platform = os.environ.get("RGP_DOCKER_PLATFORM", "").strip() or None
        return cls(
            image=image,
            image_candidates=image_candidates,
            platform=platform,
            cpus=os.environ.get("RGP_DOCKER_CPUS", DEFAULT_DOCKER_CPUS),
            memory=os.environ.get("RGP_DOCKER_MEMORY", DEFAULT_DOCKER_MEMORY),
            pids_limit=os.environ.get("RGP_DOCKER_PIDS_LIMIT", DEFAULT_DOCKER_PIDS_LIMIT),
            pip_cache_dir=cache_dir,
        )


def should_use_docker_tests() -> bool:
    return os.environ.get("RGP_USE_DOCKER_TESTS", "").strip().lower() in {"1", "true", "yes", "on"}


def run_shell_commands_host(
    commands: list[str],
    cwd: Path,
    timeout_seconds: int,
) -> list[ShellCommandResult]:
    results: list[ShellCommandResult] = []
    for command in commands:
        try:
            proc = subprocess.run(
                ["/bin/sh", "-lc", command],
                cwd=str(cwd),
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
            )
            results.append(
                ShellCommandResult(
                    command=command,
                    returncode=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )
            )
        except subprocess.TimeoutExpired as exc:
            results.append(timeout_result(command=command, exc=exc, timeout_seconds=timeout_seconds))
    return results


def run_shell_commands_docker(
    commands: list[str],
    cwd: Path,
    timeout_seconds: int = DEFAULT_DOCKER_TIMEOUT_SECONDS,
    config: DockerExecutionConfig | None = None,
) -> list[ShellCommandResult]:
    cfg = config or DockerExecutionConfig.from_env()
    selected_image = select_docker_image(workspace=cwd, config=cfg)
    cfg = replace(cfg, image=selected_image, image_candidates=(selected_image,))
    bootstrap = docker_bootstrap_script(cwd)
    results: list[ShellCommandResult] = []
    for command in commands:
        shell_body = bootstrap + "\n" + command
        docker_cmd = build_docker_command(
            workspace=cwd,
            shell_body=shell_body,
            config=cfg,
        )
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout_seconds,
            )
            results.append(
                ShellCommandResult(
                    command=command,
                    returncode=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )
            )
        except subprocess.TimeoutExpired as exc:
            results.append(timeout_result(command=command, exc=exc, timeout_seconds=timeout_seconds))
    return results


def timeout_result(
    command: str,
    exc: subprocess.TimeoutExpired,
    timeout_seconds: int,
) -> ShellCommandResult:
    stdout = exc.stdout or ""
    stderr = exc.stderr or ""
    if isinstance(stdout, bytes):
        stdout = stdout.decode("utf-8", errors="replace")
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", errors="replace")
    message = f"Timed out after {timeout_seconds} seconds."
    stderr = f"{stderr}\n{message}" if stderr else message
    return ShellCommandResult(
        command=command,
        returncode=124,
        stdout=stdout,
        stderr=stderr,
    )


def build_docker_command(
    workspace: Path,
    shell_body: str,
    config: DockerExecutionConfig,
) -> list[str]:
    workspace = workspace.resolve()
    command = [
        "docker",
        "run",
        "--rm",
        "--init",
        "--network",
        "bridge",
    ]
    if config.platform:
        command.extend(["--platform", config.platform])
    command.extend([
        "--cpus",
        config.cpus,
        "--memory",
        config.memory,
        "--pids-limit",
        config.pids_limit,
        "-v",
        f"{workspace}:/workspace",
        "-w",
        "/workspace",
    ])
    if config.pip_cache_dir is not None:
        command.extend(["-v", f"{config.pip_cache_dir}:/root/.cache/pip"])
    command.extend([config.image, "/bin/sh", "-lc", shell_body])
    return command


def docker_bootstrap_script(workspace: Path) -> str:
    workspace_pythonpath = build_workspace_pythonpath(workspace, docker_mode=True)
    selected_requirements = detect_requirements_files(workspace)
    build_system_specs = detect_build_system_specs(workspace)
    compiled_repo = looks_like_compiled_repo(workspace, build_system_specs=build_system_specs)
    legacy_setup_py_repo = looks_like_legacy_setup_py_repo(workspace, compiled_repo=compiled_repo)
    bootstrap_dependency_specs = detect_bootstrap_dependency_specs(
        workspace,
        compiled_repo=compiled_repo,
        build_system_specs=build_system_specs,
    )
    lines = [
        f"export PYTHONPATH={shlex.quote(workspace_pythonpath)}",
        "export DEBIAN_FRONTEND=noninteractive",
    ]
    if compiled_repo:
        rendered_packages = " ".join(DEFAULT_DOCKER_SYSTEM_PACKAGES)
        lines.extend(
            [
                "apt-get update -qq",
                f"apt-get install -y -qq {rendered_packages}",
            ]
        )
    lines.extend([
        "python -m pip install --quiet --upgrade pip",
        "python -m pip install --quiet 'pytest>=8.3'",
    ])
    if bootstrap_dependency_specs:
        rendered_bootstrap_specs = " ".join(shlex.quote(spec) for spec in bootstrap_dependency_specs)
        lines.append(f"python -m pip install --quiet {rendered_bootstrap_specs}")
    if build_system_specs:
        rendered_build_specs = " ".join(shlex.quote(spec) for spec in build_system_specs)
        lines.append(f"python -m pip install --quiet {rendered_build_specs}")
    for candidate in selected_requirements:
        lines.append(f"python -m pip install --quiet -r {shlex.quote(candidate)}")
    dependency_specs = detect_dependency_specs(
        workspace,
        selected_requirement_files=selected_requirements,
    )
    if dependency_specs:
        rendered_specs = " ".join(shlex.quote(spec) for spec in dependency_specs)
        lines.append(f"python -m pip install --quiet {rendered_specs}")
    if compiled_repo:
        lines.append("python -m pip install --quiet --no-deps --no-build-isolation .")
    elif legacy_setup_py_repo:
        lines.append("python -m pip install --quiet .")
    lines.append("python -m pip install --quiet --upgrade 'pytest>=8.3'")
    return "\n".join(lines)


def detect_requirements_files(workspace: Path) -> list[str]:
    preferred_groups = [
        [
            workspace / "requirements" / "tests.txt",
            workspace / "requirements" / "test.txt",
            workspace / "requirements" / "tests-pallets-min.txt",
        ],
        [
            workspace / "requirements.txt",
        ],
    ]
    selected: list[str] = []
    for group in preferred_groups:
        for candidate in group:
            if candidate.exists():
                selected.append(str(candidate.relative_to(workspace)))
                return selected
    return selected


def detect_dependency_specs(
    workspace: Path,
    selected_requirement_files: list[str] | None = None,
) -> list[str]:
    specs: list[str] = []
    pyproject_path = workspace / "pyproject.toml"
    if pyproject_path.exists():
        specs.extend(_dependency_specs_from_pyproject(pyproject_path))

    setup_cfg_path = workspace / "setup.cfg"
    if setup_cfg_path.exists():
        specs.extend(_dependency_specs_from_setup_cfg(setup_cfg_path))

    pinned_names = requirement_names_from_files(
        workspace,
        selected_requirement_files or [],
    )
    deduped: list[str] = []
    seen: set[str] = set()
    for spec in specs:
        normalized = normalize_dependency_spec(spec)
        if not normalized or normalized in seen:
            continue
        if requirement_name_for_spec(normalized) in pinned_names:
            continue
        seen.add(normalized)
        deduped.append(normalized)
    return deduped


def detect_build_system_specs(workspace: Path) -> list[str]:
    pyproject_path = workspace / "pyproject.toml"
    if not pyproject_path.exists():
        return []

    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    build_system = data.get("build-system")
    if not isinstance(build_system, dict):
        return []

    requires = build_system.get("requires")
    if not isinstance(requires, list):
        return []

    seen: set[str] = set()
    specs: list[str] = []
    for item in requires:
        spec = str(item).strip()
        if not spec or spec in seen:
            continue
        seen.add(spec)
        specs.append(spec)
    return specs


def detect_bootstrap_dependency_specs(
    workspace: Path,
    *,
    compiled_repo: bool,
    build_system_specs: list[str] | None = None,
) -> list[str]:
    if not compiled_repo:
        return []
    if build_system_specs:
        return []

    setup_py = workspace / "setup.py"
    if not setup_py.exists():
        return []

    text = setup_py.read_text(encoding="utf-8", errors="replace")
    if "Numpy().add_flags" in text or "setupext.Numpy()" in text or "import numpy" in text:
        return ["numpy"]
    return []


def _dependency_specs_from_pyproject(pyproject_path: Path) -> list[str]:
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    project = data.get("project")
    if not isinstance(project, dict):
        return []

    specs: list[str] = []
    dependencies = project.get("dependencies")
    if isinstance(dependencies, list):
        specs.extend(str(item).strip() for item in dependencies if str(item).strip())

    optional = project.get("optional-dependencies")
    if isinstance(optional, dict):
        for key in ("test", "tests", "test_all"):
            values = optional.get(key)
            if isinstance(values, list):
                specs.extend(str(item).strip() for item in values if str(item).strip())
    return specs


def _dependency_specs_from_setup_cfg(setup_cfg_path: Path) -> list[str]:
    parser = configparser.ConfigParser()
    parser.read(setup_cfg_path, encoding="utf-8")

    specs: list[str] = []
    if parser.has_option("options", "install_requires"):
        specs.extend(_split_requirement_lines(parser.get("options", "install_requires")))
    if parser.has_option("options", "tests_require"):
        specs.extend(_split_requirement_lines(parser.get("options", "tests_require")))

    extras_section = "options.extras_require"
    if parser.has_section(extras_section):
        for key in ("test", "tests", "test_all"):
            if parser.has_option(extras_section, key):
                specs.extend(_split_requirement_lines(parser.get(extras_section, key)))

    return specs


def _split_requirement_lines(raw: str) -> list[str]:
    specs: list[str] = []
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith(("#", "-")):
            continue
        specs.append(stripped)
    return specs


def requirement_names_from_files(workspace: Path, files: list[str]) -> set[str]:
    names: set[str] = set()
    for relative_path in files:
        path = workspace / relative_path
        if not path.exists():
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "-")):
                continue
            name = requirement_name_for_spec(stripped)
            if name:
                names.add(name)
    return names


def requirement_name_for_spec(spec: str) -> str:
    requirement = _parse_requirement(spec)
    if requirement is not None:
        return requirement["name"].lower()
    token = re.split(r"[<>=!~;\[\s]", spec, maxsplit=1)[0].strip()
    return token.lower()


def normalize_dependency_spec(spec: str) -> str:
    requirement = _parse_requirement(spec)
    if requirement is None:
        return spec.strip()

    if requirement["name"].lower() in NO_MAJOR_CAP_DEPENDENCIES:
        return _rebuild_requirement(requirement)

    if _has_upper_bound(requirement) or _has_exact_or_compatible_bound(requirement):
        return _rebuild_requirement(requirement)

    floor_version = _lowest_open_floor(requirement)
    if floor_version is None:
        return _rebuild_requirement(requirement)

    cap_version = _next_major_cap(floor_version)
    if cap_version is None:
        return _rebuild_requirement(requirement)

    requirement["specifiers"].append(f"<{cap_version}")
    return _rebuild_requirement(requirement)


def _parse_requirement(spec: str):
    stripped = spec.strip()
    if not stripped:
        return None

    if ";" in stripped:
        body, marker = stripped.split(";", 1)
        marker = marker.strip() or None
    else:
        body, marker = stripped, None

    match = re.match(r"^([A-Za-z0-9_.-]+)(\[[A-Za-z0-9_.,-]+\])?(.*)$", body.strip())
    if match is None:
        return None

    name = match.group(1)
    extras = match.group(2) or ""
    remainder = (match.group(3) or "").strip()
    specifiers = [part.strip() for part in remainder.split(",") if part.strip()]
    return {
        "name": name,
        "extras": extras,
        "specifiers": specifiers,
        "marker": marker,
    }


def _has_upper_bound(requirement) -> bool:
    return any(part.startswith(("<=", "<")) for part in requirement["specifiers"])


def _has_exact_or_compatible_bound(requirement) -> bool:
    return any(part.startswith(("==", "~=")) for part in requirement["specifiers"])


def _lowest_open_floor(requirement) -> str | None:
    floors = [
        part[2:].strip() if part.startswith(">=") else part[1:].strip()
        for part in requirement["specifiers"]
        if part.startswith((">=", ">"))
    ]
    if not floors:
        return None

    return min(floors, key=_version_key)


def _next_major_cap(version_text: str) -> str | None:
    match = re.match(r"^(\d+)", version_text)
    if not match:
        return None
    major = int(match.group(1))
    if major == 0:
        return None
    return f"{major + 1}"


def _rebuild_requirement(requirement: dict[str, object]) -> str:
    rebuilt = str(requirement["name"])
    extras = str(requirement["extras"])
    if extras:
        rebuilt += extras
    specifiers = list(requirement["specifiers"])
    if specifiers:
        rebuilt += ",".join(specifiers)
    marker = requirement["marker"]
    if marker:
        rebuilt += f"; {marker}"
    return rebuilt


def _version_key(version_text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", version_text)
    if not parts:
        return (0,)
    return tuple(int(part) for part in parts)


def looks_like_compiled_repo(
    workspace: Path,
    build_system_specs: list[str] | None = None,
) -> bool:
    specs = build_system_specs if build_system_specs is not None else detect_build_system_specs(workspace)
    lowered_names = {
        requirement_name_for_spec(spec)
        for spec in specs
    }
    compiled_markers = {
        "cython",
        "extension-helpers",
        "oldest-supported-numpy",
    }
    if lowered_names & compiled_markers:
        return True
    if (workspace / "cextern").exists():
        return True
    setup_py = workspace / "setup.py"
    if setup_py.exists():
        text = setup_py.read_text(encoding="utf-8", errors="replace")
        if "Extension(" in text or "import setupext" in text or "build_ext" in text:
            return True
    return False


def looks_like_legacy_setup_py_repo(
    workspace: Path,
    *,
    compiled_repo: bool,
) -> bool:
    if compiled_repo:
        return False
    if (workspace / "pyproject.toml").exists():
        return False
    return (workspace / "setup.py").exists()


def select_docker_image(workspace: Path, config: DockerExecutionConfig) -> str:
    python_requires = detect_python_requires(workspace)
    for image in config.image_candidates:
        if docker_image_matches_python_requires(image, python_requires):
            return image
    return config.image


def detect_python_requires(workspace: Path) -> str | None:
    pyproject_path = workspace / "pyproject.toml"
    if pyproject_path.exists():
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
        project = data.get("project")
        if isinstance(project, dict):
            requires_python = project.get("requires-python")
            if isinstance(requires_python, str) and requires_python.strip():
                return requires_python.strip()

    setup_cfg_path = workspace / "setup.cfg"
    if setup_cfg_path.exists():
        parser = configparser.ConfigParser()
        parser.read(setup_cfg_path, encoding="utf-8")
        if parser.has_option("options", "python_requires"):
            requires_python = parser.get("options", "python_requires").strip()
            if requires_python:
                return requires_python
    return None


def docker_image_matches_python_requires(image: str, python_requires: str | None) -> bool:
    if not python_requires:
        return True

    match = re.search(r"python:(\d+)\.(\d+)", image)
    if match is None:
        return True

    version = (int(match.group(1)), int(match.group(2)), 0)
    return _version_satisfies_specifiers(version, python_requires)


def _version_satisfies_specifiers(version: tuple[int, int, int], spec_text: str) -> bool:
    for raw_part in spec_text.split(","):
        part = raw_part.strip()
        if not part:
            continue

        if part.startswith(">="):
            if version < _padded_version_tuple(part[2:]):
                return False
            continue
        if part.startswith(">"):
            if version <= _padded_version_tuple(part[1:]):
                return False
            continue
        if part.startswith("<="):
            if version > _padded_version_tuple(part[2:]):
                return False
            continue
        if part.startswith("<"):
            if version >= _padded_version_tuple(part[1:]):
                return False
            continue
        if part.startswith("=="):
            if version != _padded_version_tuple(part[2:]):
                return False
            continue
        if part.startswith("!="):
            if version == _padded_version_tuple(part[2:]):
                return False
            continue
        if part.startswith("~="):
            lower = _padded_version_tuple(part[2:])
            upper = (lower[0] + 1, 0, 0)
            if version < lower or version >= upper:
                return False
            continue
    return True


def _padded_version_tuple(version_text: str) -> tuple[int, int, int]:
    key = list(_version_key(version_text))
    while len(key) < 3:
        key.append(0)
    return tuple(key[:3])


def build_workspace_pythonpath(workspace: Path, docker_mode: bool) -> str:
    root = "/workspace" if docker_mode else str(workspace)
    parts = []
    if (workspace / "src").exists():
        parts.append(f"{root}/src")
    parts.append(root)
    parts.append("${PYTHONPATH}" if docker_mode else os.environ.get("PYTHONPATH", ""))
    return ":".join(part for part in parts if part)

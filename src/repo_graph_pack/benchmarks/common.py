from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass, field
from typing import Any
from pathlib import Path

from repo_graph_pack.execution import (
    run_shell_commands_docker,
    run_shell_commands_host,
    should_use_docker_tests,
)
from repo_graph_pack.eval.task import TaskGroundTruth, TaskInstance
from repo_graph_pack.patch_utils import normalize_unified_diff
from repo_graph_pack.python_test_env import normalize_python_test_command
from repo_graph_pack.schemas import CodeSpan, RunRecord


@dataclass(slots=True)
class CommandExecution:
    command: str
    returncode: int
    stdout: str
    stderr: str

    def to_dict(self) -> dict[str, str | int]:
        return asdict(self)


@dataclass(slots=True)
class WorkspacePreparationError(Exception):
    """Raised when workspace setup fails (e.g., corrupt test_patch)."""
    task_id: str
    repo: str
    base_commit: str
    phase: str
    message: str
    patch_files: list[str] = field(default_factory=list)

    def __str__(self) -> str:
        return f"WorkspacePreparationError({self.task_id}): {self.phase} - {self.message}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "repo": self.repo,
            "base_commit": self.base_commit,
            "phase": self.phase,
            "message": self.message,
            "patch_files": self.patch_files,
        }


@dataclass(slots=True)
class PatchApplicationResult:
    applied: bool
    message: str


DIFF_START_RE = re.compile(r"^diff --git a/(?P<old>\S+) b/(?P<new>\S+)$")


def infer_repo_url(repo: str) -> str:
    if repo.startswith(("http://", "https://", "git@")):
        return repo
    if "/" in repo:
        return f"https://github.com/{repo}.git"
    raise ValueError("Cannot infer repo URL from task metadata")


def ensure_repo_workspace(task: TaskInstance, run_root: Path) -> Path:
    run_root.mkdir(parents=True, exist_ok=True)
    workspace = run_root / "workspace"
    if workspace.exists():
        shutil.rmtree(workspace)

    local_repo_path = task.metadata.get("local_repo_path")
    if local_repo_path:
        source = Path(local_repo_path).expanduser().resolve()
        if not source.exists():
            raise FileNotFoundError(f"Local repo path does not exist: {source}")
        if (source / ".git").exists():
            _run_process(
                ["git", "clone", "--quiet", str(source), str(workspace)],
                cwd=run_root,
                check=True,
            )
        else:
            shutil.copytree(source, workspace)
    else:
        repo_url = str(task.metadata.get("repo_url") or infer_repo_url(task.repo))
        mirror = ensure_repo_mirror(repo_url)
        _run_process(
            ["git", "clone", "--quiet", str(mirror), str(workspace)],
            cwd=run_root,
            check=True,
        )

    if (workspace / ".git").exists():
        _run_process(
            ["git", "checkout", "--quiet", task.base_commit],
            cwd=workspace,
            check=True,
        )
        _run_process(
            ["git", "reset", "--hard", "--quiet", task.base_commit],
            cwd=workspace,
            check=True,
        )
        _run_process(
            ["git", "clean", "-fdq"],
            cwd=workspace,
            check=True,
        )

    test_patch = str(task.metadata.get("test_patch", "") or "")
    if test_patch.strip():
        patch_result = apply_patch_text(workspace=workspace, patch_text=test_patch)
        if not patch_result.applied:
            raise WorkspacePreparationError(
                task_id=task.task_id,
                repo=task.repo,
                base_commit=task.base_commit,
                phase="test_patch_application",
                message=patch_result.message,
                patch_files=list(extract_changed_files_from_patch(test_patch)),
            )

    return workspace


def ensure_repo_mirror(repo_url: str) -> Path:
    cache_root = repo_cache_root()
    mirror_path = cache_root / mirror_name_for_url(repo_url)
    if mirror_path.exists():
        _run_process(
            ["git", "remote", "update", "--prune"],
            cwd=mirror_path,
            check=True,
            timeout_seconds=1_800,
        )
    else:
        _run_process(
            ["git", "clone", "--mirror", "--quiet", repo_url, str(mirror_path)],
            cwd=cache_root,
            check=True,
            timeout_seconds=1_800,
        )
    return mirror_path


def repo_cache_root() -> Path:
    configured = os.environ.get("RGP_REPO_CACHE_DIR")
    if configured:
        root = Path(configured).expanduser().resolve()
    else:
        root = Path.home() / ".cache" / "repo_graph_pack" / "repo_mirrors"
    root.mkdir(parents=True, exist_ok=True)
    return root


def mirror_name_for_url(repo_url: str) -> str:
    slug = repo_url.rstrip("/").split("/")[-1]
    if slug.endswith(".git"):
        slug = slug[:-4]
    slug = "".join(ch if ch.isalnum() or ch in {"-", "_", "."} else "-" for ch in slug)
    digest = hashlib.sha1(repo_url.encode("utf-8")).hexdigest()[:12]
    return f"{slug}-{digest}.git"


def apply_patch_text(workspace: Path, patch_text: str) -> PatchApplicationResult:
    if not patch_text.strip():
        return PatchApplicationResult(applied=False, message="No patch text provided.")

    if not (workspace / ".git").exists():
        return PatchApplicationResult(
            applied=False,
            message="Workspace is not a git repository; git apply unavailable.",
        )

    normalized_patch = normalize_patch_text(patch_text)
    patch_path = workspace / ".repo_graph_pack.patch"
    patch_path.write_text(normalized_patch, encoding="utf-8")

    check = _run_process(
        ["git", "apply", "--check", "--whitespace=nowarn", str(patch_path)],
        cwd=workspace,
        check=False,
    )
    if check.returncode != 0:
        return PatchApplicationResult(
            applied=False,
            message=_trim_failure_message(check.stderr or check.stdout),
        )

    apply_result = _run_process(
        ["git", "apply", "--whitespace=nowarn", str(patch_path)],
        cwd=workspace,
        check=False,
    )
    if apply_result.returncode != 0:
        return PatchApplicationResult(
            applied=False,
            message=_trim_failure_message(apply_result.stderr or apply_result.stdout),
        )

    return PatchApplicationResult(applied=True, message="Patch applied successfully.")


def benchmark_test_patch_files(task: TaskInstance) -> set[str]:
    return extract_changed_files_from_patch(str(task.metadata.get("test_patch", "") or ""))


def extract_changed_files_from_patch(patch_text: str) -> set[str]:
    files: set[str] = set()
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            files.add(line.removeprefix("+++ b/").strip())
    return files


def strip_patch_files(patch_text: str, excluded_files: set[str]) -> str:
    normalized = normalize_patch_text(patch_text)
    if not normalized.strip() or not excluded_files:
        return normalized

    chunks = split_patch_chunks(normalized)
    kept_chunks: list[str] = []
    for chunk in chunks:
        file_path = patch_chunk_file_path(chunk)
        if file_path is not None and file_path in excluded_files:
            continue
        kept_chunks.append(chunk)
    return "".join(kept_chunks)


def split_patch_chunks(normalized_patch: str) -> list[str]:
    lines = normalized_patch.splitlines(keepends=True)
    if not lines:
        return []
    chunks: list[list[str]] = []
    current: list[str] = []
    for line in lines:
        if line.startswith("diff --git ") and current:
            chunks.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        chunks.append(current)
    return ["".join(chunk) for chunk in chunks]


def patch_chunk_file_path(chunk: str) -> str | None:
    for line in chunk.splitlines():
        if line.startswith("+++ b/"):
            return line.removeprefix("+++ b/").strip()
        match = DIFF_START_RE.match(line)
        if match:
            return match.group("new")
    return None


def normalize_patch_text(patch_text: str) -> str:
    return normalize_unified_diff(patch_text)


def extract_test_commands(task: TaskInstance) -> list[str]:
    for key in ("test_commands", "evaluation_commands", "commands"):
        value = task.metadata.get(key)
        if isinstance(value, list):
            commands = [str(item) for item in value if str(item).strip()]
            if commands:
                return commands

    for key in ("test_command", "evaluation_command", "command"):
        value = task.metadata.get(key)
        if isinstance(value, str) and value.strip():
            return [value]

    test_patch = task.metadata.get("test_patch")
    if test_patch:
        from repo_graph_pack.benchmarks.manifests import derive_test_commands_from_test_patch

        return derive_test_commands_from_test_patch(test_patch)

    return []


def run_shell_commands(
    commands: list[str],
    cwd: Path,
    timeout_seconds: int = 900,
) -> list[CommandExecution]:
    use_docker = should_use_docker_tests()
    env_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH", "").strip()
    normalized_commands = (
        [
            normalize_python_test_command(
                command=command,
                env_python=env_python,
                workspace=cwd,
                docker_mode=False,
            )
            for command in commands
        ]
        if env_python and not use_docker
        else commands
    )
    raw_results = (
        run_shell_commands_docker(commands=normalized_commands, cwd=cwd, timeout_seconds=timeout_seconds)
        if use_docker
        else run_shell_commands_host(commands=normalized_commands, cwd=cwd, timeout_seconds=timeout_seconds)
    )
    return [
        CommandExecution(
            command=result.command,
            returncode=result.returncode,
            stdout=result.stdout,
            stderr=result.stderr,
        )
        for result in raw_results
    ]


def commands_succeeded(executions: list[CommandExecution]) -> bool:
    return bool(executions) and all(item.returncode == 0 for item in executions)


def compute_set_metrics(predicted: set[str], gold: set[str], prefix: str) -> dict[str, float]:
    if not predicted and not gold:
        precision = recall = f1 = 1.0
    else:
        true_positive = len(predicted & gold)
        precision = true_positive / len(predicted) if predicted else 0.0
        recall = true_positive / len(gold) if gold else 0.0
        if precision + recall == 0.0:
            f1 = 0.0
        else:
            f1 = 2.0 * precision * recall / (precision + recall)

    return {
        f"{prefix}_precision": round(precision, 6),
        f"{prefix}_recall": round(recall, 6),
        f"{prefix}_f1": round(f1, 6),
    }


def compute_retrieval_metrics(
    workspace: Path,
    run_record: RunRecord,
    ground_truth: TaskGroundTruth,
) -> dict[str, float]:
    predicted_files = set(run_record.retrieved_files)
    gold_files = set(ground_truth.gold_files)
    metrics = compute_set_metrics(predicted_files, gold_files, prefix="file_context")

    predicted_blocks = _collect_predicted_blocks(workspace, run_record)
    gold_blocks = {
        (span.file_path, span.start_line, span.end_line) for span in ground_truth.gold_spans
    }
    metrics.update(compute_set_metrics(predicted_blocks, gold_blocks, prefix="block_context"))

    predicted_lines = _collect_predicted_lines(workspace, run_record)
    gold_lines = _collect_gold_lines(ground_truth.gold_spans)
    metrics.update(compute_set_metrics(predicted_lines, gold_lines, prefix="line_context"))

    metrics["retrieved_file_count"] = float(len(predicted_files))
    metrics["gold_file_count"] = float(len(gold_files))
    return metrics


def _collect_predicted_blocks(
    workspace: Path,
    run_record: RunRecord,
) -> set[tuple[str, int, int]]:
    blocks: set[tuple[str, int, int]] = set()
    for artifact in run_record.retrieved_artifacts:
        if artifact.span is not None:
            blocks.add(
                (artifact.span.file_path, artifact.span.start_line, artifact.span.end_line)
            )
            continue
        line_count = _line_count_for_file(workspace, artifact.file_path)
        if line_count > 0:
            blocks.add((artifact.file_path, 1, line_count))
    return blocks


def _collect_predicted_lines(
    workspace: Path,
    run_record: RunRecord,
) -> set[tuple[str, int]]:
    lines: set[tuple[str, int]] = set()
    for artifact in run_record.retrieved_artifacts:
        if artifact.span is not None:
            for line_no in range(artifact.span.start_line, artifact.span.end_line + 1):
                lines.add((artifact.span.file_path, line_no))
            continue
        line_count = _line_count_for_file(workspace, artifact.file_path)
        for line_no in range(1, line_count + 1):
            lines.add((artifact.file_path, line_no))
    return lines


def _collect_gold_lines(spans: list[CodeSpan]) -> set[tuple[str, int]]:
    lines: set[tuple[str, int]] = set()
    for span in spans:
        for line_no in range(span.start_line, span.end_line + 1):
            lines.add((span.file_path, line_no))
    return lines


def _line_count_for_file(workspace: Path, file_path: str) -> int:
    target = workspace / file_path
    if not target.exists():
        return 0
    with target.open("r", encoding="utf-8", errors="replace") as handle:
        return sum(1 for _ in handle)


def _trim_failure_message(message: str, limit: int = 500) -> str:
    compact = " ".join(message.split())
    return compact[:limit] if compact else "Unknown failure"


def _run_process(
    command: list[str],
    cwd: Path,
    check: bool,
    timeout_seconds: int = 300,
) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            command,
            cwd=str(cwd),
            check=check,
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        if check:
            raise
        return subprocess.CompletedProcess(
            args=command,
            returncode=124,
            stdout=exc.stdout or "",
            stderr=(exc.stderr or "") + f"\nTimed out after {timeout_seconds}s.",
        )

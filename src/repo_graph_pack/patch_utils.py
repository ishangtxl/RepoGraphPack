from __future__ import annotations

import re
import subprocess
from pathlib import Path


HUNK_HEADER_RE = re.compile(
    r"^@@ -(?P<old_start>\d+)(?:,(?P<old_count>\d+))? \+(?P<new_start>\d+)(?:,(?P<new_count>\d+))? @@(?P<suffix>.*)$"
)


def normalize_unified_diff(patch_text: str) -> str:
    text = patch_text.replace("\r\n", "\n").strip("\n")
    if not text:
        return text

    lines = text.splitlines()
    if lines and lines[0].startswith("--- a/") and len(lines) > 1 and lines[1].startswith("+++ b/"):
        old_path = lines[0].removeprefix("--- a/").strip()
        new_path = lines[1].removeprefix("+++ b/").strip()
        lines = [f"diff --git a/{old_path} b/{new_path}", *lines]

    lines = repair_hunk_headers(lines)
    normalized = "\n".join(lines)
    if not normalized.endswith("\n"):
        normalized += "\n"
    return normalized


def repair_hunk_headers(lines: list[str]) -> list[str]:
    repaired = list(lines)
    index = 0
    while index < len(repaired):
        header = repaired[index]
        match = HUNK_HEADER_RE.match(header)
        if not match:
            index += 1
            continue

        block_end = index + 1
        while block_end < len(repaired):
            next_line = repaired[block_end]
            if next_line.startswith("@@ ") or next_line.startswith("diff --git ") or next_line.startswith("--- a/"):
                break
            block_end += 1

        block_lines = repaired[index + 1 : block_end]
        old_count = 0
        new_count = 0
        for line in block_lines:
            if line.startswith("-"):
                old_count += 1
            elif line.startswith("+"):
                new_count += 1
            elif line.startswith(" ") or line == "":
                old_count += 1
                new_count += 1
            else:
                old_count += 1
                new_count += 1

        old_start = match.group("old_start")
        new_start = match.group("new_start")
        suffix = match.group("suffix")
        repaired[index] = f"@@ -{old_start},{old_count} +{new_start},{new_count} @@{suffix}"
        index = block_end

    return repaired


def apply_exact_edit(
    workspace: Path,
    relative_path: str,
    old_text: str,
    new_text: str,
) -> dict[str, str | bool]:
    target = safe_workspace_file(workspace, relative_path)
    if target is None:
        return {"applied": False, "message": f"Unsafe or invalid path: {relative_path}"}
    if not target.exists() or not target.is_file():
        return {"applied": False, "message": f"File not found: {relative_path}"}
    source = target.read_text(encoding="utf-8", errors="replace")
    if old_text not in source:
        return {"applied": False, "message": "old_text not found exactly in file."}
    occurrences = source.count(old_text)
    if occurrences != 1:
        return {
            "applied": False,
            "message": f"old_text matched {occurrences} times; expected exactly 1.",
        }
    updated = source.replace(old_text, new_text, 1)
    target.write_text(updated, encoding="utf-8")
    return {"applied": True, "message": f"Updated {relative_path} via exact replacement."}


def synthesize_workspace_diff(workspace: Path) -> str:
    if not (workspace / ".git").exists():
        return ""
    tracked_result = subprocess.run(
        ["git", "diff", "--no-ext-diff", "HEAD", "--", "."],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    untracked_paths = list_untracked_files(workspace)
    if not untracked_paths:
        return tracked_result.stdout
    untracked_result = subprocess.run(
        ["git", "diff", "--no-ext-diff", "--no-index", "--", "/dev/null", *untracked_paths],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    untracked_diff = normalize_no_index_new_file_diff(untracked_result.stdout, workspace)
    return tracked_result.stdout + untracked_diff


def list_untracked_files(workspace: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def normalize_no_index_new_file_diff(diff_text: str, workspace: Path) -> str:
    text = diff_text.replace("\r\n", "\n")
    workspace_prefix = str(workspace.resolve()) + "/"
    text = text.replace(f"a/dev/null", "/dev/null")
    text = text.replace(f"--- a/dev/null", "--- /dev/null")
    text = text.replace(workspace_prefix, "")
    lines = []
    for line in text.splitlines():
        if line.startswith("diff --git a/dev/null b/"):
            path = line.removeprefix("diff --git a/dev/null b/")
            lines.append(f"diff --git a/{path} b/{path}")
            lines.append("new file mode 100644")
            continue
        lines.append(line)
    normalized = "\n".join(lines)
    if normalized and not normalized.endswith("\n"):
        normalized += "\n"
    return normalized


def safe_workspace_file(workspace: Path, relative_path: str) -> Path | None:
    cleaned = relative_path.strip()
    if not cleaned:
        return None
    candidate = (workspace / cleaned).resolve()
    try:
        candidate.relative_to(workspace.resolve())
    except ValueError:
        return None
    return candidate

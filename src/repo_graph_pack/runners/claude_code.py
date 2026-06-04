from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any

from repo_graph_pack.patch_utils import synthesize_workspace_diff
from repo_graph_pack.runners.claude_foundry import extract_runner_test_commands


DEFAULT_CLAUDE_CODE_BIN = str(Path.home() / ".local" / "bin" / "claude")
DEFAULT_CLAUDE_CODE_MAX_DIFF_GUARD_ATTEMPTS = 2
RG_GREP_LINE_PATTERN = re.compile(r"^(?P<path>[^:\n]+):(?P<line>\d+):(?P<snippet>.*)$")
SED_LINE_RANGE_PATTERN = re.compile(
    r"""sed\s+-n\s+['"]?(?P<start>\d+),(?P<end>\d+)p['"]?\s+(?P<path>\S+)"""
)
CAT_FILE_PATTERN = re.compile(r"^\s*cat\s+(?P<path>\S+)\s*$")
HEAD_FILE_PATTERN = re.compile(r"^\s*head\s+-n\s+(?P<count>\d+)\s+(?P<path>\S+)\s*$")
TAIL_FILE_PATTERN = re.compile(r"^\s*tail\s+-n\s+(?P<count>\d+)\s+(?P<path>\S+)\s*$")


def main() -> None:
    task = _read_json_env("RGP_TASK_PATH")
    prepared_context = _read_json_env("RGP_CONTEXT_JSON_PATH")
    run_config = _read_json_env("RGP_RUN_CONFIG_PATH")
    output_path = Path(os.environ["RGP_OUTPUT_PATH"])
    workspace = Path(os.environ["RGP_WORKSPACE"]).resolve()

    prompt = build_claude_code_prompt(
        task=task,
        prepared_context=prepared_context,
        workspace=workspace,
        test_commands=extract_runner_test_commands(task),
    )
    result = run_claude_code_session(
        prompt=prompt,
        workspace=workspace,
        model_name=resolve_claude_code_model_name(str(run_config.get("model_name", "opus"))),
        prepared_context=prepared_context,
        max_turns=int(run_config.get("max_turns", 20)),
    )
    output_path.write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding="utf-8")


def run_claude_code_session(
    prompt: str,
    workspace: Path,
    model_name: str,
    prepared_context: dict[str, Any],
    max_turns: int,
) -> dict[str, Any]:
    claude_bin = resolve_claude_code_binary()
    env = build_claude_code_env()
    payload: dict[str, Any] | None = None
    resume_session_id: str | None = None
    prompt_text = prompt
    for attempt in range(1, DEFAULT_CLAUDE_CODE_MAX_DIFF_GUARD_ATTEMPTS + 1):
        command = build_claude_code_command(
            claude_bin=claude_bin,
            model_name=model_name,
            max_turns=max_turns,
            resume_session_id=resume_session_id,
        )
        process = subprocess.run(
            command,
            cwd=str(workspace),
            env=env,
            input=prompt_text,
            capture_output=True,
            text=True,
            timeout=3_600,
            check=False,
        )
        parsed = parse_claude_code_stream(
            stdout=process.stdout,
            workspace=workspace,
            initial_section_titles=context_section_titles(prepared_context) if payload is None else [],
            initial_prompt=prompt_text,
            command=command,
            process_returncode=process.returncode,
            stderr=process.stderr,
        )
        payload = parsed if payload is None else merge_claude_code_payloads(payload, parsed)
        patch_text = synthesize_workspace_diff(workspace)
        resume_session_id = parsed["metadata"].get("session_id") or resume_session_id
        if patch_text.strip():
            payload["patch_text"] = patch_text
            payload["metadata"]["diff_guard_attempts"] = attempt
            payload["metadata"]["workspace_diff_already_applied"] = True
            return payload
        if attempt < DEFAULT_CLAUDE_CODE_MAX_DIFF_GUARD_ATTEMPTS and resume_session_id:
            prompt_text = build_diff_guard_followup_prompt()
            continue
        payload["patch_text"] = patch_text
        payload["metadata"]["diff_guard_attempts"] = attempt
        payload["metadata"]["diff_guard_failed"] = True
        payload["assistant_text"] = append_text(
            payload.get("assistant_text", ""),
            "No workspace diff was produced.",
        ).strip()
        return payload
    raise RuntimeError("Claude Code diff-guard loop terminated unexpectedly.")


def build_claude_code_command(
    claude_bin: str,
    model_name: str,
    max_turns: int,
    resume_session_id: str | None = None,
) -> list[str]:
    command = [
        claude_bin,
        "--bare",
        "-p",
        "--model",
        model_name,
        "--max-turns",
        str(max_turns),
        "--output-format",
        "stream-json",
        "--verbose",
        "--permission-mode",
        "acceptEdits",
        "--tools",
        "Bash,Edit,Read",
    ]
    if resume_session_id:
        command.extend(["--resume", resume_session_id])
    return command


def build_diff_guard_followup_prompt() -> str:
    return (
        "No file modifications were detected in the workspace. "
        "Continue working. You must leave a non-empty git diff before finishing. "
        "Use Edit to change files, then verify with Bash `git diff --stat` or tests as needed."
    )


def merge_claude_code_payloads(
    base: dict[str, Any],
    update: dict[str, Any],
) -> dict[str, Any]:
    merged = dict(base)
    merged["assistant_text"] = update.get("assistant_text", "") or base.get("assistant_text", "")
    merged["retrieved_artifacts"] = dedupe_artifact_dicts(
        [*base.get("retrieved_artifacts", []), *update.get("retrieved_artifacts", [])]
    )
    turns = list(base.get("turns", []))
    next_index = len(turns) + 1
    for turn in update.get("turns", []):
        cloned = dict(turn)
        cloned["turn_index"] = next_index
        next_index += 1
        turns.append(cloned)
    merged["turns"] = turns
    metadata = dict(base.get("metadata", {}))
    metadata.update(update.get("metadata", {}))
    merged["metadata"] = metadata
    return merged


def dedupe_artifact_dicts(artifacts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    merged: list[dict[str, Any]] = []
    seen: set[str] = set()
    for artifact in artifacts:
        artifact_id = str(artifact.get("artifact_id", ""))
        if artifact_id in seen:
            continue
        seen.add(artifact_id)
        merged.append(artifact)
    return merged


def resolve_claude_code_binary() -> str:
    override = os.environ.get("RGP_CLAUDE_CODE_BIN", "").strip()
    if override:
        return override
    found = shutil.which("claude")
    if found:
        return found
    if Path(DEFAULT_CLAUDE_CODE_BIN).exists():
        return DEFAULT_CLAUDE_CODE_BIN
    raise RuntimeError("Claude Code binary not found. Set RGP_CLAUDE_CODE_BIN or install claude.")


def build_claude_code_env() -> dict[str, str]:
    env = os.environ.copy()
    env.setdefault("CLAUDE_CODE_USE_FOUNDRY", "1")
    env.setdefault("CLAUDE_CODE_SKIP_FOUNDRY_AUTH", "1")
    if env.get("RGP_TEST_ENV_PYTHON_PATH"):
        env.setdefault("PYTHONWARNINGS", "ignore::DeprecationWarning")
    env["PATH"] = os.pathsep.join(
        dedupe_paths(
            [
                str(Path.home() / ".local" / "bin"),
                env.get("PATH", ""),
            ]
        )
    )
    return env


def build_claude_code_prompt(
    task: dict[str, Any],
    prepared_context: dict[str, Any],
    workspace: Path,
    test_commands: list[str],
) -> str:
    injected_text = str(prepared_context.get("injected_text", "")).strip()
    test_block = "\n".join(f"- {command}" for command in test_commands) if test_commands else "(none)"
    test_env_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH", "").strip()
    test_env_block = (
        f"Prepared Python test environment: {test_env_python}\n"
        f"When running pytest, prefer `PYTHONWARNINGS=ignore::DeprecationWarning {test_env_python} -m pytest -W ignore::DeprecationWarning ...` "
        "so dependencies come from the prepared environment and old-repo Python deprecations do not mask benchmark results.\n\n"
        if test_env_python
        else ""
    )
    return (
        "Repository patch task.\n\n"
        f"Workspace root: {workspace}\n\n"
        "Task:\n"
        f"{task['problem_statement']}\n\n"
        "Injected context:\n"
        f"{injected_text if injected_text else '(none)'}\n\n"
        "Available benchmark test commands:\n"
        f"{test_block}\n\n"
        f"{test_env_block}"
        "Important instructions:\n"
        "- Modify files directly in the workspace using tools.\n"
        "- Prefer Read for file inspection and Bash for search or tests.\n"
        "- Prefer targeted repo exploration over broad scans.\n"
        "- If benchmark tests are available, try to run them before finishing.\n"
        "- Do not claim the fix is complete unless you have actually modified files in the workspace.\n"
        "- Your work only counts if it produces a real git diff in the repository.\n"
        "- If you have not changed any files yet, keep working instead of giving a completion summary.\n"
        "- End with a short plain-text summary only. Do not include markdown fences.\n"
    )


def resolve_claude_code_model_name(requested_model: str) -> str:
    lowered = requested_model.strip().lower()
    if lowered in {"opus", "claude-opus", ""}:
        return os.environ.get("ANTHROPIC_DEFAULT_OPUS_MODEL", "claude-opus-4-5").strip()
    if lowered in {"sonnet", "claude-sonnet"}:
        return os.environ.get("ANTHROPIC_DEFAULT_SONNET_MODEL", "claude-sonnet-4-5").strip()
    return requested_model.strip()


def parse_claude_code_stream(
    stdout: str,
    workspace: Path,
    initial_section_titles: list[str],
    initial_prompt: str,
    command: list[str],
    process_returncode: int,
    stderr: str,
) -> dict[str, Any]:
    events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    turns: list[dict[str, Any]] = []
    turn_by_msg_id: dict[str, dict[str, Any]] = {}
    pending_tool_uses: dict[str, tuple[dict[str, Any], str, dict[str, Any]]] = {}
    retrieved_artifacts: list[dict[str, Any]] = []
    seen_artifact_ids: set[str] = set()
    final_result: dict[str, Any] | None = None
    session_id = None

    for event in events:
        event_type = str(event.get("type", ""))
        if event_type == "system":
            session_id = event.get("session_id") or session_id
            continue
        if event_type == "assistant":
            session_id = event.get("session_id") or session_id
            message = event.get("message") or {}
            msg_id = str(message.get("id", uuid.uuid4().hex))
            turn = turn_by_msg_id.get(msg_id)
            if turn is None:
                turn = {
                    "turn_index": len(turns) + 1,
                    "prompt_text": initial_prompt if not turns else "",
                    "retrieved_artifact_ids": [],
                    "injected_section_titles": initial_section_titles if not turns else [],
                    "tool_calls": [],
                    "assistant_text": "",
                    "usage": zero_usage_dict(),
                }
                turns.append(turn)
                turn_by_msg_id[msg_id] = turn
            for part in message.get("content", []):
                part_type = part.get("type")
                if part_type == "tool_use":
                    tool_name = str(part.get("name", "tool"))
                    tool_input = dict(part.get("input", {}) or {})
                    tool_id = str(part.get("id", uuid.uuid4().hex))
                    turn["tool_calls"].append(render_tool_call(tool_name, tool_input))
                    pending_tool_uses[tool_id] = (turn, tool_name, tool_input)
                elif part_type == "text":
                    text = str(part.get("text", "")).strip()
                    if text:
                        turn["assistant_text"] = append_text(turn["assistant_text"], text)
        elif event_type == "user":
            tool_result = event.get("tool_use_result")
            message = event.get("message") or {}
            if not tool_result:
                continue
            content = message.get("content") or []
            if not content:
                continue
            tool_use_id = str(content[0].get("tool_use_id", ""))
            pending = pending_tool_uses.get(tool_use_id)
            if pending is None:
                continue
            turn, tool_name, tool_input = pending
            artifacts = artifacts_from_tool_result(
                tool_name=tool_name,
                tool_input=tool_input,
                tool_result=tool_result,
                workspace=workspace,
            )
            for artifact in artifacts:
                if artifact["artifact_id"] in seen_artifact_ids:
                    continue
                seen_artifact_ids.add(artifact["artifact_id"])
                retrieved_artifacts.append(artifact)
                turn["retrieved_artifact_ids"].append(artifact["artifact_id"])
        elif event_type == "result":
            final_result = event
            session_id = event.get("session_id") or session_id

    if not turns:
        turns.append(
            {
                "turn_index": 1,
                "prompt_text": initial_prompt,
                "retrieved_artifact_ids": [],
                "injected_section_titles": initial_section_titles,
                "tool_calls": [],
                "assistant_text": "",
                "usage": zero_usage_dict(),
            }
        )

    if final_result:
        aggregate_usage = final_result.get("usage") or {}
        turns[-1]["usage"] = usage_from_result(aggregate_usage, final_result)
        assistant_summary = str(final_result.get("result", "")).strip()
    else:
        assistant_summary = turns[-1]["assistant_text"]

    if assistant_summary and not turns[-1]["assistant_text"]:
        turns[-1]["assistant_text"] = assistant_summary

    metadata = {
        "runner": "claude_code",
        "claude_command": " ".join(command),
        "subprocess_returncode": process_returncode,
        "stderr_tail": stderr[-1_000:],
        "stdout_tail": stdout[-2_000:],
        "session_id": session_id,
    }
    if final_result is not None:
        metadata["claude_result"] = {
            "is_error": final_result.get("is_error", False),
            "terminal_reason": final_result.get("terminal_reason"),
            "api_error_status": final_result.get("api_error_status"),
            "num_turns": final_result.get("num_turns"),
            "model_usage": final_result.get("modelUsage", {}),
        }

    return {
        "run_id": uuid.uuid4().hex,
        "assistant_text": assistant_summary,
        "retrieved_artifacts": retrieved_artifacts,
        "turns": turns,
        "metadata": metadata,
    }


def artifacts_from_tool_result(
    tool_name: str,
    tool_input: dict[str, Any],
    tool_result: Any,
    workspace: Path,
) -> list[dict[str, Any]]:
    if tool_name == "Read":
        return artifacts_from_read_result(tool_input, tool_result, workspace)
    if tool_name == "Bash":
        return artifacts_from_bash_result(tool_input, tool_result, workspace)
    if tool_name == "Edit":
        return artifacts_from_edit_result(tool_input, workspace)
    return []


def artifacts_from_read_result(
    tool_input: dict[str, Any],
    tool_result: Any,
    workspace: Path,
) -> list[dict[str, Any]]:
    if not isinstance(tool_result, dict):
        return []
    file_info = tool_result.get("file") or {}
    file_path = normalize_workspace_path(str(file_info.get("filePath") or tool_input.get("file_path") or ""), workspace)
    if not file_path:
        return []
    content = str(file_info.get("content", ""))
    start_line = int(file_info.get("startLine", 1) or 1)
    num_lines = int(file_info.get("numLines", max(1, content.count("\n") + 1)) or 1)
    end_line = start_line + max(num_lines - 1, 0)
    return [
        {
            "artifact_id": f"claude_read:{file_path}:{start_line}:{end_line}",
            "kind": "snippet",
            "file_path": file_path,
            "score": 1.0,
            "rationale": "Claude Code Read tool",
            "span": {
                "file_path": file_path,
                "start_line": start_line,
                "end_line": end_line,
                "content": content,
            },
            "metadata": {"tool": "Read"},
        }
    ]


def artifacts_from_edit_result(
    tool_input: dict[str, Any],
    workspace: Path,
) -> list[dict[str, Any]]:
    file_path = normalize_workspace_path(str(tool_input.get("file_path", "")), workspace)
    if not file_path:
        return []
    return [
        {
            "artifact_id": f"claude_edit:{file_path}",
            "kind": "file",
            "file_path": file_path,
            "score": 1.0,
            "rationale": "Claude Code Edit tool",
            "metadata": {"tool": "Edit"},
        }
    ]


def artifacts_from_bash_result(
    tool_input: dict[str, Any],
    tool_result: Any,
    workspace: Path,
) -> list[dict[str, Any]]:
    command = str(tool_input.get("command", "")).strip()
    stdout = bash_result_stdout(tool_result)
    artifacts: list[dict[str, Any]] = []

    for line in stdout.splitlines():
        match = RG_GREP_LINE_PATTERN.match(line.strip())
        if not match:
            continue
        file_path = normalize_workspace_path(match.group("path"), workspace)
        if not file_path:
            continue
        start_line = int(match.group("line"))
        snippet = match.group("snippet")
        artifacts.append(
            {
                "artifact_id": f"claude_bash_rg:{file_path}:{start_line}",
                "kind": "snippet",
                "file_path": file_path,
                "score": 1.0,
                "rationale": f"Claude Code Bash search: {command}",
                "span": {
                    "file_path": file_path,
                    "start_line": start_line,
                    "end_line": start_line,
                    "content": snippet,
                },
                "metadata": {"tool": "Bash", "command": command},
            }
        )

    if artifacts:
        return artifacts

    direct_read = parse_bash_file_read(command)
    if direct_read is None:
        return []
    file_path, start_line, end_line = direct_read
    normalized = normalize_workspace_path(file_path, workspace)
    if not normalized:
        return []
    return [
        {
            "artifact_id": f"claude_bash_read:{normalized}:{start_line}:{end_line}",
            "kind": "snippet",
            "file_path": normalized,
            "score": 1.0,
            "rationale": f"Claude Code Bash read: {command}",
            "span": {
                "file_path": normalized,
                "start_line": start_line,
                "end_line": end_line,
                "content": stdout,
            },
            "metadata": {"tool": "Bash", "command": command},
        }
    ]


def bash_result_stdout(tool_result: Any) -> str:
    if isinstance(tool_result, dict):
        return str(tool_result.get("stdout", ""))
    if tool_result is None:
        return ""
    return str(tool_result)


def parse_bash_file_read(command: str) -> tuple[str, int, int] | None:
    command = command.strip()
    if match := SED_LINE_RANGE_PATTERN.match(command):
        return (match.group("path"), int(match.group("start")), int(match.group("end")))
    if match := CAT_FILE_PATTERN.match(command):
        return (match.group("path"), 1, 10_000)
    if match := HEAD_FILE_PATTERN.match(command):
        count = int(match.group("count"))
        return (match.group("path"), 1, max(1, count))
    if match := TAIL_FILE_PATTERN.match(command):
        count = int(match.group("count"))
        return (match.group("path"), 1, max(1, count))
    return None


def normalize_workspace_path(raw_path: str, workspace: Path) -> str | None:
    if not raw_path:
        return None
    path = Path(raw_path)
    if not path.is_absolute():
        candidate = (workspace / path).resolve()
    else:
        candidate = path.resolve()
    try:
        rel = candidate.relative_to(workspace.resolve())
    except ValueError:
        return None
    return str(rel)


def render_tool_call(tool_name: str, tool_input: dict[str, Any]) -> str:
    if tool_name == "Read":
        return f"Read({tool_input.get('file_path', '')})"
    if tool_name == "Edit":
        return f"Edit({tool_input.get('file_path', '')})"
    if tool_name == "Bash":
        return f"Bash({tool_input.get('command', '')})"
    return tool_name


def append_text(existing: str, new_text: str) -> str:
    if not existing:
        return new_text
    return existing + "\n" + new_text


def zero_usage_dict() -> dict[str, Any]:
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_input_tokens": 0,
        "cost_usd": 0.0,
        "latency_seconds": 0.0,
    }


def usage_from_result(usage: dict[str, Any], final_result: dict[str, Any]) -> dict[str, Any]:
    return {
        "input_tokens": int(usage.get("input_tokens", 0)),
        "output_tokens": int(usage.get("output_tokens", 0)),
        "cached_input_tokens": int(usage.get("cache_read_input_tokens", 0)),
        "cost_usd": float(final_result.get("total_cost_usd", 0.0) or 0.0),
        "latency_seconds": float(final_result.get("duration_ms", 0) or 0) / 1000.0,
    }


def context_section_titles(prepared_context: dict[str, Any]) -> list[str]:
    titles: list[str] = []
    for section in prepared_context.get("sections", []):
        title = str(section.get("title", "")).strip()
        if title:
            titles.append(title)
    return titles


def dedupe_paths(paths: list[str]) -> list[str]:
    parts: list[str] = []
    seen: set[str] = set()
    for entry in paths:
        for part in entry.split(os.pathsep):
            text = part.strip()
            if not text or text in seen:
                continue
            seen.add(text)
            parts.append(text)
    return parts


def _read_json_env(name: str) -> dict[str, Any]:
    path = Path(os.environ[name])
    return json.loads(path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()

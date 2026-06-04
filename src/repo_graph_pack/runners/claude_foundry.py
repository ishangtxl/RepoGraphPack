from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from hashlib import sha1
from pathlib import Path
from typing import Any

from repo_graph_pack.execution import (
    build_workspace_pythonpath,
    detect_dependency_specs,
    detect_requirements_files,
    run_shell_commands_docker,
    run_shell_commands_host,
    should_use_docker_tests,
)
from repo_graph_pack.methods.observation_masking import ObservationMaskMode, mask_observation_text
from repo_graph_pack.patch_utils import (
    apply_exact_edit,
    normalize_unified_diff,
    safe_workspace_file,
    synthesize_workspace_diff,
)


DEFAULT_ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_MAX_OUTPUT_TOKENS = 4_000
DEFAULT_SEARCH_HIT_LIMIT = 20
DEFAULT_READ_CHAR_LIMIT = 20_000
DEFAULT_REQUEST_TIMEOUT_SECONDS = 300
DEFAULT_MAX_RETRIES = 6
DEFAULT_RETRY_SLEEP_SECONDS = 5
DEFAULT_TOOL_OUTPUT_LIMIT = 6_000
DEFAULT_ENV_BOOTSTRAP_TIMEOUT_SECONDS = 1_800
DEFAULT_ENV_LAYOUT_VERSION = "v2"


@dataclass(slots=True)
class FoundryConfig:
    endpoint_url: str
    api_key: str
    model_name: str
    anthropic_version: str = DEFAULT_ANTHROPIC_VERSION
    max_output_tokens: int = DEFAULT_MAX_OUTPUT_TOKENS
    request_timeout_seconds: int = DEFAULT_REQUEST_TIMEOUT_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES

    @classmethod
    def from_env(cls, requested_model: str) -> "FoundryConfig":
        raw_url = os.environ.get("ANTHROPIC_FOUNDRY_BASE_URL", "")
        api_key = os.environ.get("ANTHROPIC_FOUNDRY_API_KEY", "").strip()
        if not raw_url.strip():
            raise RuntimeError("ANTHROPIC_FOUNDRY_BASE_URL is not set.")
        if not api_key:
            raise RuntimeError("ANTHROPIC_FOUNDRY_API_KEY is not set.")

        endpoint_url = normalize_foundry_base_url(raw_url)
        model_name = resolve_foundry_model_name(requested_model=requested_model)
        version = normalize_shell_text(
            os.environ.get("ANTHROPIC_VERSION", DEFAULT_ANTHROPIC_VERSION)
        )
        request_timeout = int(
            normalize_shell_text(
                os.environ.get(
                    "ANTHROPIC_FOUNDRY_REQUEST_TIMEOUT_SECONDS",
                    str(DEFAULT_REQUEST_TIMEOUT_SECONDS),
                )
            )
        )
        max_retries = int(
            normalize_shell_text(
                os.environ.get(
                    "ANTHROPIC_FOUNDRY_MAX_RETRIES",
                    str(DEFAULT_MAX_RETRIES),
                )
            )
        )
        return cls(
            endpoint_url=endpoint_url,
            api_key=api_key,
            model_name=model_name,
            anthropic_version=version,
            request_timeout_seconds=request_timeout,
            max_retries=max_retries,
        )


def main() -> None:
    task = _read_json_env("RGP_TASK_PATH")
    prepared_context = _read_json_env("RGP_CONTEXT_JSON_PATH")
    run_config = _read_json_env("RGP_RUN_CONFIG_PATH")
    output_path = Path(os.environ["RGP_OUTPUT_PATH"])
    workspace = Path(os.environ["RGP_WORKSPACE"]).resolve()
    runtime_hints = _read_json_env("RGP_RUNTIME_HINTS_PATH")

    config = FoundryConfig.from_env(requested_model=str(run_config.get("model_name", "sonnet")))
    max_turns = int(run_config.get("max_turns", 12))
    condition_name = str(run_config.get("condition", "no_retrieval"))
    observation_limit = _optional_int_env("RGP_OBSERVATION_LIMIT_CHARS")
    observation_mode = ObservationMaskMode(
        str(runtime_hints.get("observation_mask_mode", ObservationMaskMode.HEAD_TAIL))
    ) if runtime_hints.get("observation_mask_mode") else ObservationMaskMode.HEAD_TAIL

    result = run_agent_loop(
        task=task,
        prepared_context=prepared_context,
        workspace=workspace,
        config=config,
        max_turns=max_turns,
        observation_limit_chars=observation_limit if condition_name == "observation_masking" else None,
        observation_mask_mode=observation_mode,
    )
    output_path.write_text(json.dumps(result, ensure_ascii=True, indent=2), encoding="utf-8")


def run_agent_loop(
    task: dict[str, Any],
    prepared_context: dict[str, Any],
    workspace: Path,
    config: FoundryConfig,
    max_turns: int,
    observation_limit_chars: int | None,
    observation_mask_mode: ObservationMaskMode,
) -> dict[str, Any]:
    test_commands = extract_runner_test_commands(task)
    messages: list[dict[str, Any]] = [
        {
            "role": "user",
            "content": _build_initial_user_prompt(
                task=task,
                prepared_context=prepared_context,
                workspace=workspace,
                test_commands=test_commands,
            ),
        }
    ]

    turns: list[dict[str, Any]] = []
    retrieved_artifacts: list[dict[str, Any]] = []
    final_patch = ""
    final_summary = ""
    active_patch = ""
    tests_ran = False
    tests_passed_in_loop = False
    workspace_has_live_edits = False
    read_counts: dict[str, int] = {}
    search_turns_without_edit = 0
    graph_commitment_notified = False
    initial_section_titles = context_section_titles(prepared_context)

    for turn_index in range(1, max_turns + 1):
        prompt_text = _flatten_messages(messages)
        turn_retrieved_ids: list[str] = []
        turn_injected_titles = initial_section_titles if turn_index == 1 else []
        start = time.perf_counter()
        response = call_foundry_messages_api(
            config=config,
            messages=messages,
            system_prompt=_system_prompt(),
        )
        latency_seconds = round(time.perf_counter() - start, 6)
        assistant_text = extract_assistant_text(response)
        usage = response.get("usage", {})

        parsed = parse_agent_action(assistant_text)
        tool_call_desc = ""
        if parsed is None:
            observation = (
                "Your previous response was not valid JSON. "
                "Return exactly one JSON object following the required schema."
            )
            messages.append({"role": "assistant", "content": assistant_text})
            messages.append({"role": "user", "content": observation})
            turns.append(
                {
                    "turn_index": turn_index,
                    "prompt_text": prompt_text,
                    "retrieved_artifact_ids": turn_retrieved_ids,
                    "injected_section_titles": turn_injected_titles,
                    "tool_calls": [],
                    "assistant_text": assistant_text,
                    "usage": _usage_dict(usage, latency_seconds),
                }
            )
            continue

        action = str(parsed.get("action", "")).strip().lower()
        if action == "finish":
            if test_commands and not tests_passed_in_loop:
                observation = (
                    "OBSERVATION\nCannot finish yet because benchmark tests have not passed. "
                    "Revise the change and run_tests again."
                )
                messages.append({"role": "assistant", "content": assistant_text})
                messages.append({"role": "user", "content": observation})
                turns.append(
                    {
                        "turn_index": turn_index,
                        "prompt_text": prompt_text,
                        "retrieved_artifact_ids": turn_retrieved_ids,
                        "injected_section_titles": turn_injected_titles,
                        "tool_calls": ["finish_blocked"],
                        "assistant_text": assistant_text,
                        "usage": _usage_dict(usage, latency_seconds),
                    }
                )
                continue
            candidate_patch = str(parsed.get("patch") or extract_patch_from_text(assistant_text))
            if candidate_patch.strip():
                active_patch = candidate_patch
                final_patch = active_patch
            elif workspace_has_live_edits:
                final_patch = synthesize_workspace_diff(workspace)
            else:
                final_patch = active_patch
            final_summary = str(parsed.get("message", "")).strip()
            turns.append(
                {
                    "turn_index": turn_index,
                    "prompt_text": prompt_text,
                    "retrieved_artifact_ids": turn_retrieved_ids,
                    "injected_section_titles": turn_injected_titles,
                    "tool_calls": ["finish"],
                    "assistant_text": assistant_text,
                    "usage": _usage_dict(usage, latency_seconds),
                }
            )
            break

        if action == "edit_file":
            tool_call_desc = f"edit_file({parsed.get('path', '')})"
            observation = apply_edit_observation(
                workspace=workspace,
                path=str(parsed.get("path", "")).strip(),
                old_text=str(parsed.get("old_text", "")),
                new_text=str(parsed.get("new_text", "")),
                limit_chars=observation_limit_chars,
                mode=observation_mask_mode,
            )
            workspace_has_live_edits = observation.startswith("OBSERVATION\nEDIT APPLIED")
            if workspace_has_live_edits:
                active_patch = synthesize_workspace_diff(workspace)
                search_turns_without_edit = 0

            messages.append({"role": "assistant", "content": assistant_text})
            messages.append({"role": "user", "content": observation})
            turns.append(
                {
                    "turn_index": turn_index,
                    "prompt_text": prompt_text,
                    "retrieved_artifact_ids": turn_retrieved_ids,
                    "injected_section_titles": turn_injected_titles,
                    "tool_calls": [tool_call_desc],
                    "assistant_text": assistant_text,
                    "usage": _usage_dict(usage, latency_seconds),
                }
            )
            continue

        if action == "run_tests":
            tool_call_desc = "run_tests"
            patch_for_test = str(parsed.get("patch", "")).strip() or active_patch
            if workspace_has_live_edits and not str(parsed.get("patch", "")).strip():
                observation = run_workspace_tests_observation(
                    workspace=workspace,
                    commands=test_commands,
                    limit_chars=observation_limit_chars,
                    mode=observation_mask_mode,
                )
                tests_ran = True
                tests_passed_in_loop = observation.startswith("OBSERVATION\nTESTS PASSED")
            elif not patch_for_test.strip():
                observation = (
                    "OBSERVATION\nNo patch is available to test yet. "
                    "Read more context or provide a patch before calling run_tests."
                )
            else:
                active_patch = patch_for_test
                observation = run_tests_observation(
                    workspace=workspace,
                    patch_text=active_patch,
                    commands=test_commands,
                    limit_chars=observation_limit_chars,
                    mode=observation_mask_mode,
                )
                tests_ran = True
                tests_passed_in_loop = observation.startswith("OBSERVATION\nTESTS PASSED")

            messages.append({"role": "assistant", "content": assistant_text})
            messages.append({"role": "user", "content": observation})
            turns.append(
                {
                    "turn_index": turn_index,
                    "prompt_text": prompt_text,
                    "retrieved_artifact_ids": turn_retrieved_ids,
                    "injected_section_titles": turn_injected_titles,
                    "tool_calls": [tool_call_desc],
                    "assistant_text": assistant_text,
                    "usage": _usage_dict(usage, latency_seconds),
                }
            )
            continue

        if action == "read_file":
            path = str(parsed.get("path", "")).strip()
            if should_block_graph_exploration(
                prepared_context=prepared_context,
                read_counts=read_counts,
                graph_commitment_notified=graph_commitment_notified,
                workspace_has_live_edits=workspace_has_live_edits,
            ):
                observation = build_graph_commitment_observation(
                    primary_regions=graph_primary_regions(prepared_context),
                    workspace_has_live_edits=workspace_has_live_edits,
                )
                messages.append({"role": "assistant", "content": assistant_text})
                messages.append({"role": "user", "content": observation})
                turns.append(
                    {
                        "turn_index": turn_index,
                        "prompt_text": prompt_text,
                        "retrieved_artifact_ids": turn_retrieved_ids,
                        "injected_section_titles": turn_injected_titles,
                        "tool_calls": ["graph_commit_blocked"],
                        "assistant_text": assistant_text,
                        "usage": _usage_dict(usage, latency_seconds),
                    }
                )
                continue
            tool_call_desc = f"read_file({path})"
            observation, artifact = read_file_observation(
                workspace=workspace,
                relative_path=path,
                limit_chars=observation_limit_chars,
                mode=observation_mask_mode,
            )
            read_counts[path] = read_counts.get(path, 0) + 1
            observation = maybe_append_graph_nudge(
                observation=observation,
                prepared_context=prepared_context,
                action=action,
                read_counts=read_counts,
                last_path=path,
                search_turns_without_edit=search_turns_without_edit,
                workspace_has_live_edits=workspace_has_live_edits,
            )
            if graph_commitment_ready(prepared_context, read_counts) and not graph_commitment_notified:
                graph_commitment_notified = True
            if artifact is not None:
                retrieved_artifacts.append(artifact)
                turn_retrieved_ids.append(str(artifact["artifact_id"]))
        elif action == "search":
            query = str(parsed.get("query", "")).strip()
            if should_block_graph_exploration(
                prepared_context=prepared_context,
                read_counts=read_counts,
                graph_commitment_notified=graph_commitment_notified,
                workspace_has_live_edits=workspace_has_live_edits,
            ):
                observation = build_graph_commitment_observation(
                    primary_regions=graph_primary_regions(prepared_context),
                    workspace_has_live_edits=workspace_has_live_edits,
                )
                messages.append({"role": "assistant", "content": assistant_text})
                messages.append({"role": "user", "content": observation})
                turns.append(
                    {
                        "turn_index": turn_index,
                        "prompt_text": prompt_text,
                        "retrieved_artifact_ids": turn_retrieved_ids,
                        "injected_section_titles": turn_injected_titles,
                        "tool_calls": ["graph_commit_blocked"],
                        "assistant_text": assistant_text,
                        "usage": _usage_dict(usage, latency_seconds),
                    }
                )
                continue
            tool_call_desc = f"search({query})"
            observation, artifacts = search_observation(
                workspace=workspace,
                query=query,
                limit_chars=observation_limit_chars,
                mode=observation_mask_mode,
            )
            search_turns_without_edit += 1
            observation = maybe_append_graph_nudge(
                observation=observation,
                prepared_context=prepared_context,
                action=action,
                read_counts=read_counts,
                last_path=None,
                search_turns_without_edit=search_turns_without_edit,
                workspace_has_live_edits=workspace_has_live_edits,
            )
            if graph_commitment_ready(prepared_context, read_counts) and not graph_commitment_notified:
                graph_commitment_notified = True
            retrieved_artifacts.extend(artifacts)
            turn_retrieved_ids.extend(str(item["artifact_id"]) for item in artifacts)
        else:
            observation = (
                "Unsupported action. Use one of: search, read_file, finish. "
                "Return valid JSON only."
            )

        messages.append({"role": "assistant", "content": assistant_text})
        messages.append({"role": "user", "content": observation})
        turns.append(
            {
                "turn_index": turn_index,
                "prompt_text": prompt_text,
                "retrieved_artifact_ids": turn_retrieved_ids,
                "injected_section_titles": turn_injected_titles,
                "tool_calls": [tool_call_desc] if tool_call_desc else [],
                "assistant_text": assistant_text,
                "usage": _usage_dict(usage, latency_seconds),
            }
        )

    return {
        "assistant_text": final_summary,
        "patch_text": final_patch,
        "retrieved_artifacts": retrieved_artifacts,
        "turns": turns,
        "metadata": {
            "runner": "claude_foundry",
            "endpoint_url": config.endpoint_url,
            "model_name": config.model_name,
            "max_turns": max_turns,
            "observation_limit_chars": observation_limit_chars,
            "observation_mask_mode": str(observation_mask_mode),
            "tests_ran_in_loop": tests_ran,
            "tests_passed_in_loop": tests_passed_in_loop,
            "workspace_edits_used": workspace_has_live_edits,
        },
    }


def call_foundry_messages_api(
    config: FoundryConfig,
    messages: list[dict[str, Any]],
    system_prompt: str,
) -> dict[str, Any]:
    payload = {
        "model": config.model_name,
        "max_tokens": config.max_output_tokens,
        "system": system_prompt,
        "messages": messages,
    }
    raw = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url=config.endpoint_url,
        data=raw,
        method="POST",
        headers={
            "content-type": "application/json",
            "x-api-key": config.api_key,
            "anthropic-version": config.anthropic_version,
        },
    )
    last_error: RuntimeError | None = None
    for attempt in range(1, config.max_retries + 1):
        try:
            with urllib.request.urlopen(
                request,
                timeout=config.request_timeout_seconds,
            ) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            if exc.code == 429 and attempt < config.max_retries:
                wait_seconds = rate_limit_wait_seconds(
                    body=body,
                    headers=exc.headers,
                )
                time.sleep(wait_seconds)
                continue
            last_error = RuntimeError(
                f"Foundry request failed with HTTP {exc.code}: {body[:800]}"
            )
            break
        except urllib.error.URLError as exc:
            if attempt < config.max_retries:
                time.sleep(DEFAULT_RETRY_SLEEP_SECONDS)
                continue
            last_error = RuntimeError(f"Foundry request failed: {exc.reason}")
            break

    if last_error is not None:
        raise last_error
    raise RuntimeError("Foundry request failed without a captured error.")


def rate_limit_wait_seconds(
    body: str,
    headers: Any,
) -> int:
    retry_after = None
    if headers is not None:
        retry_after = headers.get("Retry-After")
    if retry_after:
        try:
            return max(DEFAULT_RETRY_SLEEP_SECONDS, int(retry_after))
        except ValueError:
            pass

    match = re.search(r"Please wait (\d+) seconds before retr", body)
    if match:
        return max(DEFAULT_RETRY_SLEEP_SECONDS, int(match.group(1)))
    return DEFAULT_RETRY_SLEEP_SECONDS


def normalize_foundry_base_url(raw_url: str) -> str:
    text = normalize_shell_text(raw_url)
    https_match = re.search(r'https://[^\s"\']+', text)
    candidate = https_match.group(0) if https_match else text
    candidate = candidate.rstrip("/")

    if candidate.endswith("/messages"):
        return candidate
    if candidate.endswith("/anthropic/v1"):
        return candidate + "/messages"
    if "/anthropic/v1/" in candidate:
        return candidate
    if candidate.endswith(".services.ai.azure.com"):
        return candidate + "/anthropic/v1/messages"
    if ".services.ai.azure.com/" in candidate and "/anthropic/" not in candidate:
        return candidate + "/anthropic/v1/messages"
    return candidate


def resolve_foundry_model_name(requested_model: str) -> str:
    requested = normalize_shell_text(requested_model).lower()
    if requested in {"sonnet", "claude-sonnet", "default", ""}:
        return normalize_shell_text(
            os.environ.get("ANTHROPIC_DEFAULT_SONNET_MODEL", "claude-sonnet-4-5")
        )
    if requested in {"opus", "claude-opus"}:
        return normalize_shell_text(
            os.environ.get("ANTHROPIC_DEFAULT_OPUS_MODEL", "claude-opus-4-5")
        )
    return normalize_shell_text(requested_model)


def normalize_shell_text(value: str) -> str:
    translation = str.maketrans(
        {
            "\u201c": '"',
            "\u201d": '"',
            "\u2018": "'",
            "\u2019": "'",
        }
    )
    return value.translate(translation).strip().strip('"').strip("'")


def extract_assistant_text(response: dict[str, Any]) -> str:
    content = response.get("content", [])
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "\n".join(part for part in parts if part).strip()
    if isinstance(content, str):
        return content.strip()
    return ""


def parse_agent_action(text: str) -> dict[str, Any] | None:
    cleaned = strip_code_fences(text).strip()
    try:
        payload = json.loads(cleaned)
        return payload if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        brace_match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if brace_match:
            try:
                payload = json.loads(brace_match.group(0))
                return payload if isinstance(payload, dict) else None
            except json.JSONDecodeError:
                return None
        return None


def strip_code_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```") and stripped.endswith("```"):
        lines = stripped.splitlines()
        if len(lines) >= 3:
            return "\n".join(lines[1:-1])
    return stripped


def extract_patch_from_text(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("diff --git"):
        return stripped

    fence_match = re.search(r"```(?:diff|patch)?\n(.*?)```", text, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()

    tag_match = re.search(r"<patch>(.*?)</patch>", text, flags=re.DOTALL | re.IGNORECASE)
    if tag_match:
        return tag_match.group(1).strip()

    diff_match = re.search(r"(diff --git .*?$)", text, flags=re.DOTALL | re.MULTILINE)
    if diff_match:
        return diff_match.group(1).strip()
    return ""


def extract_runner_test_commands(task: dict[str, Any]) -> list[str]:
    metadata = task.get("metadata", {})
    for key in ("test_commands", "evaluation_commands", "commands"):
        value = metadata.get(key)
        if isinstance(value, list):
            commands = [str(item) for item in value if str(item).strip()]
            if commands:
                return commands
    for key in ("test_command", "evaluation_command", "command"):
        value = metadata.get(key)
        if isinstance(value, str) and value.strip():
            return [value]
    test_patch = metadata.get("test_patch") or task.get("test_patch")
    if test_patch:
        from repo_graph_pack.benchmarks.manifests import derive_test_commands_from_test_patch

        return derive_test_commands_from_test_patch(test_patch)
    return []


def context_section_titles(prepared_context: dict[str, Any]) -> list[str]:
    titles: list[str] = []
    for section in prepared_context.get("sections", []):
        title = str(section.get("title", "")).strip()
        if title:
            titles.append(title)
    return titles


def run_tests_observation(
    workspace: Path,
    patch_text: str,
    commands: list[str],
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> str:
    if not commands:
        return "OBSERVATION\nNo benchmark test commands are available for this task."

    apply_result = apply_patch_safely(workspace=workspace, patch_text=patch_text)
    if not apply_result["applied"]:
        body = "OBSERVATION\nPATCH APPLY FAILED\n" + apply_result["message"]
        return maybe_mask_observation(body, limit_chars, mode)

    executions = run_shell_commands_local(commands=commands, cwd=workspace)
    success = all(item["returncode"] == 0 for item in executions)
    status = "TESTS PASSED" if success else "TESTS FAILED"

    lines = [f"OBSERVATION\n{status}"]
    for item in executions:
        lines.append(f"COMMAND: {item['command']}")
        lines.append(f"RETURN CODE: {item['returncode']}")
        if item["stdout"].strip():
            lines.append("STDOUT:")
            lines.append(item["stdout"][:DEFAULT_TOOL_OUTPUT_LIMIT])
        if item["stderr"].strip():
            lines.append("STDERR:")
            lines.append(item["stderr"][:DEFAULT_TOOL_OUTPUT_LIMIT])
    return maybe_mask_observation("\n".join(lines), limit_chars, mode)


def run_workspace_tests_observation(
    workspace: Path,
    commands: list[str],
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> str:
    if not commands:
        return "OBSERVATION\nNo benchmark test commands are available for this task."
    executions = run_shell_commands_local(commands=commands, cwd=workspace)
    success = all(item["returncode"] == 0 for item in executions)
    status = "TESTS PASSED" if success else "TESTS FAILED"
    lines = [f"OBSERVATION\n{status}"]
    for item in executions:
        lines.append(f"COMMAND: {item['command']}")
        lines.append(f"RETURN CODE: {item['returncode']}")
        if item["stdout"].strip():
            lines.append("STDOUT:")
            lines.append(item["stdout"][:DEFAULT_TOOL_OUTPUT_LIMIT])
        if item["stderr"].strip():
            lines.append("STDERR:")
            lines.append(item["stderr"][:DEFAULT_TOOL_OUTPUT_LIMIT])
    return maybe_mask_observation("\n".join(lines), limit_chars, mode)


def read_file_observation(
    workspace: Path,
    relative_path: str,
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> tuple[str, dict[str, Any] | None]:
    target = safe_workspace_path(workspace, relative_path)
    if target is None or not target.exists() or not target.is_file():
        return f"OBSERVATION\nFile not found: {relative_path}", None

    content = target.read_text(encoding="utf-8", errors="replace")
    clipped = content[:DEFAULT_READ_CHAR_LIMIT]
    displayed = clipped
    if limit_chars is not None:
        displayed = mask_observation_text(clipped, limit_chars, mode).text

    rel = str(target.relative_to(workspace))
    line_count = max(1, clipped.count("\n") + 1)
    artifact = {
        "artifact_id": f"read:{rel}",
        "kind": "file",
        "file_path": rel,
        "score": 1.0,
        "rationale": "explicit file read by agent",
        "span": {
            "file_path": rel,
            "start_line": 1,
            "end_line": line_count,
            "content": "",
        },
        "metadata": {"tool": "read_file"},
    }
    observation = f"OBSERVATION\nFILE: {rel}\nCONTENT\n{displayed}"
    return observation, artifact


def search_observation(
    workspace: Path,
    query: str,
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> tuple[str, list[dict[str, Any]]]:
    if not query:
        return "OBSERVATION\nEmpty search query.", []

    if _has_command("rg"):
        command = [
            "rg",
            "-n",
            "-S",
            "--max-count",
            str(DEFAULT_SEARCH_HIT_LIMIT),
            "--hidden",
            "--glob",
            "!.git",
            "--glob",
            "!.artifacts",
            query,
            ".",
        ]
    else:
        command = ["grep", "-RIn", query, "."]

    result = subprocess.run(
        command,
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    output = result.stdout if result.returncode in (0, 1) else result.stderr
    output = output[:DEFAULT_READ_CHAR_LIMIT]
    displayed = output
    if limit_chars is not None:
        displayed = mask_observation_text(output, limit_chars, mode).text

    artifacts: list[dict[str, Any]] = []
    for line in output.splitlines()[:DEFAULT_SEARCH_HIT_LIMIT]:
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        file_path, line_no, snippet = parts
        try:
            start_line = int(line_no)
        except ValueError:
            continue
        artifacts.append(
            {
                "artifact_id": f"search:{file_path}:{start_line}",
                "kind": "snippet",
                "file_path": file_path,
                "score": 1.0,
                "rationale": f"search hit for query '{query}'",
                "span": {
                    "file_path": file_path,
                    "start_line": start_line,
                    "end_line": start_line,
                    "content": snippet,
                },
                "metadata": {"tool": "search", "query": query},
            }
        )

    observation = f"OBSERVATION\nSEARCH QUERY: {query}\nRESULTS\n{displayed}"
    return observation, artifacts


def apply_patch_safely(workspace: Path, patch_text: str) -> dict[str, Any]:
    normalized = normalize_patch_text_local(patch_text)
    if not normalized.strip():
        return {"applied": False, "message": "Empty patch text."}

    patch_path = workspace / ".repo_graph_pack_runner.patch"
    patch_path.write_text(normalized, encoding="utf-8")
    check = subprocess.run(
        ["git", "apply", "--check", "--whitespace=nowarn", str(patch_path)],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    if check.returncode != 0:
        return {
            "applied": False,
            "message": compact_text(check.stderr or check.stdout),
        }
    apply_result = subprocess.run(
        ["git", "apply", "--whitespace=nowarn", str(patch_path)],
        cwd=str(workspace),
        capture_output=True,
        text=True,
        check=False,
    )
    if apply_result.returncode != 0:
        return {
            "applied": False,
            "message": compact_text(apply_result.stderr or apply_result.stdout),
        }
    return {"applied": True, "message": "Patch applied successfully."}


def run_shell_commands_local(commands: list[str], cwd: Path) -> list[dict[str, Any]]:
    use_docker = should_use_docker_tests()
    env_python = (
        ensure_python_test_env(cwd)
        if (not use_docker and any(needs_pytest_env(cmd) for cmd in commands))
        else None
    )
    normalized_commands = [
        normalize_test_command(
            command,
            env_python=env_python,
            workspace=cwd,
            docker_mode=use_docker,
        )
        for command in commands
    ]
    raw_results = (
        run_shell_commands_docker(commands=normalized_commands, cwd=cwd)
        if use_docker
        else run_shell_commands_host(commands=normalized_commands, cwd=cwd, timeout_seconds=DEFAULT_ENV_BOOTSTRAP_TIMEOUT_SECONDS)
    )
    return [
        {
            "command": result.command,
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr,
        }
        for result in raw_results
    ]


def normalize_test_command(
    command: str,
    env_python: str | None = None,
    workspace: Path | None = None,
    docker_mode: bool = False,
) -> str:
    normalized = command.strip()
    if needs_pytest_env(command):
        try:
            tokens = shlex.split(normalized)
        except ValueError:
            # Some benchmark-derived commands contain malformed quoting inside
            # human-readable test labels. Fall back to whitespace tokenization
            # so the backend can still attempt execution and surface the real
            # failure mode.
            tokens = normalized.split()
        env_tokens: list[str] = []
        while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=.*$", tokens[0]):
            env_tokens.append(tokens.pop(0))

        args: list[str]
        if len(tokens) >= 3 and tokens[0] in {"python3", "python"} and tokens[1] == "-m" and tokens[2] == "pytest":
            args = tokens[3:]
        elif tokens and tokens[0] == "pytest":
            args = tokens[1:]
        else:
            args = tokens

        python_exec = "python" if docker_mode and env_python is None else (env_python or sys.executable)
        runtests_command = (
            maybe_rewrite_to_repo_runtests(
                workspace=workspace,
                python_exec=python_exec,
                args=args,
            )
            if workspace is not None
            else None
        )
        if runtests_command is not None:
            normalized = " ".join(shlex.quote(token) for token in [*env_tokens, *runtests_command])
        else:
            pytest_tokens = [python_exec, "-m", "pytest", *args]
            normalized = " ".join(shlex.quote(token) for token in [*env_tokens, *pytest_tokens])
    if workspace is not None:
        prefix = build_workspace_pythonpath(workspace, docker_mode=docker_mode)
        normalized = f"PYTHONPATH={shlex.quote(prefix)} {normalized}"
    return normalized


def maybe_rewrite_to_repo_runtests(
    workspace: Path,
    python_exec: str,
    args: list[str],
) -> list[str] | None:
    runtests = workspace / "tests" / "runtests.py"
    if not runtests.exists():
        return None
    if not args:
        return None

    labels: list[str] = []
    for arg in args:
        if arg.startswith("-"):
            return None
        target = arg.split("::", 1)[0]
        path = Path(target)
        if not path.parts or path.parts[0] != "tests":
            return None
        parts = list(path.parts[1:])
        if not parts:
            return None
        if parts[-1].endswith(".py"):
            stem = Path(parts[-1]).stem
            if stem == "tests":
                label_parts = parts[:-1]
            else:
                label_parts = [*parts[:-1], stem]
        else:
            label_parts = parts
        if not label_parts:
            return None
        label = ".".join(label_parts)
        if label not in labels:
            labels.append(label)

    return [python_exec, "tests/runtests.py", *labels]


def needs_pytest_env(command: str) -> bool:
    lowered = command.strip().lower()
    return (
        lowered.startswith("python3 -m pytest")
        or lowered.startswith("python -m pytest")
        or lowered.startswith("pytest ")
    )


def ensure_python_test_env(workspace: Path) -> str:
    cache_root = Path.home() / ".cache" / "repo_graph_pack" / "python_test_envs"
    cache_root.mkdir(parents=True, exist_ok=True)
    bootstrap_python = choose_test_env_python()
    env_dir = cache_root / python_env_cache_key(workspace, bootstrap_python)
    python_path = env_dir / "bin" / "python"
    if python_path.exists():
        return str(python_path)

    subprocess.run(
        [bootstrap_python, "-m", "venv", str(env_dir)],
        check=True,
        capture_output=True,
        text=True,
        timeout=DEFAULT_ENV_BOOTSTRAP_TIMEOUT_SECONDS,
    )
    pip_path = env_dir / "bin" / "pip"
    install_commands = [
        [str(python_path), "-m", "pip", "install", "--upgrade", "pip"],
        [str(pip_path), "install", "pytest>=8.3"],
    ]

    selected_requirements = detect_requirements_files(workspace)
    for req_file in selected_requirements:
        install_commands.append([str(pip_path), "install", "-r", str(workspace / req_file)])

    dependency_specs = detect_dependency_specs(
        workspace,
        selected_requirement_files=selected_requirements,
    )
    if dependency_specs:
        install_commands.append([str(pip_path), "install", *dependency_specs])

    # Re-upgrade pytest after project requirements in case the repo pins an
    # older version that is incompatible with the current Python runtime.
    install_commands.append([str(pip_path), "install", "--upgrade", "pytest>=8.3"])

    for command in install_commands:
        subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=DEFAULT_ENV_BOOTSTRAP_TIMEOUT_SECONDS,
        )
    return str(python_path)


def python_env_cache_key(workspace: Path, bootstrap_python: str) -> str:
    repo_name = workspace.name
    head = current_workspace_head(workspace)
    digest = sha1(str(workspace).encode("utf-8")).hexdigest()[:8]
    version = python_interpreter_version(bootstrap_python).replace(".", "")
    py_name = Path(bootstrap_python).name
    return f"{repo_name}-{head[:12]}-{py_name}{version}-{digest}-{DEFAULT_ENV_LAYOUT_VERSION}"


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


def choose_test_env_python() -> str:
    override = os.environ.get("RGP_TEST_ENV_PYTHON")
    candidates: list[str] = []
    if override:
        candidates.append(override)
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
    resolved = shutil.which(candidate)
    return resolved


def python_interpreter_version(python_exec: str) -> str:
    try:
        result = subprocess.run(
            [python_exec, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}')"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return "unknown"
    if result.returncode == 0:
        return result.stdout.strip()
    return "unknown"




def maybe_mask_observation(
    text: str,
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> str:
    if limit_chars is None:
        return text
    return mask_observation_text(text, limit_chars, mode).text


def normalize_patch_text_local(patch_text: str) -> str:
    return normalize_unified_diff(patch_text)


def compact_text(text: str, limit: int = DEFAULT_TOOL_OUTPUT_LIMIT) -> str:
    compact = " ".join(text.split())
    return compact[:limit]


def apply_edit_observation(
    workspace: Path,
    path: str,
    old_text: str,
    new_text: str,
    limit_chars: int | None,
    mode: ObservationMaskMode,
) -> str:
    if not path:
        return "OBSERVATION\nEDIT FAILED\nPath is required."
    if not old_text:
        return "OBSERVATION\nEDIT FAILED\nold_text is required for exact replacement."
    result = apply_exact_edit(
        workspace=workspace,
        relative_path=path,
        old_text=old_text,
        new_text=new_text,
    )
    if not result["applied"]:
        return maybe_mask_observation(
            "OBSERVATION\nEDIT FAILED\n" + str(result["message"]),
            limit_chars,
            mode,
        )
    diff_preview = synthesize_workspace_diff(workspace)[:DEFAULT_TOOL_OUTPUT_LIMIT]
    body = (
        "OBSERVATION\nEDIT APPLIED\n"
        f"{result['message']}\n"
        "CURRENT DIFF PREVIEW\n"
        f"{diff_preview}"
    )
    return maybe_mask_observation(body, limit_chars, mode)


def safe_workspace_path(workspace: Path, relative_path: str) -> Path | None:
    return safe_workspace_file(workspace, relative_path)


def _has_command(name: str) -> bool:
    return subprocess.run(
        ["/bin/sh", "-lc", f"command -v {name} >/dev/null 2>&1"],
        check=False,
    ).returncode == 0


def _build_initial_user_prompt(
    task: dict[str, Any],
    prepared_context: dict[str, Any],
    workspace: Path,
    test_commands: list[str],
) -> str:
    injected_text = str(prepared_context.get("injected_text", "")).strip()
    test_block = "\n".join(f"- {command}" for command in test_commands) if test_commands else "(none)"
    graph_guidance = ""
    metadata = prepared_context.get("metadata", {}) if isinstance(prepared_context, dict) else {}
    if isinstance(metadata, dict) and metadata.get("retriever") == "graph_pack":
        primary_files = metadata.get("graph_primary_files") or []
        primary_regions = metadata.get("graph_primary_regions") or []
        primary_block = "\n".join(f"- {item}" for item in primary_files) if primary_files else "(none)"
        region_block = "\n".join(
            f"- {item.get('file_path')}:{item.get('start_line')}-{item.get('end_line')} ({item.get('focus')})"
            for item in primary_regions[:3]
            if isinstance(item, dict)
        ) or "(none)"
        graph_guidance = (
            "Graph-guided guidance:\n"
            "Start with the likely change regions and primary source files from the injected context before broad search.\n"
            "Prefer editing within that source cluster first unless test feedback points elsewhere.\n"
            "Avoid spending turns rereading the same source file or reading test files unless they clarify a failing assertion or output mismatch.\n"
            "Primary source files:\n"
            f"{primary_block}\n\n"
            "Primary likely change regions:\n"
            f"{region_block}\n\n"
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
        f"{graph_guidance}"
        "Return exactly one JSON object per turn.\n"
        "Allowed actions:\n"
        '1. {"action":"search","query":"...","message":"short reason"}\n'
        '2. {"action":"read_file","path":"relative/path.py","message":"short reason"}\n'
        '3. {"action":"edit_file","path":"relative/path.py","old_text":"exact old snippet","new_text":"replacement snippet","message":"short reason"}\n'
        '4. {"action":"run_tests","patch":"optional unified git diff","message":"short reason"}\n'
        '5. {"action":"finish","patch":"optional unified git diff","message":"short summary"}\n'
        "If you already have enough information, finish with a unified git diff.\n"
        "Prefer edit_file over hand-written diffs when possible. The harness will synthesize the final diff from successful file edits.\n"
        "If you think the patch is ready, prefer run_tests before finish.\n"
        "Do not output markdown, prose outside JSON, or code fences unless they are inside JSON strings.\n"
    )


def maybe_append_graph_nudge(
    observation: str,
    prepared_context: dict[str, Any],
    action: str,
    read_counts: dict[str, int],
    last_path: str | None,
    search_turns_without_edit: int,
    workspace_has_live_edits: bool,
) -> str:
    if workspace_has_live_edits:
        return observation
    metadata = prepared_context.get("metadata", {}) if isinstance(prepared_context, dict) else {}
    if not isinstance(metadata, dict) or metadata.get("retriever") != "graph_pack":
        return observation

    primary_files = graph_primary_files(prepared_context)
    primary_regions = graph_primary_regions(prepared_context)

    reminder = None
    if action == "read_file" and last_path and read_counts.get(last_path, 0) >= 2 and last_path in primary_files:
        reminder = build_graph_reminder(primary_regions)
    elif action == "search" and search_turns_without_edit >= 4:
        reminder = build_graph_reminder(primary_regions)

    if not reminder:
        return observation
    return observation + "\n\nGRAPH GUIDANCE\n" + reminder


def build_graph_reminder(primary_regions: list[Any]) -> str:
    if not primary_regions:
        return (
            "You already have graph-ranked source files. Prefer a concrete edit in that source cluster "
            "before doing more broad search."
        )
    lines = [
        "You already have likely change regions. Prefer a concrete edit or a test run before more broad search.",
        "Highest-priority regions:",
    ]
    for item in primary_regions[:3]:
        if not isinstance(item, dict):
            continue
        lines.append(
            f"- {item.get('file_path')}:{item.get('start_line')}-{item.get('end_line')} ({item.get('focus')})"
        )
    return "\n".join(lines)


def build_graph_commitment_observation(
    primary_regions: list[Any],
    workspace_has_live_edits: bool,
) -> str:
    if workspace_has_live_edits:
        next_step = "Run `run_tests` now, or revise with `edit_file` if the current edit is clearly wrong."
    else:
        next_step = "Your next action must be `edit_file` in a primary source region."
    return (
        "OBSERVATION\nGRAPH COMMITMENT REQUIRED\n"
        + build_graph_reminder(primary_regions)
        + "\n"
        + next_step
    )


def should_block_graph_exploration(
    prepared_context: dict[str, Any],
    read_counts: dict[str, int],
    graph_commitment_notified: bool,
    workspace_has_live_edits: bool,
) -> bool:
    if workspace_has_live_edits:
        return False
    if not graph_commitment_notified:
        return False
    return graph_commitment_ready(prepared_context, read_counts)


def graph_commitment_ready(
    prepared_context: dict[str, Any],
    read_counts: dict[str, int],
) -> bool:
    primary_files = graph_primary_files(prepared_context)
    if not primary_files:
        return False
    primary_read = any(read_counts.get(path, 0) >= 1 for path in primary_files)
    if not primary_read:
        return False
    test_read = any(is_graph_test_like_path(path) and count >= 1 for path, count in read_counts.items())
    if test_read:
        return True
    return bool(graph_test_regions(prepared_context))


def graph_primary_files(prepared_context: dict[str, Any]) -> list[str]:
    metadata = prepared_context.get("metadata", {}) if isinstance(prepared_context, dict) else {}
    if not isinstance(metadata, dict) or metadata.get("retriever") != "graph_pack":
        return []
    return list(metadata.get("graph_primary_files") or [])


def graph_primary_regions(prepared_context: dict[str, Any]) -> list[Any]:
    metadata = prepared_context.get("metadata", {}) if isinstance(prepared_context, dict) else {}
    if not isinstance(metadata, dict) or metadata.get("retriever") != "graph_pack":
        return []
    return list(metadata.get("graph_primary_regions") or [])


def graph_test_regions(prepared_context: dict[str, Any]) -> list[Any]:
    metadata = prepared_context.get("metadata", {}) if isinstance(prepared_context, dict) else {}
    if not isinstance(metadata, dict) or metadata.get("retriever") != "graph_pack":
        return []
    return list(metadata.get("graph_test_regions") or [])


def is_graph_test_like_path(path: str) -> bool:
    lowered = path.lower()
    name = lowered.rsplit("/", 1)[-1]
    return (
        lowered.startswith("tests/")
        or lowered.startswith("test/")
        or "/tests/" in lowered
        or name.startswith("test_")
        or name.endswith("_test.py")
        or name.endswith("_tests.py")
    )


def _system_prompt() -> str:
    return (
        "You are a careful repository patching agent. "
        "Work iteratively, search or read only what you need, "
        "prefer exact file edits over raw hand-written unified diffs, "
        "test your patch when test commands are available, "
        "and finish by returning a unified git diff in the JSON 'patch' field. "
        "Always output exactly one JSON object."
    )


def _flatten_messages(messages: list[dict[str, Any]]) -> str:
    rendered: list[str] = []
    for item in messages:
        rendered.append(f"{item.get('role', 'user').upper()}:\n{item.get('content', '')}")
    return "\n\n".join(rendered)


def _usage_dict(usage: dict[str, Any], latency_seconds: float) -> dict[str, float | int]:
    return {
        "input_tokens": int(usage.get("input_tokens", 0)),
        "output_tokens": int(usage.get("output_tokens", 0)),
        "cached_input_tokens": int(
            usage.get("cache_read_input_tokens", usage.get("cached_input_tokens", 0))
        ),
        "cost_usd": 0.0,
        "latency_seconds": latency_seconds,
    }


def _read_json_env(name: str) -> dict[str, Any]:
    path = os.environ.get(name)
    if not path:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _optional_int_env(name: str) -> int | None:
    value = os.environ.get(name)
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        return None


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        payload = {
            "assistant_text": "",
            "patch_text": "",
            "turns": [],
            "metadata": {"runner": "claude_foundry", "fatal_error": str(exc)},
        }
        output_path = os.environ.get("RGP_OUTPUT_PATH")
        if output_path:
            Path(output_path).write_text(
                json.dumps(payload, ensure_ascii=True, indent=2),
                encoding="utf-8",
            )
        raise

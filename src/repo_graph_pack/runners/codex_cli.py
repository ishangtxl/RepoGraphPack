from __future__ import annotations

import json
import os
import shutil
import subprocess
import uuid
from pathlib import Path
from typing import Any

from repo_graph_pack.patch_utils import synthesize_workspace_diff
from repo_graph_pack.runners.claude_foundry import extract_runner_test_commands


DEFAULT_CODEX_TIMEOUT_SECONDS = 3_600
DEFAULT_CODEX_MODEL_CATALOG = "/app/model-catalogs/gpt-5.5-400k.json"
DEFAULT_AZURE_OPENAI_BASE_URL = (
    "https://amuly-mh65e9uu-eastus2.cognitiveservices.azure.com/openai/v1"
)


def load_json_file(path: str) -> dict[str, Any]:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_contract_payload() -> dict[str, Any]:
    required = [
        "RGP_TASK_PATH",
        "RGP_CONTEXT_JSON_PATH",
        "RGP_CONTEXT_TEXT_PATH",
        "RGP_RUN_CONFIG_PATH",
        "RGP_WORKSPACE",
        "RGP_OUTPUT_PATH",
    ]
    missing = [name for name in required if not os.environ.get(name)]
    if missing:
        raise RuntimeError(
            f"Missing required RGP environment variables: {', '.join(missing)}"
        )

    return {
        "task": load_json_file(os.environ["RGP_TASK_PATH"]),
        "context": load_json_file(os.environ["RGP_CONTEXT_JSON_PATH"]),
        "context_text": Path(os.environ["RGP_CONTEXT_TEXT_PATH"]).read_text(
            encoding="utf-8"
        ),
        "run_config": load_json_file(os.environ["RGP_RUN_CONFIG_PATH"]),
        "workspace": os.environ["RGP_WORKSPACE"],
        "output_path": os.environ["RGP_OUTPUT_PATH"],
    }


def azure_openai_base_url() -> str:
    explicit = os.environ.get("AZURE_OPENAI_BASE_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    endpoint = os.environ.get("AZURE_OPENAI_ENDPOINT", "").strip()
    if endpoint:
        return endpoint.rstrip("/").removesuffix("/openai/v1") + "/openai/v1"
    return DEFAULT_AZURE_OPENAI_BASE_URL


def render_codex_config(
    model_name: str,
    model_catalog_json: str,
    approval_policy: str,
) -> str:
    return f'''model = "{model_name}"
model_provider = "azure"
model_catalog_json = "{model_catalog_json}"
approval_policy = "{approval_policy}"
model_reasoning_effort = "low"
model_context_window = 400000
model_auto_compact_token_limit = 360000
service_tier = "fast"
personality = "pragmatic"

[model_providers.azure]
name = "AzureOpenAI"
base_url = "{azure_openai_base_url()}"
env_key = "AZURE_OPENAI_API_KEY"
wire_api = "responses"
'''


def build_codex_command(
    codex_bin: str,
    workspace: Path,
    model_name: str,
    output_last_message: Path,
) -> list[str]:
    command = [
        codex_bin,
        "exec",
        "--json",
        "--model",
        model_name,
        "--cd",
        str(workspace),
        "--output-last-message",
        str(output_last_message),
    ]
    if os.environ.get("RGP_CODEX_BYPASS_APPROVALS", "").lower() == "true":
        command.append("--dangerously-bypass-approvals-and-sandbox")
        return command
    if codex_bool_env("RGP_CODEX_FULL_AUTO", default=True):
        command.append("--full-auto")
        return command
    sandbox = os.environ.get("RGP_CODEX_SANDBOX", "").strip()
    if sandbox:
        command.extend(["--sandbox", sandbox])
    return command


def build_output_payload(
    task: dict[str, Any],
    run_config: dict[str, Any],
    prompt_text: str,
    assistant_text: str,
    patch_text: str,
    events: list[dict[str, Any]],
    process_returncode: int,
    stderr: str,
) -> dict[str, Any]:
    condition = str(run_config.get("condition", "unknown"))
    model_name = str(run_config.get("model_name", "unknown"))
    benchmark_name = str(task.get("benchmark_name", "unknown"))
    task_id = str(task.get("task_id", "unknown"))
    patch_nonempty = bool(patch_text.strip())
    return {
        "run_id": uuid.uuid4().hex,
        "task_id": task_id,
        "benchmark_name": benchmark_name,
        "condition_name": condition,
        "model_name": model_name,
        "assistant_text": assistant_text,
        "patch_text": patch_text,
        "patch_applied": False,
        "retrieved_artifacts": [],
        "turns": [
            {
                "turn_index": 1,
                "prompt_text": prompt_text,
                "assistant_text": assistant_text,
                "tool_calls": codex_tool_calls_from_events(events),
                "usage": codex_usage_from_events(events),
            }
        ],
        "metadata": {
            "runner": "codex_cli",
            "workspace_diff_already_applied": patch_nonempty,
            "patch_nonempty": patch_nonempty,
            "codex_event_count": len(events),
            "codex_full_auto": codex_bool_env("RGP_CODEX_FULL_AUTO", default=True),
            "codex_bypass_approvals": os.environ.get(
                "RGP_CODEX_BYPASS_APPROVALS", ""
            ).lower()
            == "true",
            "codex_sandbox": os.environ.get("RGP_CODEX_SANDBOX", ""),
            "codex_approval_policy": os.environ.get(
                "RGP_CODEX_APPROVAL_POLICY", "never"
            ),
            "subprocess_returncode": process_returncode,
            "stderr_tail": stderr[-1_000:],
        },
    }


def codex_bool_env(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None or not value.strip():
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def codex_usage_from_events(events: list[dict[str, Any]]) -> dict[str, int | float]:
    usage: dict[str, int | float] = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_input_tokens": 0,
        "cost_usd": 0.0,
        "latency_seconds": 0.0,
    }
    for event in events:
        payload = event.get("usage") or event.get("token_usage") or {}
        if not isinstance(payload, dict):
            continue
        usage["input_tokens"] = int(
            payload.get("input_tokens")
            or payload.get("prompt_tokens")
            or usage["input_tokens"]
        )
        usage["output_tokens"] = int(
            payload.get("output_tokens")
            or payload.get("completion_tokens")
            or usage["output_tokens"]
        )
        usage["cached_input_tokens"] = int(
            payload.get("cached_input_tokens") or usage["cached_input_tokens"]
        )
    return usage


def codex_tool_calls_from_events(events: list[dict[str, Any]]) -> list[str]:
    calls: list[str] = []
    for event in events:
        event_type = str(event.get("type", ""))
        tool_name = event.get("tool_name") or event.get("name")
        if tool_name:
            calls.append(f"{event_type}:{tool_name}")
    return calls


def resolve_codex_binary() -> str:
    override = os.environ.get("RGP_CODEX_BIN", "").strip()
    if override:
        return override
    found = shutil.which("codex")
    if found:
        return found
    raise RuntimeError("Codex CLI binary not found. Set RGP_CODEX_BIN or install codex.")


def build_repair_prompt(task: dict[str, Any], context_text: str, workspace: Path) -> str:
    test_commands = extract_runner_test_commands(task)
    command_text = "\n".join(f"- {command}" for command in test_commands)
    test_env_python = os.environ.get("RGP_TEST_ENV_PYTHON_PATH", "").strip()
    test_env_block = (
        f"Prepared Python test environment: {test_env_python}\n"
        "When running pytest, prefer the prepared Python executable so old-repo "
        "dependencies do not mask benchmark results.\n\n"
        if test_env_python
        else ""
    )
    return (
        "Repository patch task.\n\n"
        f"Workspace root: {workspace}\n\n"
        "Task:\n"
        f"{task.get('problem_statement', '')}\n\n"
        "Injected context:\n"
        f"{context_text if context_text.strip() else '(none)'}\n\n"
        "Benchmark test commands:\n"
        f"{command_text if command_text else '(none)'}\n\n"
        f"{test_env_block}"
        "Important instructions:\n"
        "- Modify files directly in the workspace.\n"
        "- Prefer targeted inspection and edits.\n"
        "- Run benchmark tests when practical.\n"
        "- Your work only counts if it leaves a non-empty git diff.\n"
        "- Do not edit benchmark test-patch files unless they are normal source files for this task.\n"
        "- End with a short plain-text summary only.\n"
    )


def parse_codex_json_events(stdout: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in stdout.splitlines():
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            event = {"type": "raw", "text": line}
        if isinstance(event, dict):
            events.append(event)
    return events


def prepare_codex_home(root: Path, model_name: str) -> Path:
    codex_home = root / ".codex-benchmark"
    codex_home.mkdir(parents=True, exist_ok=True)
    model_catalog = os.environ.get(
        "RGP_CODEX_MODEL_CATALOG_JSON",
        DEFAULT_CODEX_MODEL_CATALOG,
    )
    approval_policy = os.environ.get("RGP_CODEX_APPROVAL_POLICY", "never")
    (codex_home / "config.toml").write_text(
        render_codex_config(
            model_name=model_name,
            model_catalog_json=model_catalog,
            approval_policy=approval_policy,
        ),
        encoding="utf-8",
    )
    return codex_home


def run_contract() -> dict[str, Any]:
    payload = load_contract_payload()
    workspace = Path(payload["workspace"]).resolve()
    model_name = str(payload["run_config"].get("model_name", "gpt-5.5"))
    codex_home = prepare_codex_home(workspace, model_name=model_name)
    output_last_message = workspace / ".artifacts" / "codex_last_message.txt"
    output_last_message.parent.mkdir(parents=True, exist_ok=True)

    prompt = build_repair_prompt(payload["task"], payload["context_text"], workspace)
    command = build_codex_command(
        codex_bin=resolve_codex_binary(),
        workspace=workspace,
        model_name=model_name,
        output_last_message=output_last_message,
    )
    env = os.environ.copy()
    env["CODEX_HOME"] = str(codex_home)

    process = subprocess.run(
        command,
        cwd=str(workspace),
        env=env,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=int(os.environ.get("RGP_CODEX_TIMEOUT_SECONDS", str(DEFAULT_CODEX_TIMEOUT_SECONDS))),
        check=False,
    )
    events = parse_codex_json_events(process.stdout)
    patch_text = synthesize_workspace_diff(workspace)
    assistant_text = (
        output_last_message.read_text(encoding="utf-8")
        if output_last_message.exists()
        else assistant_text_from_events(events)
    )
    output = build_output_payload(
        task=payload["task"],
        run_config=payload["run_config"],
        prompt_text=prompt,
        assistant_text=assistant_text,
        patch_text=patch_text,
        events=events,
        process_returncode=process.returncode,
        stderr=process.stderr,
    )
    Path(payload["output_path"]).write_text(
        json.dumps(output, ensure_ascii=True, indent=2),
        encoding="utf-8",
    )
    return output


def assistant_text_from_events(events: list[dict[str, Any]]) -> str:
    chunks: list[str] = []
    for event in events:
        for key in ("message", "text", "result", "last_message"):
            value = event.get(key)
            if isinstance(value, str) and value.strip():
                chunks.append(value.strip())
    return "\n".join(chunks)


def main() -> None:
    run_contract()


if __name__ == "__main__":
    main()

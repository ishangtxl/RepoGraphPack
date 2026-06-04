from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract compact per-task benchmark metrics from telemetry JSONL."
    )
    parser.add_argument("--telemetry", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    rows = extract_compact_metrics(Path(args.telemetry))
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=True) + "\n")
    print(f"Extracted {len(rows)} task metrics to {output_path}")


def extract_compact_metrics(telemetry_path: Path) -> list[dict[str, Any]]:
    if not telemetry_path.exists():
        return []

    context_by_task: dict[str, dict[str, Any]] = {}
    model_by_task: dict[str, dict[str, Any]] = {}
    repair_env_by_task: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []

    with telemetry_path.open(encoding="utf-8") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue

            event_type = record.get("event_type") or record.get("event")
            payload = record.get("payload") or record
            task_id = str(payload.get("task_id") or "")

            if event_type == "context_prepared" and task_id:
                context_by_task[task_id] = {
                    "section_count": payload.get("section_count", 0),
                    "retrieved_artifact_count": payload.get("retrieved_artifact_count", 0),
                    "injected_chars": payload.get("injected_chars", 0),
                    "injected_tokens_est": estimate_tokens(payload.get("injected_chars", 0)),
                }
                continue

            if event_type == "model_run_completed" and task_id:
                model_by_task[task_id] = {
                    "turn_count": payload.get("turn_count", 0),
                    "input_tokens": payload.get("input_tokens", 0),
                    "output_tokens": payload.get("output_tokens", 0),
                    "cached_input_tokens": payload.get("cached_input_tokens", 0),
                    "cost_usd": payload.get("cost_usd", 0),
                    "latency_seconds": payload.get("latency_seconds", 0),
                    "tool_call_count": payload.get("tool_call_count", 0),
                    "tool_counts": payload.get("tool_counts", {}),
                    "patch_nonempty": payload.get("patch_nonempty", False),
                    "patch_chars": payload.get("patch_chars", 0),
                    "diff_guard_failed": payload.get("diff_guard_failed", False),
                    "diff_guard_attempts": payload.get("diff_guard_attempts", 0),
                    "claude_is_error": payload.get("claude_is_error", False),
                    "claude_terminal_reason": payload.get("claude_terminal_reason"),
                    "claude_api_error_status": payload.get("claude_api_error_status"),
                    "claude_num_turns": payload.get("claude_num_turns", 0),
                    "subprocess_returncode": payload.get("subprocess_returncode"),
                    "runner_stderr_tail": payload.get("runner_stderr_tail", ""),
                    "runner_stdout_tail": payload.get("runner_stdout_tail", ""),
                }
                continue

            if event_type == "repair_env_prepared" and task_id:
                repair_env_by_task[task_id] = {
                    "repair_env_attempted": payload.get("attempted", False),
                    "repair_env_success": payload.get("success", False),
                    "repair_env_python_path": payload.get("python_path", ""),
                    "repair_env_message": payload.get("message", ""),
                    "repair_env_command_count": payload.get("command_count", 0),
                    "repair_env_failed_command": payload.get("failed_command", ""),
                    "repair_env_stdout_tail": payload.get("stdout_tail", ""),
                    "repair_env_stderr_tail": payload.get("stderr_tail", ""),
                }
                continue

            if event_type == "task_evaluated" and task_id:
                metrics = payload.get("metrics", {})
                stdout_tail = payload.get("first_failed_test_stdout_tail", "")
                stderr_tail = payload.get("first_failed_test_stderr_tail", "")
                failure_summary = payload.get("first_failed_test_summary", "")
                if is_generic_failure_summary(failure_summary):
                    failure_summary = summarize_failure_text(str(stderr_tail), str(stdout_tail))

                row = {
                    "task_id": task_id,
                    "file_f1": metrics.get("file_context_f1", 0),
                    "line_f1": metrics.get("line_context_f1", 0),
                    "file_precision": metrics.get("file_context_precision", 0),
                    "file_recall": metrics.get("file_context_recall", 0),
                    "line_precision": metrics.get("line_context_precision", 0),
                    "line_recall": metrics.get("line_context_recall", 0),
                    "workspace_setup_failed": payload.get("workspace_setup_failed", False),
                    "resolved": payload.get("resolved", False),
                    "tests_passed": payload.get("tests_passed", False),
                    "patch_applied": payload.get("patch_applied", False),
                    "patch_apply_applied": (payload.get("patch_apply") or {}).get("applied", False),
                    "patch_apply_message": (payload.get("patch_apply") or {}).get("message", ""),
                    "test_command_count": payload.get("test_command_count", 0),
                    "failed_test_command_count": payload.get("failed_test_command_count", 0),
                    "first_failed_test_command": payload.get("first_failed_test_command", ""),
                    "first_failed_test_returncode": payload.get("first_failed_test_returncode", ""),
                    "first_failed_test_summary": failure_summary,
                    "first_failed_test_stdout_tail": stdout_tail,
                    "first_failed_test_stderr_tail": stderr_tail,
                }
                row.update(context_by_task.get(task_id, {}))
                row.update(model_by_task.get(task_id, {}))
                row.update(repair_env_by_task.get(task_id, {}))
                rows.append(row)
                continue

            if event_type == "workspace_setup_failed":
                rows.append(
                    {
                        "task_id": task_id or payload.get("task_id"),
                        "file_f1": 0,
                        "line_f1": 0,
                        "file_precision": 0,
                        "file_recall": 0,
                        "line_precision": 0,
                        "line_recall": 0,
                        "workspace_setup_failed": True,
                        "resolved": False,
                        "tests_passed": False,
                        "patch_nonempty": False,
                        "patch_applied": False,
                        "test_command_count": 0,
                        "failed_test_command_count": 0,
                        "first_failed_test_command": "",
                        "first_failed_test_returncode": "",
                        "first_failed_test_summary": "",
                        "first_failed_test_stdout_tail": "",
                        "first_failed_test_stderr_tail": "",
                        "error_phase": payload.get("phase", ""),
                        "error_message": payload.get("message", ""),
                    }
                )

    return rows


def estimate_tokens(char_count: Any) -> int:
    try:
        value = int(char_count)
    except (TypeError, ValueError):
        return 0
    return max(0, round(value / 4))


def is_generic_failure_summary(value: Any) -> bool:
    text = str(value or "").strip().lower()
    return not text or text.startswith("=") or text.endswith(" error in") or " error in " in text


def summarize_failure_text(stderr_tail: str, stdout_tail: str) -> str:
    text = "\n".join(part for part in [stderr_tail, stdout_tail] if part.strip())
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ""
    for line in reversed(lines):
        if line.startswith("E   ") or line.startswith("E\t"):
            return line[:240]
    for line in reversed(lines):
        upper = line.upper()
        if "FAILED" in upper or "ERROR" in upper or "ASSERT" in upper:
            return line[:240]
    return lines[-1][:240]


if __name__ == "__main__":
    main()

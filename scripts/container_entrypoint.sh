#!/bin/bash
set -e
set -o pipefail

# Required environment variables:
# - AZURE_OPENAI_API_KEY
# - AZURE_OPENAI_ENDPOINT
# - MODEL_NAME
# - MODEL_BACKEND (azure_openai, codex_cli, claude_foundry, or claude_code)
# - BENCHMARK (contextbench or swebench_verified)
# - CONDITION (no_retrieval, bm25_flat, hybrid_flat, graph_pack)
# - CONDITION_LABEL (hybrid_flat, graph_pack_no_call, graph_pack)
# - MANIFEST (path to manifest file)
# - RUN_NAME (unique name for this run)
# - GROUP_ID (container group identifier)
#
# Optional:
# - AZURE_OPENAI_API_VERSION (default: 2024-02-15-preview)
# - MAX_TASKS (default: all)
# - MAX_TURNS (default: runner default)
# - TASK_IDS (comma-separated list of specific task IDs to run)
# - DISABLE_CALL_EXPANSION (set to "true" to disable)
# - DISABLE_LINE_ANCHORING (set to "true" to disable)
# - MAX_INPUT_TOKENS (optional budget override)
# - MAX_INJECTED_FILES (optional retrieval selection override)
# - MAX_SNIPPETS_PER_FILE (optional retrieval selection override)
# - DISABLE_LOCAL_RETRIEVAL_GATE (set to "true" to disable dominant-file gate)
# - GIT_COMMIT (commit hash of the code)
# - MANIFEST_SHA256 (hash of manifest file)
# - UPLOAD_TELEMETRY (default: true)
# - KEEP_ALIVE (set to true for debugging)
# - RGP_CLAUDE_CODE_BIN (optional override for Claude Code binary)

export AZURE_OPENAI_API_VERSION="${AZURE_OPENAI_API_VERSION:-2024-02-15-preview}"
export CONDITION="${CONDITION:-graph_pack}"
export CONDITION_LABEL="${CONDITION_LABEL:-$CONDITION}"
export GROUP_ID="${GROUP_ID:-0}"
export RUN_NAME="${RUN_NAME:-default}"
export UPLOAD_TELEMETRY="${UPLOAD_TELEMETRY:-true}"
export MODEL_BACKEND="${MODEL_BACKEND:-azure_openai}"
if [ -z "${MODEL_NAME:-}" ]; then
    case "$MODEL_BACKEND" in
        codex_cli)
            MODEL_NAME="${AZURE_OPENAI_DEPLOYMENT:-gpt-5.5}"
            ;;
        *)
            MODEL_NAME="${AZURE_OPENAI_DEPLOYMENT:-gpt-5.5}"
            ;;
    esac
fi
export MODEL_NAME
export BENCHMARK="${BENCHMARK:-contextbench}"

# Heavy benchmark work stays on local container disk. Azure File Share stores
# only compact persistent outputs.
export LOCAL_WORK_DIR="${LOCAL_WORK_DIR:-/tmp/rgp_work}"
export AZURE_OUTPUT_DIR="${AZURE_OUTPUT_DIR:-/results/${RUN_NAME}/raw/${CONDITION_LABEL}/group_${GROUP_ID}}"

mkdir -p "$LOCAL_WORK_DIR" "$AZURE_OUTPUT_DIR"

export STARTED_AT
STARTED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
export FINISHED_AT=""
export BENCH_EXIT_CODE=0
export TASK_COUNT=0

write_summary() {
    python3 << 'SUMMARY_SCRIPT'
import json
import os
from pathlib import Path

local_dir = Path(os.environ.get("LOCAL_WORK_DIR", "/tmp/rgp_work"))
azure_dir = Path(os.environ.get("AZURE_OUTPUT_DIR", "/results"))
metrics_path = local_dir / "metrics.jsonl"

tasks = []
if metrics_path.exists():
    with metrics_path.open() as f:
        for line in f:
            try:
                tasks.append(json.loads(line))
            except json.JSONDecodeError:
                pass

valid_tasks = [task for task in tasks if not task.get("workspace_setup_failed")]
skipped = len(tasks) - len(valid_tasks)

summary = {
    "run_name": os.environ.get("RUN_NAME", ""),
    "condition": os.environ.get("CONDITION", ""),
    "condition_label": os.environ.get("CONDITION_LABEL", ""),
    "group_id": os.environ.get("GROUP_ID", ""),
    "started_at": os.environ.get("STARTED_AT", ""),
    "finished_at": os.environ.get("FINISHED_AT", ""),
    "exit_code": int(os.environ.get("BENCH_EXIT_CODE", "0")),
    "task_count": len(tasks),
    "requested_task_count": int(os.environ.get("TASK_COUNT", "0")),
    "skipped_count": skipped,
    "avg_file_f1": round(sum(task["file_f1"] for task in valid_tasks) / len(valid_tasks), 4) if valid_tasks else 0,
    "avg_line_f1": round(sum(task["line_f1"] for task in valid_tasks) / len(valid_tasks), 4) if valid_tasks else 0,
    "file_hit_count": sum(1 for task in valid_tasks if task["file_f1"] > 0),
    "line_hit_count": sum(1 for task in valid_tasks if task["line_f1"] > 0),
    "resolved_count": sum(1 for task in valid_tasks if task.get("resolved")),
    "tests_passed_count": sum(1 for task in valid_tasks if task.get("tests_passed")),
    "patch_nonempty_count": sum(1 for task in valid_tasks if task.get("patch_nonempty")),
    "patch_applied_count": sum(1 for task in valid_tasks if task.get("patch_applied")),
    "avg_input_tokens": round(sum(task.get("input_tokens", 0) for task in valid_tasks) / len(valid_tasks), 2) if valid_tasks else 0,
    "avg_output_tokens": round(sum(task.get("output_tokens", 0) for task in valid_tasks) / len(valid_tasks), 2) if valid_tasks else 0,
    "avg_injected_chars": round(sum(task.get("injected_chars", 0) for task in valid_tasks) / len(valid_tasks), 2) if valid_tasks else 0,
    "avg_injected_tokens_est": round(sum(task.get("injected_tokens_est", 0) for task in valid_tasks) / len(valid_tasks), 2) if valid_tasks else 0,
    "zero_score_tasks": [task["task_id"] for task in valid_tasks if task["file_f1"] == 0],
}

azure_dir.mkdir(parents=True, exist_ok=True)
output_path = azure_dir / "summary.json"
with output_path.open("w") as f:
    json.dump(summary, f, indent=2)
print(f"  Wrote summary to {output_path}")
SUMMARY_SCRIPT
}

extract_metrics() {
    local telemetry_path="$LOCAL_WORK_DIR/run_output/$CONDITION/telemetry.jsonl"
    local metrics_path="$LOCAL_WORK_DIR/metrics.jsonl"

    if [ ! -f "$telemetry_path" ]; then
        echo "  No telemetry found at $telemetry_path"
        : > "$metrics_path"
        return
    fi

    PYTHONPATH=src python -m repo_graph_pack.cli.extract_compact_metrics \
        --telemetry "$telemetry_path" \
        --output "$metrics_path" \
        | sed 's/^/  /'
}

export_predictions() {
    local predictions_path="$LOCAL_WORK_DIR/contextbench_predictions.jsonl"
    local summary_path="$LOCAL_WORK_DIR/contextbench_predictions_summary.json"

    echo "Exporting ContextBench predictions..."
    if [ ! -d "$LOCAL_WORK_DIR/run_output/$CONDITION" ]; then
        echo "  No run output found for condition: $CONDITION"
        echo '{"prediction_count": 0, "bundle_count": 0, "missing_run_output": true}' > "$summary_path"
        : > "$predictions_path"
        return
    fi

    PYTHONPATH=src python -m repo_graph_pack.cli.export_contextbench_predictions \
        --input-root "$LOCAL_WORK_DIR/run_output/$CONDITION" \
        --output "$predictions_path" \
        > "$summary_path"

    echo "  Exported predictions: $(wc -l < "$predictions_path") rows"
}

archive_context_reports() {
    local source_root="$LOCAL_WORK_DIR/run_output/$CONDITION"
    local archive_path="$LOCAL_WORK_DIR/context_reports.tar.gz"
    local report_list="$LOCAL_WORK_DIR/context_report_paths.txt"

    if [ ! -d "$source_root" ]; then
        return
    fi

    (cd "$source_root" && find . -path "*/.artifacts/context_report.md" -type f | sort > "$report_list")
    if [ ! -s "$report_list" ]; then
        rm -f "$archive_path"
        return
    fi

    if (cd "$source_root" && tar -czf "$archive_path" -T "$report_list") 2>/dev/null; then
        echo "  Archived context reports: $(du -h "$archive_path" | cut -f1)"
    fi
}

archive_evaluation_bundles() {
    local source_root="$LOCAL_WORK_DIR/run_output/$CONDITION"
    local archive_path="$LOCAL_WORK_DIR/evaluation_bundles.tar.gz"
    local bundle_list="$LOCAL_WORK_DIR/evaluation_bundle_paths.txt"

    if [ ! -d "$source_root" ]; then
        return
    fi

    (cd "$source_root" && find . -path "*/.artifacts/evaluation_bundle.json" -type f | sort > "$bundle_list")
    if [ ! -s "$bundle_list" ]; then
        rm -f "$archive_path"
        return
    fi

    if (cd "$source_root" && tar -czf "$archive_path" -T "$bundle_list") 2>/dev/null; then
        echo "  Archived evaluation bundles: $(du -h "$archive_path" | cut -f1)"
    fi
}

copy_compact_outputs() {
    mkdir -p "$AZURE_OUTPUT_DIR" 2>/dev/null || true

    if [ -f "$LOCAL_WORK_DIR/metrics.jsonl" ]; then
        cp "$LOCAL_WORK_DIR/metrics.jsonl" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
    fi

    if [ -f "$LOCAL_WORK_DIR/task_ids.txt" ]; then
        cp "$LOCAL_WORK_DIR/task_ids.txt" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
    fi

    local telemetry_src="$LOCAL_WORK_DIR/run_output/${CONDITION}/telemetry.jsonl"
    if [ "$UPLOAD_TELEMETRY" = "true" ] && [ -f "$telemetry_src" ]; then
        gzip -c "$telemetry_src" > "$AZURE_OUTPUT_DIR/telemetry.jsonl.gz" 2>/dev/null || true
    fi

    if [ -f "$LOCAL_WORK_DIR/contextbench_predictions.jsonl" ]; then
        gzip -c "$LOCAL_WORK_DIR/contextbench_predictions.jsonl" \
            > "$AZURE_OUTPUT_DIR/contextbench_predictions.jsonl.gz" 2>/dev/null || true
    fi

    if [ -f "$LOCAL_WORK_DIR/contextbench_predictions_summary.json" ]; then
        cp "$LOCAL_WORK_DIR/contextbench_predictions_summary.json" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
    fi

    if [ -f "$LOCAL_WORK_DIR/context_reports.tar.gz" ]; then
        cp "$LOCAL_WORK_DIR/context_reports.tar.gz" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
    fi

    if [ -f "$LOCAL_WORK_DIR/evaluation_bundles.tar.gz" ]; then
        cp "$LOCAL_WORK_DIR/evaluation_bundles.tar.gz" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
    fi
}

cleanup() {
    local exit_code=$?
    FINISHED_AT="${FINISHED_AT:-$(date -u +%Y-%m-%dT%H:%M:%SZ)}"
    export FINISHED_AT

    if [ "$BENCH_EXIT_CODE" = "0" ] && [ "$exit_code" -ne 0 ]; then
        BENCH_EXIT_CODE="$exit_code"
        export BENCH_EXIT_CODE
    fi

    echo ""
    echo "=== Cleanup (exit code: $exit_code, benchmark exit: $BENCH_EXIT_CODE) ==="

    copy_compact_outputs || true

    if [ "$BENCH_EXIT_CODE" -ne 0 ] && [ -f "$LOCAL_WORK_DIR/stdout.log" ]; then
        tail -200 "$LOCAL_WORK_DIR/stdout.log" > "$AZURE_OUTPUT_DIR/error_log_tail.txt" 2>/dev/null || true
    fi

    write_summary || true
    echo "Cleanup complete"
}
trap cleanup EXIT

echo "=== RepoGraphPack Benchmark Container ==="
echo "Run Name: ${RUN_NAME}"
echo "Condition: ${CONDITION}"
echo "Condition Label: ${CONDITION_LABEL}"
echo "Group ID: ${GROUP_ID}"
echo "Manifest: ${MANIFEST}"
echo "Benchmark: ${BENCHMARK}"
echo "Model Backend: ${MODEL_BACKEND}"
echo "Model: ${MODEL_NAME}"
echo "Git Commit: ${GIT_COMMIT:-unknown}"
echo "Local Work Dir: ${LOCAL_WORK_DIR}"
echo "Azure Output Dir: ${AZURE_OUTPUT_DIR}"
echo "Started: ${STARTED_AT}"
echo ""

cd /app

if [ -n "${TASK_IDS:-}" ]; then
    echo "$TASK_IDS" | tr ',' '\n' > "$LOCAL_WORK_DIR/task_ids.txt"
    TASK_COUNT=$(wc -l < "$LOCAL_WORK_DIR/task_ids.txt")
    export TASK_COUNT
    echo "Tasks in this group: $TASK_COUNT"
else
    echo "No TASK_IDS specified - running all tasks from manifest"
fi

CMD="PYTHONPATH=src python -m repo_graph_pack.cli.run_manifest"
CMD="$CMD --benchmark $BENCHMARK"
CMD="$CMD --manifest ${MANIFEST:-manifests/contextbench_verified_python.jsonl}"
CMD="$CMD --conditions ${CONDITION}"
CMD="$CMD --model-name ${MODEL_NAME}"
case "$MODEL_BACKEND" in
    azure_openai)
        CMD="$CMD --model-command 'python -m repo_graph_pack.runners.azure_openai'"
        ;;
    codex_cli)
        CMD="$CMD --model-command 'python -m repo_graph_pack.runners.codex_cli'"
        ;;
    claude_foundry)
        CMD="$CMD --model-command 'python -m repo_graph_pack.runners.claude_foundry'"
        ;;
    claude_code)
        CMD="$CMD --built-in-runner claude_code"
        ;;
    *)
        echo "ERROR: Unsupported MODEL_BACKEND: $MODEL_BACKEND"
        exit 1
        ;;
esac
CMD="$CMD --run-root $LOCAL_WORK_DIR/run_output"

if [ -n "${MAX_TASKS:-}" ]; then
    CMD="$CMD --max-tasks $MAX_TASKS"
fi

if [ -n "${MAX_TURNS:-}" ]; then
    CMD="$CMD --max-turns $MAX_TURNS"
fi

if [ -n "${TASK_IDS:-}" ]; then
    TASK_IDS_SPACE=$(echo "$TASK_IDS" | sed 's/,/ /g')
    CMD="$CMD --task-ids $TASK_IDS_SPACE"
fi

if [ "${DISABLE_CALL_EXPANSION:-false}" = "true" ]; then
    CMD="$CMD --disable-call-expansion"
fi

if [ "${DISABLE_LINE_ANCHORING:-false}" = "true" ]; then
    CMD="$CMD --disable-line-anchoring"
fi

if [ "${DISABLE_LOCAL_RETRIEVAL_GATE:-false}" = "true" ]; then
    CMD="$CMD --disable-local-retrieval-gate"
fi

if [ -n "${MAX_INPUT_TOKENS:-}" ]; then
    CMD="$CMD --max-input-tokens $MAX_INPUT_TOKENS"
fi

if [ -n "${MAX_INJECTED_FILES:-}" ]; then
    CMD="$CMD --max-injected-files $MAX_INJECTED_FILES"
fi

if [ -n "${MAX_SNIPPETS_PER_FILE:-}" ]; then
    CMD="$CMD --max-snippets-per-file $MAX_SNIPPETS_PER_FILE"
fi

echo "$CMD" > "$LOCAL_WORK_DIR/command.txt"
echo "Command: $CMD"
echo ""

eval "$CMD" 2>&1 | tee "$LOCAL_WORK_DIR/stdout.log" || BENCH_EXIT_CODE=$?
export BENCH_EXIT_CODE

FINISHED_AT=$(date -u +%Y-%m-%dT%H:%M:%SZ)
export FINISHED_AT

echo ""
echo "=== Benchmark Complete ==="
echo "Exit Code: $BENCH_EXIT_CODE"
echo "Finished: $FINISHED_AT"
echo ""

echo "Copying compact results to Azure storage..."

cat > "$AZURE_OUTPUT_DIR/metadata.json" << EOF
{
  "run_name": "${RUN_NAME}",
  "condition": "${CONDITION}",
  "condition_label": "${CONDITION_LABEL}",
  "group_id": "${GROUP_ID}",
  "manifest": "${MANIFEST}",
  "benchmark": "${BENCHMARK}",
  "model_backend": "${MODEL_BACKEND}",
  "model": "${MODEL_NAME}",
  "git_commit": "${GIT_COMMIT:-unknown}",
  "manifest_sha256": "${MANIFEST_SHA256:-unknown}",
  "disable_call_expansion": "${DISABLE_CALL_EXPANSION:-false}",
  "disable_line_anchoring": "${DISABLE_LINE_ANCHORING:-false}",
  "disable_local_retrieval_gate": "${DISABLE_LOCAL_RETRIEVAL_GATE:-false}",
  "max_input_tokens": "${MAX_INPUT_TOKENS:-}",
  "max_injected_files": "${MAX_INJECTED_FILES:-}",
  "max_snippets_per_file": "${MAX_SNIPPETS_PER_FILE:-}",
  "max_turns": "${MAX_TURNS:-20}",
  "started_at": "${STARTED_AT}",
  "finished_at": "${FINISHED_AT}",
  "exit_code": ${BENCH_EXIT_CODE},
  "task_count": ${TASK_COUNT}
}
EOF
echo "  Wrote metadata.json"

cp "$LOCAL_WORK_DIR/command.txt" "$AZURE_OUTPUT_DIR/" 2>/dev/null || true
copy_compact_outputs

echo "Extracting metrics..."
extract_metrics
export_predictions
archive_context_reports
archive_evaluation_bundles
copy_compact_outputs

echo ""
echo "=== Saved to Azure ==="
ls -lh "$AZURE_OUTPUT_DIR/" || true
echo ""
echo "Local work dir size: $(du -sh "$LOCAL_WORK_DIR" | cut -f1)"
echo "Azure output size: $(du -sh "$AZURE_OUTPUT_DIR" | cut -f1)"

if [ "${KEEP_ALIVE:-false}" = "true" ]; then
    echo "Keeping container alive for debugging..."
    trap - EXIT
    tail -f /dev/null
fi

exit "$BENCH_EXIT_CODE"

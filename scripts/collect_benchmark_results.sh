#!/bin/bash
# Collect benchmark results from Azure File Share and container logs
#
# Usage:
#   ./scripts/collect_benchmark_results.sh <run_name>
#
# This script:
#   1. Downloads results from Azure File Share
#   2. Optionally collects remaining container logs
#   3. Generates aggregate reports
#   4. Creates final benchmark_report.md

set -e
set -o pipefail

RUN_NAME="${1:-}"
if [ -z "$RUN_NAME" ]; then
    echo "Usage: ./scripts/collect_benchmark_results.sh <run_name>"
    echo ""
    echo "Available runs:"
    ls -d benchmark_runs/*/ 2>/dev/null | xargs -I{} basename {} || echo "  (none)"
    exit 1
fi
export RUN_NAME

RESOURCE_GROUP="${RESOURCE_GROUP:-rg-repo-graph-pack-benchmark}"
STORAGE_ACCOUNT="${STORAGE_ACCOUNT:-strepographpack}"
FILE_SHARE="${FILE_SHARE:-benchmark-results}"
COLLECT_CONTAINER_LOGS="${COLLECT_CONTAINER_LOGS:-false}"
LOCAL_RUN_DIR="benchmark_runs/${RUN_NAME}"

if [ ! -d "$LOCAL_RUN_DIR" ]; then
    echo "ERROR: Run directory not found: $LOCAL_RUN_DIR"
    exit 1
fi

echo "=== Collecting Results for: $RUN_NAME ==="
echo ""

# Get storage key
STORAGE_KEY=$(az storage account keys list --account-name $STORAGE_ACCOUNT -g $RESOURCE_GROUP --query "[0].value" -o tsv 2>/dev/null || echo "")

if [ -z "$STORAGE_KEY" ]; then
    echo "WARNING: Could not get storage key. Will collect from container logs only."
    USE_FILE_SHARE=false
else
    USE_FILE_SHARE=true
fi

# Create directories
mkdir -p "$LOCAL_RUN_DIR/raw"
mkdir -p "$LOCAL_RUN_DIR/reports"
mkdir -p "$LOCAL_RUN_DIR/container_logs"

expected_result_groups() {
    python3 << 'PYTHON_SCRIPT'
import json
import math
from pathlib import Path

run_name = Path("benchmark_runs") / Path(__import__("os").environ["RUN_NAME"]) / "run_config.json"
if not run_name.exists():
    raise SystemExit(0)

with run_name.open() as f:
    config = json.load(f)

total_tasks = int(config.get("total_tasks", 0))
tasks_per_container = int(config.get("tasks_per_container", 1))
if total_tasks <= 0 or tasks_per_container <= 0:
    raise SystemExit(0)

group_count = math.ceil(total_tasks / tasks_per_container)
conditions = [
    condition.strip()
    for condition in str(config.get("conditions", "")).split(",")
    if condition.strip()
]

for condition in conditions:
    for group_id in range(group_count):
        print(f"raw/{condition}/group_{group_id}")
PYTHON_SCRIPT
}

backfill_missing_groups() {
    if [ ! -f "$LOCAL_RUN_DIR/run_config.json" ]; then
        return
    fi

    echo "Checking for missing result groups..."
    local missing_count=0
    while IFS= read -r rel_path; do
        [ -z "$rel_path" ] && continue
        if find "$LOCAL_RUN_DIR" -path "*/$rel_path/metrics.jsonl" | grep -q .; then
            continue
        fi
        if find "$LOCAL_RUN_DIR" -path "*/$rel_path/telemetry.jsonl.gz" | grep -q .; then
            continue
        fi

        missing_count=$((missing_count + 1))
        echo "  Backfilling missing group: $rel_path"
        mkdir -p "$LOCAL_RUN_DIR/$rel_path"
        az storage file download-batch \
            --account-name "$STORAGE_ACCOUNT" \
            --account-key "$STORAGE_KEY" \
            --share-name "$FILE_SHARE" \
            --source "$RUN_NAME/$rel_path" \
            --destination "$LOCAL_RUN_DIR/$rel_path" \
            --pattern "*" \
            2>/dev/null || echo "    Backfill failed or group not found: $rel_path"
    done < <(expected_result_groups)

    if [ "$missing_count" -eq 0 ]; then
        echo "  No missing groups detected"
    fi
}

# Download from Azure File Share if available
if [ "$USE_FILE_SHARE" = true ]; then
    echo "Downloading results from Azure File Share..."

    # Check if results exist
    if az storage directory exists --account-name $STORAGE_ACCOUNT --account-key "$STORAGE_KEY" --share-name $FILE_SHARE --name "$RUN_NAME" --query exists -o tsv 2>/dev/null | grep -q true; then
        # Download entire run directory
        az storage file download-batch \
            --account-name $STORAGE_ACCOUNT \
            --account-key "$STORAGE_KEY" \
            --source "$FILE_SHARE/$RUN_NAME" \
            --destination "$LOCAL_RUN_DIR" \
            --pattern "*" \
            2>/dev/null || echo "  Some files may have failed to download"
        echo "  Downloaded to: $LOCAL_RUN_DIR/"
    else
        echo "  No results found in file share for run: $RUN_NAME"
    fi
    backfill_missing_groups
    echo ""
fi

if [ "$COLLECT_CONTAINER_LOGS" = "true" ]; then
    echo "Collecting container logs..."
    CONTAINERS=$(az container list -g $RESOURCE_GROUP --query "[].name" -o tsv 2>/dev/null || echo "")

    if [ -n "$CONTAINERS" ]; then
        for name in $CONTAINERS; do
            echo "  Collecting: $name"
            az container logs -g $RESOURCE_GROUP -n "$name" > "$LOCAL_RUN_DIR/container_logs/${name}.log" 2>&1 || true
        done
    else
        echo "  No containers found"
    fi
else
    echo "Skipping container log collection. Set COLLECT_CONTAINER_LOGS=true to enable it."
fi
echo ""

# Generate reports
echo "Generating reports..."

python3 << 'PYTHON_SCRIPT'
import json
import os
import csv
import gzip
from pathlib import Path
from collections import defaultdict

RUN_NAME = os.environ.get('RUN_NAME', '')
LOCAL_RUN_DIR = f"benchmark_runs/{RUN_NAME}"

raw_dir = Path(LOCAL_RUN_DIR) / "raw"
reports_dir = Path(LOCAL_RUN_DIR) / "reports"
reports_dir.mkdir(exist_ok=True)
context_reports_dir = reports_dir / "context_reports"
evaluation_bundles_dir = reports_dir / "evaluation_bundles"

def extract_context_report_archives():
    import tarfile

    extracted = 0
    for archive in sorted(Path(LOCAL_RUN_DIR).glob("**/context_reports.tar.gz")):
        parts = list(archive.parts)
        if "raw" not in parts:
            continue
        raw_index = len(parts) - 1 - parts[::-1].index("raw")
        if raw_index + 2 >= len(parts):
            continue
        condition = parts[raw_index + 1]
        group = parts[raw_index + 2]
        destination = context_reports_dir / condition / group
        destination.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                target = (destination / member.name).resolve()
                if not str(target).startswith(str(destination.resolve())):
                    continue
                tar.extract(member, destination)
                if member.isfile() and member.name.endswith("context_report.md"):
                    extracted += 1
    return extracted

context_report_count = extract_context_report_archives()
if context_report_count:
    print(f"  Extracted context reports ({context_report_count} files)")

def extract_evaluation_bundle_archives():
    import tarfile

    extracted = 0
    for archive in sorted(Path(LOCAL_RUN_DIR).glob("**/evaluation_bundles.tar.gz")):
        parts = list(archive.parts)
        if "raw" not in parts:
            continue
        raw_index = len(parts) - 1 - parts[::-1].index("raw")
        if raw_index + 2 >= len(parts):
            continue
        condition = parts[raw_index + 1]
        group = parts[raw_index + 2]
        destination = evaluation_bundles_dir / condition / group
        destination.mkdir(parents=True, exist_ok=True)
        with tarfile.open(archive, "r:gz") as tar:
            for member in tar.getmembers():
                target = (destination / member.name).resolve()
                if not str(target).startswith(str(destination.resolve())):
                    continue
                tar.extract(member, destination)
                if member.isfile() and member.name.endswith("evaluation_bundle.json"):
                    extracted += 1
    return extracted

evaluation_bundle_count = extract_evaluation_bundle_archives()
if evaluation_bundle_count:
    print(f"  Extracted evaluation bundles ({evaluation_bundle_count} files)")

# Collect all task results
all_results = []
condition_summaries = defaultdict(lambda: {
    'tasks': 0,
    'skipped': 0,
    'file_f1_sum': 0,
    'line_f1_sum': 0,
    'file_hits': 0,
    'line_hits': 0,
    'resolved': 0,
    'tests_passed': 0,
    'failed_test_tasks': 0,
    'patch_nonempty': 0,
    'patch_applied': 0,
    'input_tokens_sum': 0,
    'output_tokens_sum': 0,
    'injected_chars_sum': 0,
    'injected_tokens_est_sum': 0,
})

EXTRA_METRIC_FIELDS = [
    'resolved',
    'tests_passed',
    'patch_nonempty',
    'patch_applied',
    'patch_chars',
    'patch_apply_applied',
    'patch_apply_message',
    'test_command_count',
    'failed_test_command_count',
    'first_failed_test_command',
    'first_failed_test_returncode',
    'first_failed_test_summary',
    'first_failed_test_stdout_tail',
    'first_failed_test_stderr_tail',
    'repair_env_attempted',
    'repair_env_success',
    'repair_env_python_path',
    'repair_env_message',
    'repair_env_command_count',
    'repair_env_failed_command',
    'repair_env_stdout_tail',
    'repair_env_stderr_tail',
    'turn_count',
    'input_tokens',
    'output_tokens',
    'cached_input_tokens',
    'cost_usd',
    'latency_seconds',
    'tool_call_count',
    'tool_counts',
    'diff_guard_failed',
    'diff_guard_attempts',
    'claude_is_error',
    'claude_terminal_reason',
    'claude_api_error_status',
    'claude_num_turns',
    'subprocess_returncode',
    'runner_stderr_tail',
    'runner_stdout_tail',
    'section_count',
    'retrieved_artifact_count',
    'injected_chars',
    'injected_tokens_est',
    'error_phase',
    'error_message',
]

def add_result(row):
    all_results.append(row)
    condition = row['condition']
    s = condition_summaries[condition]
    s['tasks'] += 1
    if row.get('workspace_setup_failed'):
        s['skipped'] += 1
        return
    s['file_f1_sum'] += row.get('file_f1', 0)
    s['line_f1_sum'] += row.get('line_f1', 0)
    if row.get('file_f1', 0) > 0:
        s['file_hits'] += 1
    if row.get('line_f1', 0) > 0:
        s['line_hits'] += 1
    if row.get('resolved'):
        s['resolved'] += 1
    if row.get('tests_passed'):
        s['tests_passed'] += 1
    if (row.get('failed_test_command_count') or 0) > 0:
        s['failed_test_tasks'] += 1
    if row.get('patch_nonempty'):
        s['patch_nonempty'] += 1
    if row.get('patch_applied'):
        s['patch_applied'] += 1
    s['input_tokens_sum'] += row.get('input_tokens', 0) or 0
    s['output_tokens_sum'] += row.get('output_tokens', 0) or 0
    s['injected_chars_sum'] += row.get('injected_chars', 0) or 0
    s['injected_tokens_est_sum'] += row.get('injected_tokens_est', 0) or 0

def compact_extras(event):
    extras = {}
    for field in EXTRA_METRIC_FIELDS:
        value = event.get(field, '')
        if field == 'first_failed_test_summary' and is_generic_failure_summary(value):
            value = summarize_failure_text(
                str(event.get('first_failed_test_stderr_tail', '')),
                str(event.get('first_failed_test_stdout_tail', '')),
            )
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=True, sort_keys=True)
        extras[field] = value
    return extras

def is_generic_failure_summary(value):
    text = str(value or '').strip().lower()
    return (not text) or text.startswith('=') or (' error in ' in text)

def summarize_failure_text(stderr_tail, stdout_tail):
    text = '\n'.join(part for part in [stderr_tail, stdout_tail] if part.strip())
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        return ''
    informative_patterns = (
        'modulenotfounderror',
        'importerror',
        'attributeerror',
        'typeerror',
        'valueerror',
        'runtimeerror',
        'improperlyconfigured',
        'not configured',
        'cannot disable',
        'python version',
        'operating system',
        'platform',
    )
    for line in reversed(lines):
        lower = line.lower()
        if any(pattern in lower for pattern in informative_patterns):
            return line[:240]
    for line in reversed(lines):
        if line.startswith('E   ') or line.startswith('E\t'):
            return line[:240]
    for line in reversed(lines):
        upper = line.upper()
        if 'FAILED' in upper or 'ERROR' in upper or 'ASSERT' in upper:
            return line[:240]
    return lines[-1][:240]

def sanitize_csv_value(value):
    if isinstance(value, str):
        return value.replace('\r', '\\r').replace('\n', '\\n')
    return value

def condition_from_group_file(path: Path) -> tuple[str, str]:
    """Return (condition, group) for files under .../raw/<condition>/group_N/."""
    group = path.parent.name
    parts = list(path.parts)
    if "raw" in parts:
        raw_index = len(parts) - 1 - parts[::-1].index("raw")
        if raw_index + 1 < len(parts):
            return parts[raw_index + 1], group
    if path.parent.parent.name:
        return path.parent.parent.name, group
    return "unknown", group

seen = set()

# Parse compact metrics first. The recursive search handles both download
# layouts: benchmark_runs/<run>/raw/... and benchmark_runs/<run>/<run>/raw/...
for metrics_file in sorted(Path(LOCAL_RUN_DIR).glob("**/metrics.jsonl")):
    condition_label, group_name = condition_from_group_file(metrics_file)
    rows_added = 0
    with open(metrics_file) as f:
        for line in f:
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            key = (event.get('task_id', 'unknown'), condition_label)
            if key in seen:
                continue
            seen.add(key)
            add_result({
                'task_id': event.get('task_id', 'unknown'),
                'condition': condition_label,
                'file_precision': event.get('file_precision', 0),
                'file_recall': event.get('file_recall', 0),
                'file_f1': event.get('file_f1', 0),
                'line_precision': event.get('line_precision', 0),
                'line_recall': event.get('line_recall', 0),
                'line_f1': event.get('line_f1', 0),
                'workspace_setup_failed': event.get('workspace_setup_failed', False),
                'group': group_name,
                **compact_extras(event),
            })
            rows_added += 1
    if rows_added == 0:
        # Older compact-output containers produced empty metrics because they
        # uploaded telemetry in event_type/payload form. Let telemetry fallback
        # below recover those rows.
        continue

# Fallback for older runs that only uploaded telemetry.
for telemetry_file in sorted(Path(LOCAL_RUN_DIR).glob("**/telemetry.jsonl*")):
    condition_label, group_name = condition_from_group_file(telemetry_file)
    opener = gzip.open if telemetry_file.name.endswith(".gz") else open
    with opener(telemetry_file, "rt") as f:
        for line in f:
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            event_type = record.get('event_type') or record.get('event')
            payload = record.get('payload') or record
            if event_type not in {'task_evaluated', 'workspace_setup_failed'}:
                continue
            task_id = payload.get('task_id', 'unknown')
            key = (task_id, condition_label)
            if key in seen:
                continue
            seen.add(key)
            metrics = payload.get('metrics', {})
            add_result({
                'task_id': task_id,
                'condition': condition_label,
                'file_precision': metrics.get('file_context_precision', 0),
                'file_recall': metrics.get('file_context_recall', 0),
                'file_f1': metrics.get('file_context_f1', 0),
                'line_precision': metrics.get('line_context_precision', 0),
                'line_recall': metrics.get('line_context_recall', 0),
                'line_f1': metrics.get('line_context_f1', 0),
                'workspace_setup_failed': event_type == 'workspace_setup_failed' or payload.get('workspace_setup_failed', False),
                'group': group_name,
                **compact_extras(payload),
            })

configured_conditions = []
config_file = Path(LOCAL_RUN_DIR) / "run_config.json"
if config_file.exists():
    try:
        with config_file.open() as cf:
            config_for_predictions = json.load(cf)
        configured_conditions = [
            condition.strip()
            for condition in str(config_for_predictions.get("conditions", "")).split(",")
            if condition.strip()
        ]
    except Exception:
        configured_conditions = []
if not configured_conditions:
    configured_conditions = ["hybrid_flat", "graph_pack_no_call", "graph_pack"]

prediction_counts = defaultdict(int)
prediction_all_path = reports_dir / "contextbench_predictions_all.jsonl"
condition_prediction_paths = {
    condition: reports_dir / f"contextbench_predictions_{condition}.jsonl"
    for condition in configured_conditions
}

prediction_outputs = {
    condition: path.open("w", encoding="utf-8")
    for condition, path in condition_prediction_paths.items()
}
all_output = prediction_all_path.open("w", encoding="utf-8")
prediction_seen = set()
try:
    for prediction_file in sorted(Path(LOCAL_RUN_DIR).glob("**/contextbench_predictions.jsonl*")):
        condition_label, _group_name = condition_from_group_file(prediction_file)
        opener = gzip.open if prediction_file.name.endswith(".gz") else open
        with opener(prediction_file, "rt", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                row = json.loads(line)
                # The no-call ablation runs the graph_pack strategy with
                # call expansion disabled, so the bundle may still say
                # "condition": "graph_pack". The Azure result directory label
                # is the source of truth for per-condition export files.
                row["repo_graph_pack_condition"] = row.get("condition", "")
                row_condition = condition_label
                row["condition"] = row_condition
                key = (str(row.get("instance_id", "")), row_condition)
                if key in prediction_seen:
                    continue
                prediction_seen.add(key)
                serialized = json.dumps(row, ensure_ascii=True)
                all_output.write(serialized + "\n")
                if row_condition in prediction_outputs:
                    prediction_outputs[row_condition].write(serialized + "\n")
                prediction_counts[row_condition] += 1
finally:
    all_output.close()
    for handle in prediction_outputs.values():
        handle.close()

if sum(prediction_counts.values()) == 0:
    prediction_all_path.unlink(missing_ok=True)
    for path in condition_prediction_paths.values():
        path.unlink(missing_ok=True)
else:
    for condition, path in condition_prediction_paths.items():
        if prediction_counts.get(condition, 0) == 0:
            path.unlink(missing_ok=True)
    print(f"  Created contextbench prediction JSONL files ({sum(prediction_counts.values())} rows)")

# Also parse container logs for any results not in telemetry
container_logs_dir = Path(LOCAL_RUN_DIR) / "container_logs"
if container_logs_dir.exists():
    import re
    task_pattern = r'"task_id":\s*"([^"]+)"[\s\S]*?"file_context_f1":\s*([\d.]+)[\s\S]*?"line_context_f1":\s*([\d.]+)'

    for log_file in container_logs_dir.glob("*.log"):
        # Determine condition from filename
        name = log_file.stem
        if name.startswith('nr'):
            condition = 'no_retrieval'
        elif name.startswith('bm'):
            condition = 'bm25_flat'
        elif name.startswith('hy'):
            condition = 'hybrid_flat'
        elif name.startswith('gn'):
            condition = 'graph_pack_no_call'
        elif name.startswith('gf'):
            condition = 'graph_pack'
        else:
            continue

        with open(log_file) as f:
            content = f.read()

        matches = re.findall(task_pattern, content)
        for task_id, file_f1, line_f1 in matches:
            # Check if already in results
            existing = [r for r in all_results if r['task_id'] == task_id and r['condition'] == condition]
            if not existing:
                all_results.append({
                    'task_id': task_id,
                    'condition': condition,
                    'file_f1': float(file_f1),
                    'line_f1': float(line_f1),
                    'workspace_setup_failed': False,
                    'group': name
                })

# Generate per_task_metrics.csv
if all_results:
    with open(reports_dir / "per_task_metrics.csv", 'w', newline='') as f:
        fieldnames = [
            'task_id',
            'condition',
            'file_f1',
            'line_f1',
            'workspace_setup_failed',
            *EXTRA_METRIC_FIELDS,
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in sorted(all_results, key=lambda x: (x['task_id'], x['condition'])):
            row = {
                'task_id': r['task_id'],
                'condition': r['condition'],
                'file_f1': r.get('file_f1', 0),
                'line_f1': r.get('line_f1', 0),
                'workspace_setup_failed': r.get('workspace_setup_failed', False),
            }
            row.update({field: r.get(field, '') for field in EXTRA_METRIC_FIELDS})
            row = {key: sanitize_csv_value(value) for key, value in row.items()}
            writer.writerow(row)
    print(f"  Created per_task_metrics.csv ({len(all_results)} rows)")

# Generate aggregate_metrics.csv
with open(reports_dir / "aggregate_metrics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow(['condition', 'tasks', 'skipped', 'avg_file_f1', 'avg_line_f1', 'file_hit_pct', 'line_hit_pct'])

    for condition in sorted(condition_summaries.keys()):
        s = condition_summaries[condition]
        valid = s['tasks'] - s['skipped']
        writer.writerow([
            condition,
            s['tasks'],
            s['skipped'],
            f"{s['file_f1_sum']/valid:.4f}" if valid > 0 else "0",
            f"{s['line_f1_sum']/valid:.4f}" if valid > 0 else "0",
            f"{100*s['file_hits']/valid:.1f}" if valid > 0 else "0",
            f"{100*s['line_hits']/valid:.1f}" if valid > 0 else "0"
        ])
print(f"  Created aggregate_metrics.csv")

# Generate repair_metrics.csv. These fields are meaningful for patch-producing
# runners such as Claude Code; retrieval-only runners will usually remain zero.
with open(reports_dir / "repair_metrics.csv", 'w', newline='') as f:
    writer = csv.writer(f)
    writer.writerow([
        'condition',
        'valid_tasks',
        'resolved',
        'tests_passed',
        'patch_nonempty',
        'patch_applied',
        'failed_test_tasks',
        'avg_input_tokens',
        'avg_output_tokens',
        'avg_injected_chars',
        'avg_injected_tokens_est',
    ])
    for condition in sorted(condition_summaries.keys()):
        s = condition_summaries[condition]
        valid = s['tasks'] - s['skipped']
        writer.writerow([
            condition,
            valid,
            s['resolved'],
            s['tests_passed'],
            s['patch_nonempty'],
            s['patch_applied'],
            s['failed_test_tasks'],
            f"{s['input_tokens_sum']/valid:.2f}" if valid > 0 else "0",
            f"{s['output_tokens_sum']/valid:.2f}" if valid > 0 else "0",
            f"{s['injected_chars_sum']/valid:.2f}" if valid > 0 else "0",
            f"{s['injected_tokens_est_sum']/valid:.2f}" if valid > 0 else "0",
        ])
print(f"  Created repair_metrics.csv")

# Generate skipped_tasks.csv
skipped = [r for r in all_results if r.get('workspace_setup_failed')]
if skipped:
    with open(reports_dir / "skipped_tasks.csv", 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['task_id', 'condition'])
        writer.writeheader()
        for r in skipped:
            writer.writerow({'task_id': r['task_id'], 'condition': r['condition']})
    print(f"  Created skipped_tasks.csv ({len(skipped)} rows)")

# Generate zero_score_tasks.csv
zero_scores = [r for r in all_results if r.get('file_f1', 0) == 0 and not r.get('workspace_setup_failed')]
if zero_scores:
    with open(reports_dir / "zero_score_tasks.csv", 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['task_id', 'condition'])
        writer.writeheader()
        for r in zero_scores:
            writer.writerow({'task_id': r['task_id'], 'condition': r['condition']})
    print(f"  Created zero_score_tasks.csv ({len(zero_scores)} rows)")

# Generate call_expansion_delta.csv (compare graph_pack vs graph_pack_no_call)
task_pairs = defaultdict(dict)
for r in all_results:
    if r['condition'] in ['graph_pack', 'graph_pack_no_call']:
        task_pairs[r['task_id']][r['condition']] = r

deltas = []
for task_id, conditions in task_pairs.items():
    if 'graph_pack' in conditions and 'graph_pack_no_call' in conditions:
        gf = conditions['graph_pack']
        gn = conditions['graph_pack_no_call']
        deltas.append({
            'task_id': task_id,
            'gp_full_file_f1': gf.get('file_f1', 0),
            'gp_nocall_file_f1': gn.get('file_f1', 0),
            'file_f1_delta': gf.get('file_f1', 0) - gn.get('file_f1', 0),
            'gp_full_line_f1': gf.get('line_f1', 0),
            'gp_nocall_line_f1': gn.get('line_f1', 0),
            'line_f1_delta': gf.get('line_f1', 0) - gn.get('line_f1', 0)
        })

if deltas:
    with open(reports_dir / "call_expansion_delta.csv", 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=['task_id', 'gp_full_file_f1', 'gp_nocall_file_f1', 'file_f1_delta', 'gp_full_line_f1', 'gp_nocall_line_f1', 'line_f1_delta'])
        writer.writeheader()
        for d in sorted(deltas, key=lambda x: x['file_f1_delta'], reverse=True):
            writer.writerow(d)
    print(f"  Created call_expansion_delta.csv ({len(deltas)} rows)")

# Generate benchmark_report.md
with open(reports_dir / "benchmark_report.md", 'w') as f:
    f.write(f"# Benchmark Report: {RUN_NAME}\n\n")

    # Load run config if exists
    config_file = Path(LOCAL_RUN_DIR) / "run_config.json"
    if config_file.exists():
        with open(config_file) as cf:
            config = json.load(cf)
        f.write("## Run Configuration\n\n")
        f.write(f"- **Date:** {config.get('date', 'unknown')}\n")
        f.write(f"- **Git Commit:** `{config.get('git_commit', 'unknown')}`\n")
        f.write(f"- **Manifest:** {config.get('manifest', 'unknown')}\n")
        f.write(f"- **Manifest SHA256:** `{config.get('manifest_sha256', 'unknown')[:16]}...`\n")
        f.write(f"- **Model:** {config.get('model', 'unknown')}\n")
        f.write(f"- **Conditions:** {config.get('conditions', 'unknown')}\n")
        f.write(f"- **Total Tasks:** {config.get('total_tasks', 'unknown')}\n\n")

    f.write("## Summary\n\n")
    f.write("| Condition | Tasks | Skipped | Avg File F1 | Avg Line F1 | File Hit % | Line Hit % |\n")
    f.write("|-----------|-------|---------|-------------|-------------|------------|------------|\n")

    for condition in sorted(condition_summaries.keys()):
        s = condition_summaries[condition]
        valid = s['tasks'] - s['skipped']
        f.write(f"| {condition} | {s['tasks']} | {s['skipped']} | ")
        f.write(f"{s['file_f1_sum']/valid:.4f} | " if valid > 0 else "N/A | ")
        f.write(f"{s['line_f1_sum']/valid:.4f} | " if valid > 0 else "N/A | ")
        f.write(f"{100*s['file_hits']/valid:.1f}% | " if valid > 0 else "N/A | ")
        f.write(f"{100*s['line_hits']/valid:.1f}% |\n" if valid > 0 else "N/A |\n")

    if prediction_counts:
        f.write("\n## ContextBench Prediction Export\n\n")
        f.write("| Condition | Prediction Rows |\n")
        f.write("|-----------|----------------:|\n")
        for condition in sorted(prediction_counts.keys()):
            f.write(f"| {condition} | {prediction_counts[condition]} |\n")
        f.write(f"| all | {sum(prediction_counts.values())} |\n")

    f.write("\n## Repair Signals\n\n")
    f.write("| Condition | Valid Tasks | Resolved | Tests Passed | Patch Nonempty | Patch Applied | Failed Test Tasks | Avg Input Tokens | Avg Injected Tokens Est |\n")
    f.write("|-----------|------------:|---------:|-------------:|---------------:|--------------:|------------------:|-----------------:|------------------------:|\n")
    for condition in sorted(condition_summaries.keys()):
        s = condition_summaries[condition]
        valid = s['tasks'] - s['skipped']
        f.write(
            f"| {condition} | {valid} | {s['resolved']} | {s['tests_passed']} | "
            f"{s['patch_nonempty']} | {s['patch_applied']} | "
            f"{s['failed_test_tasks']} | "
            f"{s['input_tokens_sum']/valid:.2f} | " if valid > 0 else
            f"| {condition} | 0 | 0 | 0 | 0 | 0 | 0 | 0 | "
        )
        f.write(f"{s['injected_tokens_est_sum']/valid:.2f} |\n" if valid > 0 else "0 |\n")

    f.write("\n## Files\n\n")
    f.write("- `aggregate_metrics.csv` - Summary metrics per condition\n")
    f.write("- `repair_metrics.csv` - Patch-producing runner signals and token accounting\n")
    f.write("- `per_task_metrics.csv` - All task results\n")
    f.write("- `skipped_tasks.csv` - Tasks that failed workspace setup\n")
    f.write("- `zero_score_tasks.csv` - Tasks with file_f1 = 0\n")
    f.write("- `call_expansion_delta.csv` - graph_pack vs graph_pack_no_call comparison\n")
    f.write("- `contextbench_predictions_all.jsonl` - Official-ContextBench-ready predictions for all conditions\n")
    f.write("- `contextbench_predictions_<condition>.jsonl` - Per-condition prediction files\n")
    if context_report_count:
        f.write("- `context_reports/` - Extracted per-task `context_report.md` artifacts\n")
    if evaluation_bundle_count:
        f.write("- `evaluation_bundles/` - Extracted per-task `evaluation_bundle.json` artifacts\n")

print(f"  Created benchmark_report.md")
print("")
print(f"Reports saved to: {reports_dir}/")
PYTHON_SCRIPT

echo ""
echo "=== Collection Complete ==="
echo ""
echo "Results: $LOCAL_RUN_DIR/"
echo "Reports: $LOCAL_RUN_DIR/reports/"
echo ""
echo "View report:"
echo "  cat $LOCAL_RUN_DIR/reports/benchmark_report.md"

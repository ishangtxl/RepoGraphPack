#!/bin/bash
# Ablation benchmark for Batches 1-3 (graph_pack_v3)
# Compares: hybrid_flat vs graph_pack (no call expansion) vs graph_pack (with call expansion)
#
# Usage:
#   ./scripts/run_ablation_v3.sh [--model opus|gpt-5.5] [--runner claude_foundry|claude_code]
#
# Requirements:
#   - PYTHONPATH must include src/
#   - Model API keys configured

set -e

cd "$(dirname "$0")/.."

# Defaults
MODEL="opus"
RUNNER="claude_foundry"
MANIFEST="manifests/contextbench_verified_python_ablation30.jsonl"
RUN_ROOT="workspace/ablation_v3_$(date +%Y%m%d_%H%M%S)"

# Parse args
while [[ $# -gt 0 ]]; do
    case $1 in
        --model) MODEL="$2"; shift 2 ;;
        --runner) RUNNER="$2"; shift 2 ;;
        --manifest) MANIFEST="$2"; shift 2 ;;
        --run-root) RUN_ROOT="$2"; shift 2 ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

echo "=== Ablation v3 Benchmark ==="
echo "Model: $MODEL"
echo "Runner: $RUNNER"
echo "Manifest: $MANIFEST"
echo "Run root: $RUN_ROOT"
echo ""

TASK_COUNT=$(wc -l < "$MANIFEST" | tr -d ' ')
echo "Tasks: $TASK_COUNT"
echo ""

# Use python3.13 (tomllib requires 3.11+)
PYTHON="${PYTHON:-/opt/homebrew/bin/python3.13}"

mkdir -p "$RUN_ROOT"

# Condition 1: hybrid_flat (baseline)
echo "[1/3] Running hybrid_flat..."
PYTHONPATH=src "$PYTHON" -m repo_graph_pack.cli.run_manifest \
    --benchmark contextbench \
    --manifest "$MANIFEST" \
    --conditions hybrid_flat \
    --model-name "$MODEL" \
    --built-in-runner "$RUNNER" \
    --run-root "$RUN_ROOT" \
    > "$RUN_ROOT/hybrid_flat_summary.json" 2>&1 || true

# Condition 2: graph_pack without call expansion
echo "[2/3] Running graph_pack --disable-call-expansion..."
PYTHONPATH=src "$PYTHON" -m repo_graph_pack.cli.run_manifest \
    --benchmark contextbench \
    --manifest "$MANIFEST" \
    --conditions graph_pack \
    --model-name "$MODEL" \
    --built-in-runner "$RUNNER" \
    --run-root "$RUN_ROOT" \
    --disable-call-expansion \
    > "$RUN_ROOT/graph_pack_no_call_summary.json" 2>&1 || true

# Condition 3: graph_pack with call expansion (default)
echo "[3/3] Running graph_pack (with call expansion)..."
PYTHONPATH=src "$PYTHON" -m repo_graph_pack.cli.run_manifest \
    --benchmark contextbench \
    --manifest "$MANIFEST" \
    --conditions graph_pack \
    --model-name "$MODEL" \
    --built-in-runner "$RUNNER" \
    --run-root "$RUN_ROOT" \
    > "$RUN_ROOT/graph_pack_full_summary.json" 2>&1 || true

echo ""
echo "=== Results ==="
echo "Run root: $RUN_ROOT"
echo ""

# Generate comparison
"$PYTHON" - "$RUN_ROOT" <<'PYTHON'
import sys, json
from pathlib import Path

run_root = Path(sys.argv[1])

def load_results(path):
    if not path.exists():
        return None
    try:
        with open(path) as f:
            return json.load(f)
    except:
        return None

def compute_metrics(results):
    if not results:
        return {"completed": 0, "skipped": 0, "resolved": 0, "avg_file_f1": "N/A", "skipped_ids": []}

    # New format: {condition_name: {completed_count, skipped_workspace_setup_count, skipped_task_ids, tasks}}
    completed = 0
    skipped = 0
    skipped_ids = []
    tasks = []

    for condition_name, data in results.items():
        if isinstance(data, dict):
            completed += data.get("completed_count", 0)
            skipped += data.get("skipped_workspace_setup_count", 0)
            skipped_ids.extend(data.get("skipped_task_ids", []))
            tasks.extend(data.get("tasks", []))
        elif isinstance(data, list):
            # Old format fallback
            tasks.extend(data)
            completed = len(data)

    # Only compute metrics on completed tasks (not workspace setup failures)
    completed_tasks = [t for t in tasks if not t.get("workspace_setup_failed")]
    resolved = sum(1 for t in completed_tasks if t.get("resolved"))
    file_f1s = [t.get("metrics", {}).get("file_context_f1", 0) for t in completed_tasks]
    avg_f1 = sum(file_f1s) / len(file_f1s) if file_f1s else 0

    return {
        "completed": len(completed_tasks),
        "skipped": skipped,
        "resolved": resolved,
        "avg_file_f1": f"{avg_f1:.3f}" if completed_tasks else "N/A",
        "skipped_ids": skipped_ids,
    }

conditions = [
    ("hybrid_flat", run_root / "hybrid_flat_summary.json"),
    ("graph_pack (no call)", run_root / "graph_pack_no_call_summary.json"),
    ("graph_pack (full)", run_root / "graph_pack_full_summary.json"),
]

print(f"{'Condition':<25} {'Completed':<10} {'Skipped':<8} {'Resolved':<10} {'Avg File F1':<12}")
print("-" * 70)

all_skipped = set()
for name, path in conditions:
    results = load_results(path)
    metrics = compute_metrics(results)
    all_skipped.update(metrics["skipped_ids"])
    print(f"{name:<25} {metrics['completed']:<10} {metrics['skipped']:<8} {metrics['resolved']:<10} {metrics['avg_file_f1']:<12}")

print("")
if all_skipped:
    print(f"Skipped task IDs ({len(all_skipped)}):")
    for tid in sorted(all_skipped):
        print(f"  - {tid}")
    print("")

print("Full results in:", run_root)
PYTHON

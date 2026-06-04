#!/bin/bash
# Deploy parallel benchmark containers to Azure Container Instances
#
# Usage:
#   export AZURE_OPENAI_API_KEY="<azure-openai-key>"
#   export AZURE_OPENAI_ENDPOINT="https://<resource>.openai.azure.com/"
#   ./scripts/deploy_parallel_benchmark.sh [options]
#
# Options:
#   --manifest <path>       Manifest file (default: full 266-task benchmark)
#   --tasks-per-container N Tasks per container (default: 6)
#   --conditions <list>     Comma-separated conditions, e.g.
#                           no_retrieval,bm25_flat,hybrid_flat,graph_pack_no_call,graph_pack
#                           graph_pack_no_line_anchoring,graph_pack_smaller_budget,graph_pack_larger_budget
#                           bm25_flat_equal_budget,hybrid_flat_equal_budget
#   --run-name <name>       Run identifier (default: auto-generated)
#   --dry-run               Print commands without executing
#   --max-concurrent N      Max containers to deploy at once (default: 30)
#   --resource-group NAME   Azure resource group
#   --acr-name NAME         Azure Container Registry name
#   --image-tag TAG         Container image tag (default: latest)
#   --storage-account NAME  Azure Storage account name
#   --file-share NAME       Azure File Share name
#   --container-prefix NAME Prefix for ACI container names (default: sanitized run name)
#   --benchmark NAME        contextbench or swebench_verified (default: contextbench)
#   --model-backend NAME    azure_openai, codex_cli, claude_foundry, or claude_code
#   --model-name NAME       Model/deployment name passed to run_manifest
#   --max-turns N           Max model/agent turns per task (default: 20)
#   --task-ids IDS          Comma-separated task IDs to run instead of full manifest
#   --task-ids-file PATH    File with task IDs, one per line, to run instead of full manifest
#   --no-skip-existing      Fail instead of skipping containers that already exist
#
# Prerequisites:
#   - Azure CLI logged in (az login)
#   - ACR image built and pushed
#   - For azure_openai/codex_cli: AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT set
#   - For claude_foundry/claude_code: ANTHROPIC_FOUNDRY_API_KEY and ANTHROPIC_FOUNDRY_BASE_URL set
#   - Azure File Share 'benchmark-results' exists
#
# Results Storage:
#   /results/<run_name>/raw/<condition_label>/group_<id>/
#     metadata.json, task_ids.txt, command.txt, summary.json,
#     metrics.jsonl, telemetry.jsonl.gz, error_log_tail.txt on failures
#
# Cleanup:
#   az container list -g "$RESOURCE_GROUP" --query "[].name" -o tsv | xargs -r -I{} az container delete -g "$RESOURCE_GROUP" -n {} --yes --output none
#
# Cost Warning:
#   Each container costs ~$0.05/hour. 50 containers for 30 min = ~$1.25
#   Full 266-task benchmark with 5 conditions and 14 tasks/container creates 95 containers.

set -e
set -o pipefail

if [ -z "${BASH_VERSION:-}" ]; then
    exec /usr/bin/env bash "$0" "$@"
fi

# Configuration
RESOURCE_GROUP="${RESOURCE_GROUP:-rg-repo-graph-pack-benchmark}"
ACR_NAME="${ACR_NAME:-crrepographpack}"
IMAGE_NAME="${IMAGE_NAME:-repo-graph-pack-benchmark}"
IMAGE_TAG="${IMAGE_TAG:-latest}"
STORAGE_ACCOUNT="${STORAGE_ACCOUNT:-strepographpack}"
FILE_SHARE="${FILE_SHARE:-benchmark-results}"
ACI_CPU="${ACI_CPU:-2}"
ACI_MEMORY="${ACI_MEMORY:-4}"
UPLOAD_TELEMETRY="${UPLOAD_TELEMETRY:-true}"

# Defaults
MANIFEST="manifests/contextbench_verified_python.jsonl"
BENCHMARK="${BENCHMARK:-contextbench}"
TASKS_PER_CONTAINER=6
CONDITIONS="hybrid_flat,graph_pack_no_call,graph_pack"
RUN_NAME="bench_$(date +%Y%m%d_%H%M%S)"
DRY_RUN=false
MAX_CONCURRENT=30
DEPLOYMENT="${AZURE_OPENAI_DEPLOYMENT:-gpt-5.5}"
CONTAINER_PREFIX=""
SKIP_EXISTING=true
MODEL_BACKEND="${MODEL_BACKEND:-azure_openai}"
MODEL_NAME=""
MAX_TURNS="${MAX_TURNS:-20}"
PREPARE_REPAIR_ENV="${PREPARE_REPAIR_ENV:-}"
TASK_IDS_OVERRIDE=""
TASK_IDS_FILE=""
GRAPH_PACK_SMALLER_BUDGET_TOKENS="${GRAPH_PACK_SMALLER_BUDGET_TOKENS:-4000}"
GRAPH_PACK_LARGER_BUDGET_TOKENS="${GRAPH_PACK_LARGER_BUDGET_TOKENS:-16000}"
EQUAL_BUDGET_MAX_INJECTED_FILES="${EQUAL_BUDGET_MAX_INJECTED_FILES:-3}"
EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE="${EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE:-2}"

# Parse arguments
while [[ $# -gt 0 ]]; do
    case $1 in
        --manifest) MANIFEST="$2"; shift 2 ;;
        --benchmark) BENCHMARK="$2"; shift 2 ;;
        --tasks-per-container) TASKS_PER_CONTAINER="$2"; shift 2 ;;
        --conditions) CONDITIONS="$2"; shift 2 ;;
        --run-name) RUN_NAME="$2"; shift 2 ;;
        --dry-run) DRY_RUN=true; shift ;;
        --max-concurrent) MAX_CONCURRENT="$2"; shift 2 ;;
        --resource-group) RESOURCE_GROUP="$2"; shift 2 ;;
        --acr-name) ACR_NAME="$2"; shift 2 ;;
        --image-tag) IMAGE_TAG="$2"; shift 2 ;;
        --storage-account) STORAGE_ACCOUNT="$2"; shift 2 ;;
        --file-share) FILE_SHARE="$2"; shift 2 ;;
        --container-prefix) CONTAINER_PREFIX="$2"; shift 2 ;;
        --model-backend) MODEL_BACKEND="$2"; shift 2 ;;
        --model-name) MODEL_NAME="$2"; shift 2 ;;
        --max-turns) MAX_TURNS="$2"; shift 2 ;;
        --task-ids) TASK_IDS_OVERRIDE="$2"; shift 2 ;;
        --task-ids-file) TASK_IDS_FILE="$2"; shift 2 ;;
        --no-skip-existing) SKIP_EXISTING=false; shift ;;
        *) echo "Unknown arg: $1"; exit 1 ;;
    esac
done

case "$MODEL_BACKEND" in
    azure_openai)
        MODEL_NAME="${MODEL_NAME:-$DEPLOYMENT}"
        ;;
    codex_cli)
        MODEL_NAME="${MODEL_NAME:-gpt-5.5}"
        if [ "$BENCHMARK" = "swebench_verified" ]; then
            PREPARE_REPAIR_ENV="${PREPARE_REPAIR_ENV:-true}"
        fi
        ;;
    claude_foundry)
        MODEL_NAME="${MODEL_NAME:-opus}"
        ;;
    claude_code)
        MODEL_NAME="${MODEL_NAME:-opus}"
        PREPARE_REPAIR_ENV="${PREPARE_REPAIR_ENV:-true}"
        ;;
    *)
        echo "ERROR: Unsupported --model-backend: $MODEL_BACKEND"
        exit 1
        ;;
esac
PREPARE_REPAIR_ENV="${PREPARE_REPAIR_ENV:-false}"

case "$BENCHMARK" in
    contextbench|swebench_verified) ;;
    *) echo "ERROR: Unsupported --benchmark: $BENCHMARK"; exit 1 ;;
esac

# Extract task IDs from manifest
if [ ! -f "$MANIFEST" ]; then
    echo "ERROR: Manifest not found: $MANIFEST"
    exit 1
fi
if [ -n "$TASK_IDS_FILE" ] && [ ! -f "$TASK_IDS_FILE" ]; then
    echo "ERROR: Task IDs file not found: $TASK_IDS_FILE"
    exit 1
fi

manifest_sha256() {
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | cut -d' ' -f1
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | cut -d' ' -f1
    else
        echo "unknown"
    fi
}

sanitize_container_prefix() {
    python3 - "$1" << 'PYTHON_SCRIPT'
import re
import sys

value = sys.argv[1].lower().replace("_", "-")
value = re.sub(r"[^a-z0-9-]+", "-", value)
value = re.sub(r"-+", "-", value).strip("-")
if not value:
    value = "bench"
if not value[0].isalnum():
    value = "b" + value
print(value[:40].strip("-") or "bench")
PYTHON_SCRIPT
}

# Get git info for reproducibility
GIT_COMMIT=$(git rev-parse HEAD 2>/dev/null || echo "unknown")
GIT_BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "unknown")
GIT_STATUS=$(git status --short 2>/dev/null | head -5 || echo "unknown")
MANIFEST_SHA256=$(manifest_sha256 "$MANIFEST")
if [ -z "$CONTAINER_PREFIX" ]; then
    CONTAINER_PREFIX=$(sanitize_container_prefix "$RUN_NAME")
else
    CONTAINER_PREFIX=$(sanitize_container_prefix "$CONTAINER_PREFIX")
fi

echo "=== Parallel Benchmark Deployment ==="
echo ""
echo "Git commit: $GIT_COMMIT"
echo "Git branch: $GIT_BRANCH"
echo "Benchmark: $BENCHMARK"
echo "Manifest: $MANIFEST"
echo "Manifest SHA256: $MANIFEST_SHA256"
echo "Model backend: $MODEL_BACKEND"
echo "Model: $MODEL_NAME"
echo "Max turns: $MAX_TURNS"
echo "Repair env setup: $PREPARE_REPAIR_ENV"
echo "Run name: $RUN_NAME"
echo "Resource group: $RESOURCE_GROUP"
echo "ACR: $ACR_NAME"
echo "Image: $IMAGE_NAME:$IMAGE_TAG"
echo "Storage account: $STORAGE_ACCOUNT"
echo "File share: $FILE_SHARE"
echo "ACI size: ${ACI_CPU} CPU / ${ACI_MEMORY} GiB"
echo "Container prefix: $CONTAINER_PREFIX"
echo "Skip existing: $SKIP_EXISTING"
echo ""

# Use Python to generate task groups (avoids bash/zsh array compatibility issues)
GROUPS_OUTPUT=$(MANIFEST_PATH="$MANIFEST" TASKS_PER_CONTAINER_VALUE="$TASKS_PER_CONTAINER" TASK_IDS_OVERRIDE="$TASK_IDS_OVERRIDE" TASK_IDS_FILE="$TASK_IDS_FILE" python3 - <<'PYTHON_SCRIPT'
import json
import os

tasks = []
task_ids_override = os.environ.get('TASK_IDS_OVERRIDE', '').strip()
task_ids_file = os.environ.get('TASK_IDS_FILE', '').strip()

if task_ids_file:
    with open(task_ids_file) as f:
        for line in f:
            for value in line.strip().split(','):
                value = value.strip()
                if value:
                    tasks.append(value)
elif task_ids_override:
    for value in task_ids_override.split(','):
        value = value.strip()
        if value:
            tasks.append(value)
else:
    with open(os.environ['MANIFEST_PATH']) as f:
        for line in f:
            try:
                data = json.loads(line)
                tid = data.get('task_id', data.get('instance_id', ''))
                if tid:
                    tasks.append(tid)
            except Exception:
                pass

per_container = int(os.environ['TASKS_PER_CONTAINER_VALUE'])
groups = []
for i in range(0, len(tasks), per_container):
    groups.append(','.join(tasks[i:i+per_container]))

print(f'TOTAL_TASKS={len(tasks)}')
print(f'NUM_GROUPS={len(groups)}')
for i, g in enumerate(groups):
    print(f'GROUP_{i}={g}')
PYTHON_SCRIPT
)

# Parse Python output
eval "$GROUPS_OUTPUT"

echo "Tasks: $TOTAL_TASKS"
echo "Tasks per container: $TASKS_PER_CONTAINER"
echo "Conditions: $CONDITIONS"
if [ -n "$TASK_IDS_OVERRIDE" ] || [ -n "$TASK_IDS_FILE" ]; then
    echo "Task filter: explicit task IDs"
fi

# Build task group array from GROUP_N variables. Avoid the reserved/special
# shell variable name GROUPS, which breaks in some shells.
TASK_GROUPS=()
for ((i=0; i<NUM_GROUPS; i++)); do
    group_var="GROUP_$i"
    TASK_GROUPS+=("${!group_var}")
done
IFS=',' read -ra COND_ARRAY <<< "$CONDITIONS"
NUM_CONDITIONS=${#COND_ARRAY[@]}
TOTAL_CONTAINERS=$((NUM_GROUPS * NUM_CONDITIONS))

for cond in "${COND_ARRAY[@]}"; do
    case "$cond" in
        no_retrieval|bm25_flat|hybrid_flat|bm25_flat_equal_budget|hybrid_flat_equal_budget|graph_pack_no_call|graph_pack_no_line_anchoring|graph_pack_smaller_budget|graph_pack_larger_budget|graph_pack) ;;
        *)
            echo "ERROR: Unsupported condition: $cond"
            exit 1
            ;;
    esac
done

echo "Task groups: $NUM_GROUPS"
echo "Total containers: $TOTAL_CONTAINERS"
echo "Max concurrent: $MAX_CONCURRENT"
echo ""

if [ "$DRY_RUN" = true ]; then
    echo "[DRY RUN] Would deploy $TOTAL_CONTAINERS containers in batches of $MAX_CONCURRENT"
    echo ""
    echo "Containers per condition:"
    for cond in "${COND_ARRAY[@]}"; do
        echo "  $cond: $NUM_GROUPS containers"
    done
    echo ""
    echo "Example container names:"
    echo "  ${CONTAINER_PREFIX}-nr0"
    echo "  ${CONTAINER_PREFIX}-bm0"
    echo "  ${CONTAINER_PREFIX}-hy0"
    echo "  ${CONTAINER_PREFIX}-gn0"
    echo "  ${CONTAINER_PREFIX}-gf0"
    echo ""
    echo "Results would be stored at:"
    echo "  /results/$RUN_NAME/raw/<condition>/group_<id>/"
    echo "  Compact files only: metadata.json, command.txt, task_ids.txt, metrics.jsonl, summary.json, telemetry.jsonl.gz, evaluation_bundles.tar.gz"
    echo ""
    echo "Run metadata:"
    echo "  BENCHMARK=$BENCHMARK"
    echo "  RGP_PREPARE_REPAIR_ENV=$PREPARE_REPAIR_ENV"
    echo "  RGP_CODEX_MODEL_CATALOG_JSON=${RGP_CODEX_MODEL_CATALOG_JSON:-/app/model-catalogs/gpt-5.5-400k.json}"
    echo "  EQUAL_BUDGET_MAX_INJECTED_FILES=$EQUAL_BUDGET_MAX_INJECTED_FILES"
    echo "  EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE=$EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE"
    echo "  git_commit: $GIT_COMMIT"
    echo "  manifest_sha256: $MANIFEST_SHA256"
    exit 0
fi

# Validate environment only for real deployments. Dry runs should remain local
# and safe so container counts can be checked without Azure access or secrets.
case "$MODEL_BACKEND" in
    azure_openai)
        if [ -z "${AZURE_OPENAI_API_KEY:-}" ]; then
            echo "ERROR: AZURE_OPENAI_API_KEY not set"
            exit 1
        fi
        if [ -z "${AZURE_OPENAI_ENDPOINT:-}" ]; then
            echo "ERROR: AZURE_OPENAI_ENDPOINT not set"
            exit 1
        fi
        ;;
    codex_cli)
        if [ -z "${AZURE_OPENAI_API_KEY:-}" ]; then
            echo "ERROR: AZURE_OPENAI_API_KEY not set"
            exit 1
        fi
        if [ -z "${AZURE_OPENAI_ENDPOINT:-}" ] && [ -z "${AZURE_OPENAI_BASE_URL:-}" ]; then
            echo "ERROR: AZURE_OPENAI_ENDPOINT or AZURE_OPENAI_BASE_URL must be set for codex_cli"
            exit 1
        fi
        ;;
    claude_foundry|claude_code)
        if [ -z "${ANTHROPIC_FOUNDRY_API_KEY:-}" ]; then
            echo "ERROR: ANTHROPIC_FOUNDRY_API_KEY not set"
            exit 1
        fi
        if [ -z "${ANTHROPIC_FOUNDRY_BASE_URL:-}" ]; then
            echo "ERROR: ANTHROPIC_FOUNDRY_BASE_URL not set"
            exit 1
        fi
        ;;
esac

if [ "$(az group exists --name "$RESOURCE_GROUP" --output tsv)" != "true" ]; then
    echo "ERROR: Resource group not found: $RESOURCE_GROUP"
    exit 1
fi

# Get ACR credentials
ACR_LOGIN_SERVER=$(az acr show --name "$ACR_NAME" --query loginServer -o tsv)
ACR_USERNAME=$(az acr credential show --name "$ACR_NAME" --query username -o tsv)
ACR_PASSWORD=$(az acr credential show --name "$ACR_NAME" --query "passwords[0].value" -o tsv)

# Get storage key for file share mounting
STORAGE_KEY=$(az storage account keys list --account-name "$STORAGE_ACCOUNT" -g "$RESOURCE_GROUP" --query "[0].value" -o tsv 2>/dev/null || echo "")

if [ -z "$STORAGE_KEY" ]; then
    echo "WARNING: Could not get storage key. Results will be stored in container only."
    echo "         Create file share: az storage share create --name $FILE_SHARE --account-name $STORAGE_ACCOUNT"
    USE_FILE_SHARE=false
else
    USE_FILE_SHARE=true
    echo "Storage: Azure File Share '$FILE_SHARE' will be mounted at /results"
    SHARE_QUOTA=$(az storage share-rm show -g "$RESOURCE_GROUP" --storage-account "$STORAGE_ACCOUNT" --name "$FILE_SHARE" --query shareQuota -o tsv 2>/dev/null || echo "unknown")
    SHARE_USAGE_BYTES=$(az storage share-rm stats -g "$RESOURCE_GROUP" --storage-account "$STORAGE_ACCOUNT" --name "$FILE_SHARE" -o tsv 2>/dev/null || echo "unknown")
    echo "Storage quota GiB: $SHARE_QUOTA"
    echo "Storage used bytes: $SHARE_USAGE_BYTES"
fi
echo ""

# Check if total exceeds max concurrent - warn user
if [ $TOTAL_CONTAINERS -gt $MAX_CONCURRENT ]; then
    echo "WARNING: $TOTAL_CONTAINERS containers requested, will deploy in batches of $MAX_CONCURRENT"
    echo "         This avoids Azure quota/rate limit issues"
    echo ""
fi

# Save local run metadata
LOCAL_RUN_DIR="benchmark_runs/${RUN_NAME}"
mkdir -p "$LOCAL_RUN_DIR"

cat > "$LOCAL_RUN_DIR/RUN_METADATA.md" << EOF
# Benchmark Run: $RUN_NAME

**Date:** $(date -u +%Y-%m-%dT%H:%M:%SZ)
**Git branch:** $GIT_BRANCH
**Git commit:** $GIT_COMMIT
**Benchmark:** $BENCHMARK
**Manifest:** $MANIFEST
**Manifest SHA256:** $MANIFEST_SHA256
**Model backend:** $MODEL_BACKEND
**Model:** $MODEL_NAME
**Max turns:** $MAX_TURNS
**Image:** $IMAGE_NAME:$IMAGE_TAG
**Conditions:** $CONDITIONS
**Container count:** $TOTAL_CONTAINERS
**Tasks per container:** $TASKS_PER_CONTAINER
**Total tasks:** $TOTAL_TASKS

## Git Status
\`\`\`
$GIT_STATUS
\`\`\`

## Commands

Monitor:
\`\`\`bash
az container list -g $RESOURCE_GROUP -o table
\`\`\`

Collect results:
\`\`\`bash
./scripts/collect_benchmark_results.sh $RUN_NAME
\`\`\`

Cleanup:
\`\`\`bash
az container list -g $RESOURCE_GROUP --query "[].name" -o tsv | xargs -r -I{} az container delete -g $RESOURCE_GROUP -n {} --yes --output none
\`\`\`
EOF

cat > "$LOCAL_RUN_DIR/run_config.json" << EOF
{
  "run_name": "$RUN_NAME",
  "date": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "git_branch": "$GIT_BRANCH",
  "git_commit": "$GIT_COMMIT",
  "benchmark": "$BENCHMARK",
  "manifest": "$MANIFEST",
  "manifest_sha256": "$MANIFEST_SHA256",
  "model_backend": "$MODEL_BACKEND",
  "model": "$MODEL_NAME",
  "max_turns": $MAX_TURNS,
  "image_name": "$IMAGE_NAME",
  "image_tag": "$IMAGE_TAG",
  "prepare_repair_env": "$PREPARE_REPAIR_ENV",
  "conditions": "$CONDITIONS",
  "equal_budget_max_injected_files": $EQUAL_BUDGET_MAX_INJECTED_FILES,
  "equal_budget_max_snippets_per_file": $EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE,
  "container_count": $TOTAL_CONTAINERS,
  "tasks_per_container": $TASKS_PER_CONTAINER,
  "total_tasks": $TOTAL_TASKS,
  "max_concurrent": $MAX_CONCURRENT,
  "container_prefix": "$CONTAINER_PREFIX",
  "resource_group": "$RESOURCE_GROUP",
  "storage_account": "$STORAGE_ACCOUNT",
  "file_share": "$FILE_SHARE"
}
EOF

# Copy manifest snapshot
cp "$MANIFEST" "$LOCAL_RUN_DIR/manifest_snapshot.jsonl"

echo "Local run metadata saved to: $LOCAL_RUN_DIR/"
echo ""
mkdir -p "$LOCAL_RUN_DIR/deploy_logs"

# Deploy containers
deploy_container() {
    local name=$1
    local condition=$2
    local condition_label=$3
    local task_ids=$4
    local disable_call=$5
    local group_id=$6
    local disable_line=${7:-false}
    local max_input_tokens=${8:-}
    local max_injected_files=${9:-}
    local max_snippets_per_file=${10:-}
    local disable_local_gate=${11:-false}
    local common_env=(
        "MODEL_BACKEND=$MODEL_BACKEND"
        "MODEL_NAME=$MODEL_NAME"
        "MAX_TURNS=$MAX_TURNS"
        "BENCHMARK=$BENCHMARK"
        "RGP_PREPARE_REPAIR_ENV=$PREPARE_REPAIR_ENV"
        "RGP_CODEX_MODEL_CATALOG_JSON=${RGP_CODEX_MODEL_CATALOG_JSON:-/app/model-catalogs/gpt-5.5-400k.json}"
        "RGP_CODEX_APPROVAL_POLICY=${RGP_CODEX_APPROVAL_POLICY:-never}"
        "RGP_CODEX_FULL_AUTO=${RGP_CODEX_FULL_AUTO:-true}"
        "RGP_CODEX_SANDBOX=${RGP_CODEX_SANDBOX:-workspace-write}"
        "RGP_TEST_ENV_SETUP_TIMEOUT_SECONDS=${RGP_TEST_ENV_SETUP_TIMEOUT_SECONDS:-600}"
        "CONDITION=$condition"
        "CONDITION_LABEL=$condition_label"
        "GROUP_ID=$group_id"
        "MANIFEST=$MANIFEST"
        "TASK_IDS=$task_ids"
        "RUN_NAME=$RUN_NAME"
        "GIT_COMMIT=$GIT_COMMIT"
        "MANIFEST_SHA256=$MANIFEST_SHA256"
        "DISABLE_CALL_EXPANSION=$disable_call"
        "DISABLE_LINE_ANCHORING=$disable_line"
        "DISABLE_LOCAL_RETRIEVAL_GATE=$disable_local_gate"
        "MAX_INPUT_TOKENS=$max_input_tokens"
        "MAX_INJECTED_FILES=$max_injected_files"
        "MAX_SNIPPETS_PER_FILE=$max_snippets_per_file"
        "UPLOAD_TELEMETRY=$UPLOAD_TELEMETRY"
    )
    local secure_env=()

    case "$MODEL_BACKEND" in
        azure_openai|codex_cli)
            common_env+=(
                "AZURE_OPENAI_ENDPOINT=${AZURE_OPENAI_ENDPOINT:-}"
                "AZURE_OPENAI_BASE_URL=${AZURE_OPENAI_BASE_URL:-}"
                "AZURE_OPENAI_DEPLOYMENT=$MODEL_NAME"
                "AZURE_OPENAI_API_VERSION=${AZURE_OPENAI_API_VERSION:-2024-02-15-preview}"
            )
            secure_env+=("AZURE_OPENAI_API_KEY=$AZURE_OPENAI_API_KEY")
            ;;
        claude_foundry|claude_code)
            common_env+=(
                "ANTHROPIC_FOUNDRY_BASE_URL=$ANTHROPIC_FOUNDRY_BASE_URL"
                "ANTHROPIC_DEFAULT_OPUS_MODEL=${ANTHROPIC_DEFAULT_OPUS_MODEL:-claude-opus-4-5}"
                "ANTHROPIC_VERSION=${ANTHROPIC_VERSION:-2023-06-01}"
                "CLAUDE_CODE_USE_FOUNDRY=${CLAUDE_CODE_USE_FOUNDRY:-1}"
                "CLAUDE_CODE_SKIP_FOUNDRY_AUTH=${CLAUDE_CODE_SKIP_FOUNDRY_AUTH:-1}"
            )
            secure_env+=("ANTHROPIC_FOUNDRY_API_KEY=$ANTHROPIC_FOUNDRY_API_KEY")
            ;;
    esac

    if [ "$USE_FILE_SHARE" = true ]; then
        az container create \
            --resource-group "$RESOURCE_GROUP" \
            --name "$name" \
            --image "$ACR_LOGIN_SERVER/$IMAGE_NAME:$IMAGE_TAG" \
            --registry-login-server "$ACR_LOGIN_SERVER" \
            --registry-username "$ACR_USERNAME" \
            --registry-password "$ACR_PASSWORD" \
            --cpu "$ACI_CPU" --memory "$ACI_MEMORY" --os-type Linux \
            --restart-policy Never \
            --azure-file-volume-account-name "$STORAGE_ACCOUNT" \
            --azure-file-volume-account-key "$STORAGE_KEY" \
            --azure-file-volume-share-name "$FILE_SHARE" \
            --azure-file-volume-mount-path /results \
            --environment-variables "${common_env[@]}" \
            --secure-environment-variables "${secure_env[@]}" \
            --no-wait -o none
    else
        az container create \
            --resource-group "$RESOURCE_GROUP" \
            --name "$name" \
            --image "$ACR_LOGIN_SERVER/$IMAGE_NAME:$IMAGE_TAG" \
            --registry-login-server "$ACR_LOGIN_SERVER" \
            --registry-username "$ACR_USERNAME" \
            --registry-password "$ACR_PASSWORD" \
            --cpu "$ACI_CPU" --memory "$ACI_MEMORY" --os-type Linux \
            --restart-policy Never \
            --environment-variables "${common_env[@]}" \
            --secure-environment-variables "${secure_env[@]}" \
            --no-wait -o none
    fi
}

container_exists() {
    local name=$1
    az container show \
        --resource-group "$RESOURCE_GROUP" \
        --name "$name" \
        --query name \
        -o tsv >/dev/null 2>&1
}

wait_for_batch() {
    local batch_label=$1
    shift
    local entries=("$@")
    local failures=0
    local entry pid name log_file

    for entry in "${entries[@]}"; do
        IFS='|' read -r pid name log_file <<< "$entry"
        if wait "$pid"; then
            echo "  Created $name"
        else
            failures=$((failures + 1))
            echo "  FAILED $name (see $log_file)"
            if [ -f "$log_file" ]; then
                tail -40 "$log_file" | sed 's/^/    /'
            fi
        fi
    done

    if [ "$failures" -ne 0 ]; then
        echo ""
        echo "ERROR: $failures container create request(s) failed in $batch_label"
        echo "Fix the Azure error above, then rerun the same command."
        echo "Existing containers for this run will be skipped automatically."
        exit 1
    fi
}

echo "Deploying $TOTAL_CONTAINERS containers..."

# Build list of all containers to deploy
DEPLOY_QUEUE=()
for cond in "${COND_ARRAY[@]}"; do
    max_injected_files=""
    max_snippets_per_file=""
    disable_local_gate="false"
    case $cond in
        no_retrieval)
            cond_short="nr"
            actual_cond="no_retrieval"
            cond_label="no_retrieval"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            ;;
        bm25_flat)
            cond_short="bm"
            actual_cond="bm25_flat"
            cond_label="bm25_flat"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            ;;
        hybrid_flat)
            cond_short="hy"
            actual_cond="hybrid_flat"
            cond_label="hybrid_flat"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            ;;
        bm25_flat_equal_budget)
            cond_short="be"
            actual_cond="bm25_flat"
            cond_label="bm25_flat_equal_budget"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            max_injected_files="$EQUAL_BUDGET_MAX_INJECTED_FILES"
            max_snippets_per_file="$EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE"
            disable_local_gate="true"
            ;;
        hybrid_flat_equal_budget)
            cond_short="he"
            actual_cond="hybrid_flat"
            cond_label="hybrid_flat_equal_budget"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            max_injected_files="$EQUAL_BUDGET_MAX_INJECTED_FILES"
            max_snippets_per_file="$EQUAL_BUDGET_MAX_SNIPPETS_PER_FILE"
            disable_local_gate="true"
            ;;
        graph_pack_no_call)
            cond_short="gn"
            actual_cond="graph_pack"
            cond_label="graph_pack_no_call"
            disable="true"
            disable_line="false"
            max_input_tokens=""
            ;;
        graph_pack_no_line_anchoring)
            cond_short="gl"
            actual_cond="graph_pack"
            cond_label="graph_pack_no_line_anchoring"
            disable="false"
            disable_line="true"
            max_input_tokens=""
            ;;
        graph_pack_smaller_budget)
            cond_short="gs"
            actual_cond="graph_pack"
            cond_label="graph_pack_smaller_budget"
            disable="false"
            disable_line="false"
            max_input_tokens="$GRAPH_PACK_SMALLER_BUDGET_TOKENS"
            ;;
        graph_pack_larger_budget)
            cond_short="gb"
            actual_cond="graph_pack"
            cond_label="graph_pack_larger_budget"
            disable="false"
            disable_line="false"
            max_input_tokens="$GRAPH_PACK_LARGER_BUDGET_TOKENS"
            ;;
        graph_pack)
            cond_short="gf"
            actual_cond="graph_pack"
            cond_label="graph_pack"
            disable="false"
            disable_line="false"
            max_input_tokens=""
            ;;
        *)
            echo "Unknown condition: $cond"
            exit 1
            ;;
    esac

    for i in "${!TASK_GROUPS[@]}"; do
        container_name="${CONTAINER_PREFIX}-${cond_short}${i}"
        # Format: name|actual_cond|cond_label|tasks|disable_call|group_id|disable_line|max_input_tokens|max_injected_files|max_snippets_per_file|disable_local_gate
        DEPLOY_QUEUE+=("$container_name|$actual_cond|$cond_label|${TASK_GROUPS[$i]}|$disable|$i|$disable_line|$max_input_tokens|$max_injected_files|$max_snippets_per_file|$disable_local_gate")
    done
done

# Deploy in batches
batch_num=0
deployed=0
skipped=0
batch_entries=()
for entry in "${DEPLOY_QUEUE[@]}"; do
    IFS='|' read -r name cond cond_label tasks disable group_id disable_line max_input_tokens max_injected_files max_snippets_per_file disable_local_gate <<< "$entry"

    if container_exists "$name"; then
        if [ "$SKIP_EXISTING" = true ]; then
            echo "  Skipping existing $name ($cond_label, group $group_id)"
            skipped=$((skipped + 1))
            continue
        fi
        echo "ERROR: Container already exists: $name"
        echo "Use a new --run-name/--container-prefix, delete old containers, or omit --no-skip-existing."
        exit 1
    fi

    log_file="$LOCAL_RUN_DIR/deploy_logs/${name}.log"
    deploy_container "$name" "$cond" "$cond_label" "$tasks" "$disable" "$group_id" "$disable_line" "$max_input_tokens" "$max_injected_files" "$max_snippets_per_file" "$disable_local_gate" >"$log_file" 2>&1 &
    pid=$!
    batch_entries+=("$pid|$name|$log_file")
    echo "  Started create request for $name ($cond_label, group $group_id)"
    ((deployed += 1))

    # If we've hit max concurrent, wait for batch to finish
    if [ $((deployed % MAX_CONCURRENT)) -eq 0 ]; then
        ((batch_num += 1))
        echo ""
        echo "Batch $batch_num complete ($deployed/$TOTAL_CONTAINERS). Waiting for containers to start..."
        wait_for_batch "batch $batch_num" "${batch_entries[@]}"
        batch_entries=()
        sleep 5  # Brief pause to avoid rate limiting
        echo "Continuing with next batch..."
        echo ""
    fi
done

# Wait for final batch
if [ "${#batch_entries[@]}" -gt 0 ]; then
    ((batch_num += 1))
    echo ""
    echo "Final batch $batch_num complete ($deployed/$TOTAL_CONTAINERS). Waiting for containers to start..."
    wait_for_batch "final batch $batch_num" "${batch_entries[@]}"
fi

echo ""
echo "=== Deployment requests complete ==="
echo "Started new containers: $deployed"
echo "Skipped existing containers: $skipped"
echo "Expected total containers for run: $TOTAL_CONTAINERS"
echo ""
echo "Results will be stored at:"
echo "  Azure: /results/$RUN_NAME/raw/<condition>/group_<id>/"
echo "  Local: $LOCAL_RUN_DIR/"
echo ""
echo "Monitor:"
echo "  az container list -g $RESOURCE_GROUP --query \"[?starts_with(name, '$CONTAINER_PREFIX-')].{name:name,state:containers[0].instanceView.currentState.state,exitCode:containers[0].instanceView.currentState.exitCode}\" -o table"
echo ""
echo "Check status:"
echo "  for n in \$(az container list -g $RESOURCE_GROUP --query \"[?starts_with(name, '$CONTAINER_PREFIX-')].name\" -o tsv); do"
echo "    echo \"\$n: \$(az container show -g $RESOURCE_GROUP -n \$n --query 'containers[0].instanceView.currentState.state' -o tsv)\""
echo "  done"
echo ""
echo "When complete, collect results:"
echo "  ./scripts/collect_benchmark_results.sh $RUN_NAME"
echo ""
echo "Cleanup containers:"
echo "  az container list -g $RESOURCE_GROUP --query \"[?starts_with(name, '$CONTAINER_PREFIX-')].name\" -o tsv | xargs -r -I{} az container delete -g $RESOURCE_GROUP -n {} --yes --output none"

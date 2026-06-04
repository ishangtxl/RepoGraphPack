# GPT-5.5 Codex CLI 100-Task Paired Repair Run Package

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair100_paired_v1`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider/model: Azure OpenAI `gpt-5.5`
- Conditions: `bm25_flat, hybrid_flat, graph_pack_no_call, graph_pack`
- Task count: `100`
- Source manifest: `manifests/contextbench_verified_python.jsonl`
- Frozen manifest: `manifests/repair_slice_100.jsonl`
- Task ID file: `manifests/repair_slice_100_task_ids.txt`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Execution Shape

- Tasks per container: `5`
- Task groups: `20`
- Conditions: `4`
- Total containers: `80`
- Max concurrent create requests: `10`

## Codex Settings

- `RGP_CODEX_FULL_AUTO=true`
- `RGP_CODEX_APPROVAL_POLICY=never`
- `RGP_CODEX_SANDBOX=workspace-write`
- No manual task-specific intervention after seeing failures.

## Selection Rule

Include all 25 tasks from `repair_slice_25` first, then fill with the earliest remaining tasks from `contextbench_verified_python.jsonl` until 100 total.

## Launch Command

```bash
AZURE_OPENAI_BASE_URL="https://amuly-mh65e9uu-eastus2.cognitiveservices.azure.com/openai/v1" \
AZURE_OPENAI_DEPLOYMENT="gpt-5.5" \
RGP_CODEX_FULL_AUTO=true \
RGP_CODEX_APPROVAL_POLICY=never \
RGP_CODEX_SANDBOX=workspace-write \
./scripts/deploy_parallel_benchmark.sh \
  --benchmark swebench_verified \
  --manifest manifests/contextbench_verified_python.jsonl \
  --task-ids-file manifests/repair_slice_100_task_ids.txt \
  --conditions bm25_flat,hybrid_flat,graph_pack_no_call,graph_pack \
  --run-name 20260507_swebench_verified_codex_cli_gpt55_repair100_paired_v1 \
  --container-prefix gpt55-codex-repair100-paired-v1 \
  --model-backend codex_cli \
  --model-name gpt-5.5 \
  --image-tag gpt55-codex-repair25-v2 \
  --tasks-per-container 5 \
  --max-concurrent 10
```

## Status

`ready_to_launch`.

## Collected Result

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 56/100 | 0.5600 | [0.4623, 0.6533] | 100/100 | 69/100 | 100/100 | 122032.69 | 1256.34 | 747.61 |
| `hybrid_flat` | 53/100 | 0.5300 | [0.4329, 0.6249] | 100/100 | 62/100 | 100/100 | 127022.92 | 1196.84 | 748.83 |
| `graph_pack_no_call` | 78/100 | 0.7800 | [0.6893, 0.8500] | 100/100 | 87/100 | 100/100 | 302458.29 | 2706.95 | 1982.42 |
| `graph_pack` | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 287823.19 | 2641.90 | 1990.12 |

Gate decision: `pass_paired_100_validity`.

# GPT-5.5 Codex CLI 25-Task Paired Baseline Run Package

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair25_baselines_v1`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Conditions launched here: `bm25_flat, hybrid_flat, graph_pack_no_call`
- Reused comparison condition: `graph_pack` from `20260507_swebench_verified_codex_cli_gpt55_repair25_v2`
- Task count: `25`
- Manifest SHA256: `28b0b9fd14f7fb6ee30a04da17946c30b7315f908b27de98929105bacd7f1bed`
- Image tag: `gpt55-codex-repair25-v2`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Codex Settings

- `RGP_CODEX_FULL_AUTO=true`
- `RGP_CODEX_APPROVAL_POLICY=never`
- `RGP_CODEX_SANDBOX=workspace-write`
- No manual task-specific intervention after seeing failures.

## Task IDs

- `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e` (pydata/xarray)
- `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d` (scikit-learn/scikit-learn)
- `SWE-Bench-Verified__python__maintenance__bugfix__dded0f96` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__28ed0b77` (sphinx-doc/sphinx)
- `SWE-Bench-Verified__python__maintenance__bugfix__96afaad2` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__681ea2b6` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__90532e38` (pydata/xarray)
- `SWE-Bench-Verified__python__maintenance__bugfix__1ce4c38e` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__20eb5bc8` (pydata/xarray)
- `SWE-Bench-Verified__python__maintenance__bugfix__46dc77a5` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__42ae5e9f` (matplotlib/matplotlib)
- `SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd` (pallets/flask)
- `SWE-Bench-Verified__python__maintenance__bugfix__1eaeabf4` (sympy/sympy)
- `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a` (sphinx-doc/sphinx)
- `SWE-Bench-Verified__python__maintenance__bugfix__deb49033` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__71f348da` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__1d90db61` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__e5a3bf2a` (astropy/astropy)
- `SWE-Bench-Verified__python__maintenance__bugfix__93721db4` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__1a760e52` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__55a3ef80` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__9a05fe0c` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__2d5d4dcd` (django/django)
- `SWE-Bench-Verified__python__maintenance__bugfix__12d848d7` (django/django)

## Launch Command

```bash
AZURE_OPENAI_BASE_URL="https://amuly-mh65e9uu-eastus2.cognitiveservices.azure.com/openai/v1" \
AZURE_OPENAI_DEPLOYMENT="gpt-5.5" \
RGP_CODEX_FULL_AUTO=true \
RGP_CODEX_APPROVAL_POLICY=never \
RGP_CODEX_SANDBOX=workspace-write \
./scripts/deploy_parallel_benchmark.sh \
  --benchmark swebench_verified \
  --manifest manifests/repair_slice_25.jsonl \
  --conditions bm25_flat,hybrid_flat,graph_pack_no_call \
  --run-name 20260507_swebench_verified_codex_cli_gpt55_repair25_baselines_v1 \
  --container-prefix gpt55-codex-repair25-base-v1 \
  --model-backend codex_cli \
  --model-name gpt-5.5 \
  --image-tag gpt55-codex-repair25-v2 \
  --tasks-per-container 1 \
  --max-concurrent 5
```

## Status

`ready_to_launch`. This package was written before launching Azure containers. After collection, update the summary and generate the paired comparison report.

## Collected Result

| Condition | Resolved / 25 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 22/25 | 0.8800 | [0.7004, 0.9583] | 25/25 | 25/25 | 25/25 | 336080.12 | 3220.64 | 870.84 |
| `hybrid_flat` | 22/25 | 0.8800 | [0.7004, 0.9583] | 25/25 | 25/25 | 25/25 | 351144.96 | 3445.64 | 872.84 |
| `graph_pack_no_call` | 23/25 | 0.9200 | [0.7503, 0.9778] | 25/25 | 25/25 | 25/25 | 324211.52 | 3112.28 | 2136.40 |

Gate decision: `pass_baseline_run_validity`.

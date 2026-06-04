# SWE-bench Verified Codex GPT-5.5 Repair100 Paired Comparison

## Run Contract

- Source run: `20260507_swebench_verified_codex_cli_gpt55_repair100_paired_v1`
- Benchmark: `swebench_verified`
- Backend/model: `codex_cli` + Azure OpenAI `gpt-5.5`
- Task file: `run_data/manifests/20260507_swebench_verified_codex_cli_gpt55_repair100_task_ids.txt`
- Conditions: `bm25_flat`, `hybrid_flat`, `graph_pack_no_call`, `graph_pack`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI: `codex-cli 0.128.0`
- Codex policy: `full_auto=true`, `approval_policy=never`, `sandbox=workspace-write`
- No manual task-specific intervention after failures.

## Pass@1 Summary

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles | Telemetry | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 56/100 | 0.5600 | [0.4623, 0.6533] | 100/100 | 69/100 | 100/100 | 100/100 | 100/100 | 122032.69 | 1256.34 | 747.61 |
| `hybrid_flat` | 53/100 | 0.5300 | [0.4329, 0.6249] | 100/100 | 62/100 | 100/100 | 100/100 | 100/100 | 127022.92 | 1196.84 | 748.83 |
| `graph_pack_no_call` | 78/100 | 0.7800 | [0.6893, 0.8500] | 100/100 | 87/100 | 100/100 | 100/100 | 100/100 | 302458.29 | 2706.95 | 1982.42 |
| `graph_pack` | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 100/100 | 100/100 | 287823.19 | 2641.90 | 1990.12 |

## Validity Wording

- `patch_nonempty = 100/100` for all four conditions.
- `tests_recorded = 100/100` for all four conditions.
- `eval_bundle_saved = 100/100` and `telemetry_saved = 100/100` for all four conditions.
- `patch_applied` is **not** a completeness gate and is not 100/100: `bm25_flat=69/100`, `hybrid_flat=62/100`, `graph_pack_no_call=87/100`, `graph_pack=90/100`. It is reported as an outcome/diagnostic count.

## Paired Wins/Losses And Sign Tests Vs graph_pack

| Baseline | graph_pack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Discordant Pairs | Exact Two-Sided p | Interpretation |
|---|---:|---:|---:|---:|---:|---:|---|
| `bm25_flat` | 34 | 9 | 47 | 10 | 43 | 0.00017016 | `significant_graph_pack_gain` |
| `hybrid_flat` | 36 | 8 | 45 | 11 | 44 | 0.00002545 | `significant_graph_pack_gain` |
| `graph_pack_no_call` | 6 | 3 | 75 | 16 | 9 | 0.50781250 | `no_significant_difference` |

## Token Efficiency

| Condition | Resolved / 1M Input Tokens | Resolved / 1M Input+Output Tokens | Resolved / 1M Injected Tokens Est |
|---|---:|---:|---:|
| `bm25_flat` | 4.5889 | 4.5422 | 749.05 |
| `hybrid_flat` | 4.1725 | 4.1335 | 707.77 |
| `graph_pack_no_call` | 2.5789 | 2.5560 | 393.46 |
| `graph_pack` | 2.8142 | 2.7886 | 407.01 |

## Failure Categories

### `bm25_flat`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 31 |
| `python_version_compatibility_failure` | 1 |
| `repair_env_failure` | 1 |
| `resolved` | 56 |
| `test_failure_after_valid_env` | 11 |

### `hybrid_flat`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 38 |
| `python_version_compatibility_failure` | 1 |
| `repair_env_failure` | 1 |
| `resolved` | 53 |
| `test_dependency_failure` | 1 |
| `test_failure_after_valid_env` | 6 |

### `graph_pack_no_call`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 13 |
| `python_version_compatibility_failure` | 1 |
| `resolved` | 78 |
| `test_dependency_failure` | 1 |
| `test_failure_after_valid_env` | 7 |

### `graph_pack`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 10 |
| `python_version_compatibility_failure` | 1 |
| `repair_env_failure` | 1 |
| `resolved` | 81 |
| `test_dependency_failure` | 1 |
| `test_failure_after_valid_env` | 6 |

## Paper Interpretation

- `graph_pack` gives a strong Pass@1 gain over flat retrieval baselines on this paired 100-task SWE-bench Verified slice: `81/100` vs `56/100` for BM25 and `53/100` for hybrid.
- Paired exact sign tests over discordant tasks support the flat-baseline gains: `p=0.00017016` vs BM25 and `p=0.00002545` vs hybrid.
- There is no strong paired evidence yet that call expansion improves repair Pass@1 over the no-call graph ablation: `graph_pack=81/100`, `graph_pack_no_call=78/100`, paired `p=0.50781250`. The no-call ablation is strong and must be discussed honestly.
- The paper can claim downstream repair improvement over flat baselines for this 100-task slice, but should avoid claiming call expansion is repair-critical until larger or targeted ablations support it.

## Gate Decision

`pass_paired_100_validity`

All four conditions have 100 evaluation bundles, telemetry rows, nonempty patches, recorded patch-application outcomes, and recorded test commands. Pass@1 is computed as resolved / 100 for each condition. `patch_applied` is reported as an outcome count, not as an exclusion filter.

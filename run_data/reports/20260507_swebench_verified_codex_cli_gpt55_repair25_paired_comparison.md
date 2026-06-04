# SWE-bench Verified Codex GPT-5.5 Repair25 Paired Comparison

## Run Contract

- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider/model: Azure OpenAI `gpt-5.5`
- Task set: `manifests/repair_slice_25.jsonl`
- Baseline run: `20260507_swebench_verified_codex_cli_gpt55_repair25_baselines_v1`
- Reused graph_pack run: `20260507_swebench_verified_codex_cli_gpt55_repair25_v2`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI: `codex-cli 0.128.0`
- Codex policy: `full_auto=true`, `approval_policy=never`, `sandbox=workspace-write`
- No manual task-specific intervention after failures.

## Pass@1 Summary

| Condition | Resolved / 25 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Telemetry Saved | Eval Bundles | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 22/25 | 0.8800 | [0.7004, 0.9583] | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 | 336080.12 | 3220.64 | 870.84 |
| `hybrid_flat` | 22/25 | 0.8800 | [0.7004, 0.9583] | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 | 351144.96 | 3445.64 | 872.84 |
| `graph_pack_no_call` | 23/25 | 0.9200 | [0.7503, 0.9778] | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 | 324211.52 | 3112.28 | 2136.40 |
| `graph_pack` | 23/25 | 0.9200 | [0.7503, 0.9778] | 25/25 | 25/25 | 25/25 | 25/25 | 25/25 | 331963.68 | 3088.80 | 2202.16 |

## Token Efficiency

| Condition | Resolved / 1M Input Tokens | Resolved / 1M Input+Output Tokens | Resolved / 1M Injected Tokens Est |
|---|---:|---:|---:|
| `bm25_flat` | 2.6184 | 2.5936 | 1010.52 |
| `hybrid_flat` | 2.5061 | 2.4817 | 1008.20 |
| `graph_pack_no_call` | 2.8377 | 2.8107 | 430.63 |
| `graph_pack` | 2.7714 | 2.7458 | 417.77 |

Note: `long_context` / tool-only agent baselines are not included here because this ACI Codex path currently supports `bm25_flat`, `hybrid_flat`, `graph_pack_no_call`, and `graph_pack` for this manifest.

## Paired Wins/Losses vs graph_pack

| Baseline | graph_pack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Missing Pair |
|---|---:|---:|---:|---:|---:|
| `bm25_flat` | 1 | 0 | 22 | 2 | 0 |
| `hybrid_flat` | 1 | 0 | 22 | 2 | 0 |
| `graph_pack_no_call` | 0 | 0 | 23 | 2 | 0 |

## Failure Categories

### `bm25_flat`

| Category | Count |
|---|---:|
| `python_version_compatibility_failure` | 1 |
| `resolved` | 22 |
| `test_failure_after_valid_env` | 2 |

### `hybrid_flat`

| Category | Count |
|---|---:|
| `python_version_compatibility_failure` | 1 |
| `resolved` | 22 |
| `test_failure_after_valid_env` | 2 |

### `graph_pack_no_call`

| Category | Count |
|---|---:|
| `python_version_compatibility_failure` | 1 |
| `resolved` | 23 |
| `test_failure_after_valid_env` | 1 |

### `graph_pack`

| Category | Count |
|---|---:|
| `python_version_compatibility_failure` | 1 |
| `resolved` | 23 |
| `test_failure_after_valid_env` | 1 |

## Per-Task Outcomes

| Task ID | bm25 | hybrid | no-call | graph_pack | graph vs bm25 | graph vs hybrid | graph vs no-call |
|---|---:|---:|---:|---:|---|---|---|
| `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d` | 0 | 0 | 0 | 0 | `tie_unresolved` | `tie_unresolved` | `tie_unresolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__dded0f96` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__28ed0b77` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__96afaad2` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__681ea2b6` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__90532e38` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1ce4c38e` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__20eb5bc8` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__46dc77a5` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__42ae5e9f` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1eaeabf4` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a` | 0 | 0 | 0 | 0 | `tie_unresolved` | `tie_unresolved` | `tie_unresolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__deb49033` | 0 | 0 | 1 | 1 | `graph_pack_win` | `graph_pack_win` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__71f348da` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1d90db61` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__e5a3bf2a` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__93721db4` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1a760e52` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__55a3ef80` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__9a05fe0c` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__2d5d4dcd` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__12d848d7` | 1 | 1 | 1 | 1 | `tie_resolved` | `tie_resolved` | `tie_resolved` |

## Gate Decision

`pass_paired_baseline_validity`

All four conditions have 25 evaluation bundles, telemetry rows, nonempty patches, applied patches, and recorded test commands. Pass@1 is computed as resolved / 25 for each condition.

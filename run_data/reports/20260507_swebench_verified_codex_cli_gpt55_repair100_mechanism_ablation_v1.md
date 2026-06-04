# Repair100 Mechanism Ablation v1

## Scope

This report explains supported GraphPack mechanisms on the frozen 100-task SWE-bench Verified repair slice using Codex CLI + Azure OpenAI gpt-5.5. It uses the same rebuilt image for `graph_pack`, `graph_pack_no_call`, and the three newly exposed ablations to avoid image/version confounds.

- Task IDs: `run_data/manifests/20260507_swebench_verified_codex_cli_gpt55_repair100_task_ids.txt`
- Benchmark: `swebench_verified`
- Backend/model: `codex_cli` + Azure OpenAI `gpt-5.5`
- Image: `repo-graph-pack-benchmark:gpt55-codex-mechanism-ablation-v1`
- Image digest: `sha256:4f713776c4c78d0ca8d43b74e957760e03959e463d9019ded2533f77f4866e25`
- Pass@1 contract: one first repair attempt per task; no manual task-specific intervention; official harness resolved/unresolved result.

## Supported And Unsupported Ablations

| Requested condition | Status | Treatment |
|---|---|---|
| `graph_pack` | supported | rerun same image as full baseline |
| `graph_pack_no_call` | supported | rerun same image with call expansion disabled |
| `graph_pack_no_line_anchoring` | supported | new run with line anchoring disabled |
| `graph_pack_smaller_budget` | supported | new run with `MAX_INPUT_TOKENS=4000` |
| `graph_pack_larger_budget` | supported | new run with `MAX_INPUT_TOKENS=16000` |
| `graph_pack_no_tests` | unsupported | not run; not faked |
| `graph_pack_no_import_edges` | unsupported | not run; not faked |
| `graph_pack_no_ast_symbols` | unsupported | not run; not faked |

## Pass@1 Results

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Avg Input Tok | Avg Output Tok | Avg Injected Tok |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| `graph_pack` | 91/100 | 0.91 | [0.838, 0.952] | 100/100 | 100/100 | 100/100 | 364479 | 3348 | 1990 |
| `graph_pack_no_call` | 90/100 | 0.90 | [0.826, 0.945] | 100/100 | 100/100 | 100/100 | 373084 | 3368 | 1982 |
| `graph_pack_no_line_anchoring` | 86/100 | 0.86 | [0.779, 0.915] | 100/100 | 96/100 | 100/100 | 312925 | 2886 | 1986 |
| `graph_pack_smaller_budget` | 83/100 | 0.83 | [0.745, 0.891] | 100/100 | 95/100 | 100/100 | 335492 | 3037 | 1990 |
| `graph_pack_larger_budget` | 80/100 | 0.80 | [0.711, 0.867] | 100/100 | 91/100 | 100/100 | 294112 | 2619 | 1990 |

## Paired Wins/Losses Vs Full GraphPack

| Comparison | GraphPack Wins | Other Wins | Ties Resolved | Ties Unresolved | Exact Sign-Test p |
|---|---:|---:|---:|---:|---:|
| `graph_pack` vs `graph_pack_no_call` | 1 | 0 | 90 | 9 | 1.000000 |
| `graph_pack` vs `graph_pack_no_line_anchoring` | 5 | 0 | 86 | 9 | 0.062500 |
| `graph_pack` vs `graph_pack_smaller_budget` | 8 | 0 | 83 | 9 | 0.007812 |
| `graph_pack` vs `graph_pack_larger_budget` | 11 | 0 | 80 | 9 | 0.000977 |

## Failure Categories

### `graph_pack`
- resolved: 91
- test_failure_after_valid_env: 7
- repair_env_failure: 1
- test_dependency_failure: 1

### `graph_pack_no_call`
- resolved: 90
- test_failure_after_valid_env: 8
- repair_env_failure: 1
- test_dependency_failure: 1

### `graph_pack_no_line_anchoring`
- resolved: 86
- test_failure_after_valid_env: 8
- patch_apply_failure: 4
- repair_env_failure: 1
- test_dependency_failure: 1

### `graph_pack_smaller_budget`
- resolved: 83
- test_failure_after_valid_env: 10
- patch_apply_failure: 5
- repair_env_failure: 1
- test_dependency_failure: 1

### `graph_pack_larger_budget`
- resolved: 80
- patch_apply_failure: 9
- test_failure_after_valid_env: 9
- repair_env_failure: 1
- test_dependency_failure: 1

## Interpretation

- The same-image full `graph_pack` run reached 91/100, and `graph_pack_no_call` reached 90/100. This reinforces the earlier finding that call expansion has weak/no evidence as the repair driver on this 100-task slice.
- Disabling line anchoring produced 86/100, a 5-task drop versus same-image full `graph_pack`; this suggests snippet/line targeting contributes to repair success, but should be treated as moderate evidence rather than proof of causality.
- The smaller-budget run reached 83/100 and the larger-budget run reached 80/100. More injected budget did not improve Pass@1 here, so the graph win is not simply explained by adding more context tokens.
- The requested no-tests, no-import-edges, and no-AST-symbol ablations remain unsupported by the harness and are explicitly not reported as results.

## Validity

- all_expected_tasks_present: True
- all_eval_bundles_saved: True
- all_telemetry_saved: True
- all_patches_nonempty: True
- all_patch_application_recorded: True
- all_tests_recorded: True
- infrastructure_failures: 0

## Artifacts

- Summary JSON: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_mechanism_ablation_v1.json`
- Per-task CSV: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_mechanism_ablation_v1_per_task.csv`
- Same-image baseline reports: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_mechanism_baselines_v1/reports/`
- New ablation reports: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_mechanism_ablation_v1/reports/`

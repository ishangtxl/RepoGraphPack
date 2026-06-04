# GraphPack Repair100 Replicate Stability

## Purpose

This packet estimates run-to-run variance for `graph_pack` on the frozen 100-task SWE-bench Verified repair slice using the paired-result image and configuration. It should be used as a reproducibility appendix, not as a replacement for the paired baseline table unless the flat baselines are rerun under the same replicate protocol.

## Frozen Setup

- Benchmark: `swebench_verified`
- Condition: `graph_pack`
- Backend: `codex_cli`
- Provider/model: `Azure OpenAI` `gpt-5.5`
- Frozen task IDs: `run_data/manifests/20260507_swebench_verified_codex_cli_gpt55_repair100_task_ids.txt` (100 tasks)
- Image tag: `gpt55-codex-repair25-v2`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex settings: `RGP_CODEX_FULL_AUTO=true`, `RGP_CODEX_APPROVAL_POLICY=never`, `RGP_CODEX_SANDBOX=workspace-write`
- Max turns: `20`
- Context budget: default graph_pack budget, same as paired run

## Replicate Results

| Run | Resolved | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles | Telemetry | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `replicate_v1` | 91/100 | 0.91 | [0.838, 0.952] | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 | 348360 | 3208 | 1990 |
| `replicate_v2` | 90/100 | 0.90 | [0.826, 0.945] | 100/100 | 100/100 | 100/100 | 100/100 | 100/100 | 381683 | 3331 | 1990 |
| `replicate_v3` | 88/100 | 0.88 | [0.802, 0.930] | 100/100 | 98/100 | 100/100 | 100/100 | 100/100 | 359981 | 3218 | 1990 |

## Aggregate Variance

- Mean Pass@1: `0.8967` (89.67/100)
- Sample std dev: `0.0153` Pass@1 points (1.53 tasks)
- Min/max: `88/100` to `91/100`
- Range: `3` tasks

## Validity Gates

| Run | Summary JSON | Metadata JSON | Metrics JSONL | Telemetry Archives | Eval Archives | Extracted Eval Bundles | Extracted Context Reports |
|---|---:|---:|---:|---:|---:|---:|---:|
| `replicate_v1` | 20 | 20 | 20 | 20 | 20 | 100 | 100 |
| `replicate_v2` | 20 | 20 | 20 | 20 | 20 | 100 | 100 |
| `replicate_v3` | 20 | 20 | 20 | 20 | 20 | 100 | 100 |

All three runs have 100 extracted evaluation bundles and 100 extracted context reports. The telemetry/evaluation archives are stored per container group, so the expected archive count is 20 per run.

## Codex Return Codes

| Run | Return Code Distribution | Failure Categories |
|---|---|---|
| `replicate_v1` | 0: 98, 1: 2 | repair_env_failure: 1, resolved: 91, test_dependency_failure: 1, test_failure_after_valid_env: 7 |
| `replicate_v2` | 0: 98, 1: 2 | repair_env_failure: 1, resolved: 90, test_dependency_failure: 1, test_failure_after_valid_env: 8 |
| `replicate_v3` | 0: 96, 1: 4 | patch_apply_failure: 2, repair_env_failure: 1, resolved: 88, test_dependency_failure: 1, test_failure_after_valid_env: 8 |

## Per-Task Stability

- Unstable across the three replicates: `7` tasks
- Stable resolved in all three replicates: `85` tasks
- Stable unresolved in all three replicates: `8` tasks
- Overlap with the 10 audit flip tasks: `2` tasks

| Task ID | Replicate Pattern | Paired v1 | Mechanism v1 | Audit Flip? |
|---|---:|---:|---:|---:|
| `SWE-Bench-Verified__python__maintenance__bugfix__deb49033` | `101` | False | True | True |
| `SWE-Bench-Verified__python__maintenance__bugfix__2d5d4dcd` | `110` | True | True | False |
| `SWE-Bench-Verified__python__maintenance__bugfix__986c9e85` | `110` | False | True | True |
| `SWE-Bench-Verified__python__maintenance__bugfix__ee10f0e4` | `101` | True | True | False |
| `SWE-Bench-Verified__python__maintenance__bugfix__227490c2` | `110` | True | True | False |
| `SWE-Bench-Verified__python__maintenance__bugfix__a5ec0eec` | `110` | True | True | False |
| `SWE-Bench-Verified__python__maintenance__bugfix__8f9e4358` | `011` | False | False | False |

Full per-task stability CSV: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicates_per_task_stability.csv`

## Relationship To 81/100 And 91/100

- Original paired graph_pack result: `81/100`.
- Mechanism-run graph_pack rerun: `91/100`.
- Frozen paired-image replicates: `91/100`, `90/100`, `88/100`.

| Comparison | 0 -> 1 vs comparison | 1 -> 0 vs comparison |
|---|---:|---:|
| Paired v1 to `replicate_v1` | 10 | 0 |
| Paired v1 to `replicate_v2` | 10 | 1 |
| Paired v1 to `replicate_v3` | 10 | 3 |
| Mechanism v1 to `replicate_v1` | 0 | 0 |
| Mechanism v1 to `replicate_v2` | 1 | 2 |
| Mechanism v1 to `replicate_v3` | 1 | 4 |

## Interpretation

- The three frozen-image replicates cluster high: mean `89.67/100`, sample std dev `1.53` tasks, range `88-91`.
- The earlier `91/100` mechanism-run score is consistent with these frozen-image replicates, so image drift is not the main explanation for the `81 -> 91` swing.
- The original paired run at `81/100` is a low outlier relative to the replicate distribution. The most likely explanation is Codex/agent nondeterminism or transient runtime behavior, not a deterministic retrieval change.
- For paper hygiene, keep the original paired `81/100` in the main flat-baseline comparison unless BM25/hybrid/no-call are also replicated. Add this replicate analysis as a reproducibility appendix and optionally report `graph_pack` replicate mean/std separately.
- Do not mix `81/100` and `91/100` as one point estimate without explaining the replicate protocol.

## Artifacts

- Summary JSON: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicates.json`
- Per-task stability CSV: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicates_per_task_stability.csv`
- Source benchmark reports:
  - `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicate_v1/reports/benchmark_report.md`
  - `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicate_v2/reports/benchmark_report.md`
  - `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_graph_pack_replicate_v3/reports/benchmark_report.md`

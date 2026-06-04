# GPT-5.5 Codex CLI 15-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair15_v1`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image: `repo-graph-pack-benchmark:gpt55-codex-smoke2`
- Image digest: `sha256:f62f1a5e9b341b507a6c38fe794aa64df1c5ac378b1d89145e76c29ccdfefa02`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Purpose

This is a 15-task stability gate for SWE-bench Verified Pass@1 infrastructure.
It is not the final paper Pass@1 result.

## Pass@1 Contract

- One first repair attempt per task.
- No reranking of multiple generated patches.
- No manual patch selection.
- No task-specific intervention after seeing failure.
- Official harness decides resolved/unresolved.
- Report `resolved / 15` with confidence interval.

## Result

- Tasks completed: `15`
- Evaluation bundles saved: `15/15`
- Telemetry groups saved: `15/15`
- Patch nonempty: `15/15`
- Patch applied: `15/15`
- Test commands recorded: `14/15`
- Resolved: `10/15`
- Pass@1: `0.6667`
- 95% CI: `[0.4171, 0.8482]` (Wilson)
- Infrastructure/validity failures: `4`
- Gate decision: `fail_infrastructure`

## Gate Assessment

The slice produced an interpretable Pass@1 number, but it does not pass the stability gate because not every task has a clean test/evaluation path.

Reasons:
- infrastructure/validity failures: 4
- test commands recorded for 14/15 tasks

## Failure Categories

- `missing_test_commands`: 1
- `python_version_compatibility_failure`: 1
- `repair_env_dependency_failure`: 2
- `test_failure_after_valid_env`: 1

## Per-Task Validity Table

| Task ID | Resolved | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundle | Failure Category |
|---|---:|---:|---:|---:|---:|---|
| `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a` | false | true | true | true | true | `test_failure_after_valid_env` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1ce4c38e` | false | true | true | true | true | `repair_env_dependency_failure` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1eaeabf4` | false | true | true | false | true | `missing_test_commands` |
| `SWE-Bench-Verified__python__maintenance__bugfix__20eb5bc8` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__28ed0b77` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` | false | true | true | true | true | `repair_env_dependency_failure` |
| `SWE-Bench-Verified__python__maintenance__bugfix__42ae5e9f` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__46dc77a5` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__681ea2b6` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__90532e38` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__96afaad2` | true | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d` | false | true | true | true | true | `python_version_compatibility_failure` |
| `SWE-Bench-Verified__python__maintenance__bugfix__dded0f96` | true | true | true | true | true | `resolved` |

## Artifact Locations

- Azure results: `/results/20260507_swebench_verified_codex_cli_gpt55_repair15_v1/raw/graph_pack/`
- Local collection: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair15_v1/`
- Compact summary: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair15_v1.json`
- Benchmark report: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair15_v1/reports/benchmark_report.md`
- Evaluation bundles: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair15_v1/reports/evaluation_bundles/`

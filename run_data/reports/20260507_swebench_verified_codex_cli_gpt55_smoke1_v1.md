# GPT-5.5 Codex CLI Smoke Run

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_smoke1_v1`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Task ID: `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e`
- Repository: `pydata/xarray`

## Purpose

This is a one-task smoke run. It is not a benchmark result. It only verifies that
the Codex CLI runner can execute unattended in ACI, edit the workspace, leave a
capturable diff, and produce benchmark telemetry.

## Required Gate

- `patch_text` is nonempty.
- Staged and unstaged edits are captured.
- Patch application is recorded.
- Test commands are recorded.
- Telemetry and evaluation bundle are saved.
- Metadata confirms `codex_cli` and `gpt-5.5`.

## Build Metadata

- Docker image digest: `sha256:50bd9b435fed58d66864c57e2f07901c19a8434abfde5fc2a71f467de93ec8df`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Artifact Locations

- Azure results: `/results/20260507_swebench_verified_codex_cli_gpt55_smoke1_v1/raw/graph_pack/group_0/`
- Local collection: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_smoke1_v1/`
- Compact summary: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_smoke1_v1.json`

## Result

- `patch_nonempty`: `true`
- `patch_applied`: `true`
- `tests_recorded`: `true`
- `telemetry_saved`: `true`
- `evaluation_bundle_saved`: `false`
- Metadata confirms `codex_cli`: `true`
- Metadata confirms `gpt-5.5`: `true`
- `resolved`: `false`
- `tests_passed`: `false`
- File F1: `0.4000`
- Line F1: `0.0000`
- Input tokens: `216783`
- Output tokens: `2664`
- Injected context estimate: `1658` tokens
- Gate decision: `rerun`

## Notes

The smoke proved the Codex CLI ACI path can run unattended, generate a
nonempty workspace diff, and record patch/test telemetry. It is not yet a clean
repair benchmark smoke because the collected package did not include
`evaluation_bundle.json`, and the task test failed with a dependency/runtime
environment error:

```text
AttributeError: `np.unicode_` was removed in the NumPy 2.0 release. Use `np.str_` instead.
```

Next run should use the patched container entrypoint that uploads
`evaluation_bundles.tar.gz` and should enable repair environment preparation for
Codex/SWE-bench runs.

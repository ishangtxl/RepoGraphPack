# GPT-5.5 Codex CLI Smoke Run

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_smoke1_v2`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Task ID: `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e`
- Repository: `pydata/xarray`

## Purpose

This reruns the one-task smoke after fixing compact artifact upload and enabling
repair environment setup for Codex/SWE-bench deployments.

## Required Gate

- `patch_text` is nonempty.
- Staged and unstaged edits are captured.
- Patch application is recorded.
- Test commands are recorded.
- Telemetry and evaluation bundle are saved.
- Metadata confirms `codex_cli` and `gpt-5.5`.

## Build Metadata

- Docker image digest: `sha256:f62f1a5e9b341b507a6c38fe794aa64df1c5ac378b1d89145e76c29ccdfefa02`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Artifact Locations

- Azure results: `/results/20260507_swebench_verified_codex_cli_gpt55_smoke1_v2/raw/graph_pack/group_0/`
- Local collection: `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_smoke1_v2/`
- Compact summary: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_smoke1_v2.json`

## Result

- `patch_nonempty`: `true`
- `patch_applied`: `true`
- `tests_recorded`: `true`
- `telemetry_saved`: `true`
- `evaluation_bundle_saved`: `true`
- Metadata confirms `codex_cli`: `true`
- Metadata confirms `gpt-5.5`: `true`
- Repair env attempted: `true`
- Repair env success: `true`
- `resolved`: `true`
- `tests_passed`: `true`
- File F1: `0.4000`
- Line F1: `0.0000`
- Input tokens: `349012`
- Output tokens: `2686`
- Cached input tokens: `280192`
- Injected context estimate: `1658` tokens
- Gate decision: `pass`

## Notes

The smoke passed as an infrastructure gate. It is still only one task, so it is
not a benchmark claim. It proves the Codex CLI + Azure GPT-5.5 path can run in
ACI, prepare a repo-compatible Python test environment, produce a patch, record
patch application, run the benchmark test command, and save compact artifacts.

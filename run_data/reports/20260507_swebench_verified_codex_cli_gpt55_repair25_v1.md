# GPT-5.5 Codex CLI 25-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair25_v1`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image digest: `sha256:fe2f19c1b7c2f5b6d4d89de5aa515b2facb751ac9119004cb9462c1a25289950`

## Result

Invalid infrastructure run. The containers exited before task loading because `manifests/repair_slice_25.jsonl` was not present inside the v5 image.

- Valid evaluation bundles: `0/25`
- Telemetry groups saved: `0/25`
- Patch nonempty: `0/25`
- Patch applied: `0/25`
- Tests recorded: `0/25`
- Pass@1: `NA`
- Gate decision: `fail_infrastructure`

## Next Action

Rebuild the benchmark image with the frozen 25-task manifest included, then rerun the same task set as `20260507_swebench_verified_codex_cli_gpt55_repair25_v2`.

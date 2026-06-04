# GPT-5.5 Codex CLI 15-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair15_v4`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image digest: `sha256:f2b3f472fe50ba8ef2e785a1748bbb80308b36be1f76112b5f57eae55a972610`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Result

- Tasks completed: `15/15`
- Evaluation bundles saved: `15/15`
- Telemetry groups saved: `15/15`
- Patch nonempty: `15/15`
- Patch applied: `15/15`
- Test commands recorded: `15/15`
- Resolved: `12/15`
- Pass@1: `0.8000`
- 95% CI: `[0.5481, 0.9295]`
- Gate decision: `fail_infrastructure`

## Failure Categories

- `python_version_compatibility_failure`: `1`
- `test_command_too_broad`: `1`
- `test_failure_after_valid_env`: `1`

## Gate Reasons

- `test_command_too_broad=1`

## Notes

No manual task-specific intervention was made after seeing failures. Because infrastructure validity failed due broad missing dependency / command derivation issues, rerun the same 15 task set after broad fixes.

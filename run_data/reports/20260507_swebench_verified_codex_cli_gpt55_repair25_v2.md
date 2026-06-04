# GPT-5.5 Codex CLI 25-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair25_v2`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Result

- Tasks completed: `25/25`
- Evaluation bundles saved: `25/25`
- Telemetry groups saved: `25/25`
- Patch nonempty: `25/25`
- Patch applied: `25/25`
- Test commands recorded: `25/25`
- Resolved: `23/25`
- Pass@1: `0.9200`
- 95% CI: `[0.7503, 0.9778]`
- Gate decision: `pass_infrastructure_validity`

## Failure Categories

- `python_version_compatibility_failure`: `1`
- `test_failure_after_valid_env`: `1`

## Unresolved Tasks

- `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d`: `python_version_compatibility_failure` - E   TypeError: code expected at least 16 arguments, got 15
- `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a`: `test_failure_after_valid_env` - ERROR tests/test_domain_py.py::test_info_field_list_var - sphinx.errors.Versi...

## Notes

No manual task-specific intervention was made after seeing failures. This 25-task slice passed infrastructure validity and is still a stability gate, not the final paper Pass@1 claim.

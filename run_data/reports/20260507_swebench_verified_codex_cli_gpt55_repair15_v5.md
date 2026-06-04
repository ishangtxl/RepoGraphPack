# GPT-5.5 Codex CLI 15-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair15_v5`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image digest: `sha256:fe2f19c1b7c2f5b6d4d89de5aa515b2facb751ac9119004cb9462c1a25289950`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Result

- Tasks completed: `15/15`
- Evaluation bundles saved: `15/15`
- Telemetry groups saved: `15/15`
- Patch nonempty: `15/15`
- Patch applied: `15/15`
- Test commands recorded: `15/15`
- Resolved: `13/15`
- Pass@1: `0.8667`
- 95% CI: `[0.6212, 0.9626]`
- Gate decision: `pass_infrastructure_validity`

## Failure Categories

- `python_version_compatibility_failure`: `1`
- `test_failure_after_valid_env`: `1`

## Unresolved Tasks

- `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d`: `python_version_compatibility_failure` - E   TypeError: code expected at least 16 arguments, got 15
- `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a`: `test_failure_after_valid_env` - ERROR tests/test_domain_py.py::test_info_field_list_var - sphinx.errors.Versi...

## Notes

No manual task-specific intervention was made after seeing failures. This 15-task slice passed infrastructure validity and is only a stability gate. It is not the final paper Pass@1 claim; the next step is a 25-task SWE-bench Verified slice if we continue scaling.

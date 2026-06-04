# GPT-5.5 Codex CLI 15-Task Repair Stability Slice

## Run Identity

- Run name: `20260507_swebench_verified_codex_cli_gpt55_repair15_v3`
- Benchmark: `swebench_verified`
- Backend: `codex_cli`
- Provider: Azure OpenAI
- Model: `gpt-5.5`
- Condition: `graph_pack`
- Image digest: `sha256:5425646563b94bd46ec2effb720738a70ba8e7add85b4bc95e9fc22815837176`
- Codex CLI version: `codex-cli 0.128.0`
- Model catalog checksum: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`

## Purpose

This is a 15-task stability gate for SWE-bench Verified Pass@1 infrastructure. It is not the final paper Pass@1 result.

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
- `test_dependency_failure`: `1`
- `test_failure_after_valid_env`: `1`

## Gate Reasons

- `test_dependency_failure=1`

## Per Task

| Task | Resolved | Patch | Applied | Tests | Category |
|---|---:|---:|---:|---:|---|
| `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a` | false | true | true | true | `test_failure_after_valid_env` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1ce4c38e` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__1eaeabf4` | false | true | true | true | `test_dependency_failure` |
| `SWE-Bench-Verified__python__maintenance__bugfix__20eb5bc8` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__28ed0b77` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__42ae5e9f` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__46dc77a5` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__681ea2b6` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__90532e38` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__96afaad2` | true | true | true | true | `resolved` |
| `SWE-Bench-Verified__python__maintenance__bugfix__bdec299d` | false | true | true | true | `python_version_compatibility_failure` |
| `SWE-Bench-Verified__python__maintenance__bugfix__dded0f96` | true | true | true | true | `resolved` |

## Notes

No manual task-specific intervention was made after seeing failures. Because infrastructure validity failed due missing broad test dependencies, the next run must rerun the same 15 task set with a new version suffix after broad environment fixes.

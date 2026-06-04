# Run Data Registry

This folder is the canonical place for new benchmark run records for the GPT-5.5 Codex CLI repair work.

Keep heavyweight raw payloads out of git unless explicitly needed for a paper artifact. Store raw ACI downloads, cloned task workspaces, container logs, and large JSONL telemetry bundles outside git first, then promote only the curated evidence needed for review.

Recommended layout:

```text
run_data/
  manifests/   # one manifest per run: config, task IDs, image digest, command, env contract
  reports/     # human-readable run reports and pass/fail gate summaries
  summaries/   # compact CSV/JSON/Markdown tables for paper metrics
```

Run naming convention:

```text
YYYYMMDD_<benchmark>_<backend>_<model>_<slice>_vN
```

Examples:

```text
20260507_swebench_verified_codex_cli_gpt55_smoke1_v1
20260508_swebench_verified_codex_cli_gpt55_repair15_v1
20260510_swebench_verified_codex_cli_gpt55_repair100_v1
```

For every run, keep enough metadata to reproduce it:

- benchmark name and task IDs
- Docker image digest
- Codex CLI version
- Azure deployment/model name
- model catalog path or checksum
- runner backend
- approval/sandbox settings
- command used to launch the run
- artifact download location
- evaluation result location
- gate decision: pass, fail, or rerun


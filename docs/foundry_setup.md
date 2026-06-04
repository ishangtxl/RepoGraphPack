# Foundry Setup

This project includes a built-in external runner:

```bash
python3 -m repo_graph_pack.runners.claude_foundry
```

It uses the subprocess contract documented in
[model_runner_contract.md](/Users/ishangupta/projects/major-project2/Codex-CLI-Compact/research/repo_graph_pack/docs/model_runner_contract.md).

## Required Environment Variables

- `ANTHROPIC_FOUNDRY_BASE_URL`
- `ANTHROPIC_FOUNDRY_API_KEY`

Optional:

- `ANTHROPIC_DEFAULT_SONNET_MODEL`
- `ANTHROPIC_DEFAULT_OPUS_MODEL`
- `ANTHROPIC_VERSION`

## Important Formatting Notes

`ANTHROPIC_FOUNDRY_BASE_URL` should be the endpoint URL, not an entire `curl`
command.

Good:

```bash
export ANTHROPIC_FOUNDRY_BASE_URL="https://your-resource.services.ai.azure.com/anthropic/v1/messages"
```

Bad:

```bash
export ANTHROPIC_FOUNDRY_BASE_URL='curl -X POST "https://your-resource.services.ai.azure.com/anthropic/v1/messages"'
```

The runner is defensive and will try to extract the URL even if a copied `curl`
snippet is pasted, but the clean form above is preferred.

Use normal ASCII quotes in shell exports. Smart quotes copied from rich text can
break shell parsing.

## Example Invocation

From the project root:

```bash
PYTHONPATH=src python3 -m repo_graph_pack.cli.run_task \
  --benchmark contextbench \
  --manifest /absolute/path/to/contextbench_pilot.jsonl \
  --task-id your-task-id \
  --condition no_retrieval \
  --model-name sonnet \
  --built-in-runner claude_foundry \
  --run-root /absolute/path/to/run_output
```

## Current Scope

The built-in Foundry runner currently supports a minimal agent loop with:

- `search`
- `read_file`
- `finish`

This is enough for early pilots and for making `no_retrieval` and
`observation_masking` meaningful. It is not yet the final research agent.


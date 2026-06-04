# Model Runner Contract

External model runners are invoked through `SubprocessModelAdapter`.

The harness writes task/context/config files to the workspace artifact
directory, then passes their paths through environment variables.

## Inputs

- `RGP_TASK_PATH`
  - JSON task description.
- `RGP_CONTEXT_JSON_PATH`
  - structured prepared context.
- `RGP_CONTEXT_TEXT_PATH`
  - plain injected text.
- `RGP_RUN_CONFIG_PATH`
  - benchmark + condition + model metadata.
- `RGP_RUNTIME_HINTS_PATH`
  - condition-specific runtime hints.
- `RGP_WORKSPACE`
  - repo workspace path.
- `RGP_OUTPUT_PATH`
  - where the runner should write its JSON result payload.

For observation masking, the adapter also exposes direct env vars:

- `RGP_OBSERVATION_LIMIT_CHARS`
- `RGP_OBSERVATION_MASK_MODE`

## Expected Output

The runner should write JSON to `RGP_OUTPUT_PATH`, or print JSON to stdout.

Recommended schema:

```json
{
  "run_id": "optional",
  "assistant_text": "optional summary",
  "patch_text": "unified diff",
  "retrieved_artifacts": [],
  "turns": [
    {
      "turn_index": 1,
      "prompt_text": "...",
      "retrieved_artifact_ids": [],
      "injected_section_titles": [],
      "tool_calls": [],
      "assistant_text": "...",
      "usage": {
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_input_tokens": 0,
        "cost_usd": 0.0,
        "latency_seconds": 0.0
      }
    }
  ],
  "metadata": {}
}
```

This contract keeps the research harness model-agnostic while still allowing
real agent integrations later.


# Pass@1 And Localization Metric Contract

## Paper Stance

RepoGraphPack is making a downstream repair claim. Treat Pass@1 as a core
paper metric, not optional. ContextBench remains the primary
retrieval/localization evidence, but it is not a substitute for repair success.

## ContextBench Retrieval / Localization Evidence

Required metrics:

- ContextBench final file, symbol, span, and line coverage, precision, and F1
- ContextBench trajectory AUC and redundancy
- paired deltas and confidence intervals
- token and context efficiency

## SWE-bench Verified Repair Evidence

Required metrics:

- Pass@1 / resolved rate
- tests passed rate
- patch nonempty rate
- patch applied rate
- FAIL_TO_PASS pass count
- PASS_TO_PASS preservation count
- regression rate
- cost and token efficiency

Run sequence:

- passed: 1-task ACI smoke v2
- next: 15-task stability slice
- then: 25-task slice
- then: 100-task slice
- final target: full SWE-bench Verified if stable

Do not call the 15-task slice the final Pass@1 result. It is a stability gate.
The paper-grade Pass@1 claim should use the largest stable run, ideally full
SWE-bench Verified.

## Pass@1 Contract

- one first repair attempt per task
- no reranking of multiple generated patches
- no manual patch selection
- no task-specific intervention after seeing failure
- official harness decides resolved/unresolved
- report `resolved / total`
- report confidence interval
- publish task IDs, exclusions, image digest, model config, Codex version, and run manifest

## Validity Gates

Track these separately from Pass@1:

- patch_nonempty
- patch_applied
- tests_recorded
- telemetry_saved
- eval_bundle_saved

These gates show whether a run is interpretable. They are not the Pass@1 metric
itself.

## RepoGraphPack Rule

Do not say RepoGraphPack improves repair unless a patch-producing run shows a
positive resolved-rate or success-efficiency result over the strongest flat
baseline.

Primary repair setup:

- backend: `codex_cli`
- model: `gpt-5.5`
- provider: Azure
- benchmark: `swebench_verified`
- condition: `graph_pack`

For a stronger frontier-agent claim, optionally add SWE-bench Pro or another
current contamination-resistant repair benchmark.

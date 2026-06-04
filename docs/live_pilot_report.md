# Live Pilot Report

This document records the first live runs executed through the
`RepoGraphPack` harness.

## 1. Foundry Connectivity

The harness successfully reached the Microsoft Foundry Anthropic Messages
endpoint.

Deployment probe results on the provided resource:

- `claude-opus-4-5` worked.
- `claude-sonnet-4-5` returned `DeploymentNotFound`.
- Other guessed deployments such as `claude-sonnet-4-6` and
  `claude-haiku-4-5` also returned `DeploymentNotFound`.

Practical takeaway:

- current live pilots should use `opus`,
- the runner should not assume Sonnet is present even if the environment sets a
  Sonnet default.

## 2. Synthetic Repo Pilot

Task:

- tiny local git repo,
- failing check expected `value.txt == "2"`,
- benchmark path executed through the same workspace, patch, and test loop used
  by the real harness.

Result:

- `no_retrieval` with `claude-opus-4-5` resolved the task successfully.

What this proved:

- built-in Foundry runner works,
- subprocess contract works from benchmark workspaces,
- patch normalization is sufficient for model-produced minimal diffs,
- test execution and telemetry are functional end to end.

## 3. First Public ContextBench Pilot

Task:

- `SWE-Bench-Verified__python__maintenance__bugfix__8adb3e00`
- repo: `astropy/astropy`
- gold file: `astropy/modeling/separable.py`

### Condition: `no_retrieval`

- turns: `3`
- input tokens: `11,925`
- output tokens: `479`
- retrieved files: only `astropy/modeling/separable.py`
- file-level precision / recall / F1: `1.0 / 1.0 / 1.0`
- line-level F1: `0.389873`
- patch present: yes

Interpretation:

- even the current simple live runner can localize the correct file quickly on a
  real public task,
- the retrieval path is still crude at span granularity.

### Condition: `observation_masking` (`2000` chars)

- turns: `20`
- input tokens: `61,547`
- output tokens: `796`
- retrieved files: `5`
- file-level precision / recall / F1: `0.2 / 1.0 / 0.333333`
- line-level F1: `0.385`
- patch present: no

Interpretation:

- on this first public task, masking did not help the current agent loop.
- the masked condition explored more files, took many more turns, and failed to
  finish with a patch.

## 4. Immediate Lessons

- The evaluation harness is now genuinely live on a public benchmark.
- File-level localization can already be measured meaningfully.
- Observation masking is now a real baseline in our harness, not just a design
  placeholder.
- Repo setup time on large public repos is non-trivial, so caching remote repos
  locally is worth doing before scaling pilots.

## 5. What This Does Not Yet Prove

- It does not yet prove final benchmark performance.
- It does not yet validate official `ContextBench` trajectory scoring.
- It does not yet compare against flat lexical or hybrid retrieval baselines.
- It does not yet exercise `SWE-bench Verified` end-to-end test resolution on a
  public task through the full benchmark harness.

## 6. Next Steps

1. Reuse cached benchmark repos across conditions.
2. Add official trajectory export + evaluator integration.
3. Add flat lexical retrieval baseline.
4. Run a small multi-task pilot before expanding the benchmark slice.

## 7. Backend Repair Milestones

Since the first pilots, the harness has been strengthened substantially:

- Docker-backed execution is now the default public-task validation path.
- Docker command normalization no longer leaks host interpreter paths into the
  container.
- Repo-aware Python image selection and dependency handling were added.
- Legacy `setup.py` repos and compiled-extension repos now take different
  bootstrap paths.

Practical consequence:

- public-task failures are now much more often about the task or the model,
  rather than obviously broken infrastructure.

## 8. Public Task Results After Backend Repair

### Flask (`SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd`)

Clean backend validation now passes on this task, and live issue-resolution
runs succeed:

- `no_retrieval`: resolved
- `hybrid_flat`: resolved
- `bm25_flat`: resolved

Notable comparison:

- `hybrid_flat` reached the strongest file-level retrieval signal on this task
  while staying very efficient.
- `bm25_flat` is no longer broken on Flask under the repaired backend, unlike
  its earlier failure on the pre-repair setup.

### Seaborn (`SWE-Bench-Verified__python__maintenance__bugfix__36989b6d`)

Clean backend validation now also passes on this task, but live issue
resolution remains unsolved:

- `no_retrieval`: not resolved
- `bm25_flat`: not resolved
- `hybrid_flat`: not resolved

Interpretation:

- this is now a useful “backend-clean but still unsolved” public task,
- which helps separate model/agent weakness from execution weakness.

## 9. Current Public Story

The current strongest public evidence is:

- backend repair matters a lot,
- `Flask` is a stable solved public task,
- `Seaborn` is a stable unsolved but executable public task,
- `hybrid_flat` remains the most promising open retrieval baseline overall,
- but even a backend-clean setup does not guarantee resolution on harder tasks.

## 10. First Dual-Graph Pilot

The placeholder `graph_pack` method has now been replaced by a first live
dual-graph implementation.

It builds:

- a static repo graph over files, symbols, imports, and test links,
- and a task graph over issue tokens, symbol hints, and test targets.

### Flask

- `graph_pack` resolved the public Flask task successfully.
- Turns: `5`
- Input tokens: about `48,527`
- Output tokens: about `573`

### Seaborn

- `graph_pack` did not resolve the public Seaborn task.
- Turns: `20`
- Input tokens: about `691,022`
- Output tokens: about `928`

Interpretation:

- the dual-graph method is now live and benchmark-runnable,
- but the first version is not yet better than the strongest current baseline
  on the harder backend-clean task.

### Seaborn after first tuning pass

We ran a second Seaborn `graph_pack` attempt after:

- penalizing test files in the final graph-combined score,
- widening the graph-specific injected file set,
- and disabling the generic local gate for graph retrieval.

Result:

- still not resolved,
- but the injected file set improved from including the test file to focusing on
  a more plausible source cluster:
  - `seaborn/_core/plot.py`
  - `seaborn/_core/scales.py`
  - `seaborn/_core/groupby.py`

Interpretation:

- the graph method is improving in context quality,
- but not yet in end-to-end resolution on Seaborn.

### Seaborn after second tuning pass

We then tuned `graph_pack` again to:

- remove noisy prose-derived “symbol hints,”
- filter broad graph tokens,
- and add an alignment bonus for files whose symbols/path better match the task.

Result:

- still not resolved,
- but the injected source cluster improved again to:
  - `seaborn/_core/plot.py`
  - `seaborn/_core/scales.py`
  - `seaborn/_core/properties.py`

Retrieval impact:

- file-level F1 improved to about `0.428571`

Interpretation:

- the dual-graph method is now clearly helping source-file selection on
  Seaborn,
- but the current agent loop still cannot finish the repair.

### Seaborn after graph-aware snippet targeting

We then replaced graph-pack’s snippet selection with a graph-aware line scorer
that prefers:

- exact symbol-hint matches,
- informative task-token overlap,
- semantic line similarity,
- and deeper function/class regions over import headers.

Result:

- still not resolved,
- but line-level retrieval improved:
  - line precision: about `0.012365`
  - line recall: about `0.041237`
  - line F1: about `0.019025`

Interpretation:

- the graph method is now improving not only file selection,
- but also the relevance of the injected code regions,
- which is a meaningful intermediate gain even though Seaborn remains unsolved.

### Seaborn after definition-anchor fix

We then fixed one more graph-specific issue:

- dotted symbol hints such as `Plotter._finalize_figure` now anchor on the
  actual method definition,
- and graph-pack reads enough of large files to see deep candidate regions.

Result:

- still not resolved,
- but the line-level retrieval improved again:
  - line precision: about `0.026984`
  - line recall: about `0.087629`
  - line F1: about `0.041262`

Interpretation:

- this is the strongest Seaborn graph localization result so far,
- and it suggests the next bottleneck is increasingly the agent’s repair
  behavior rather than file/line targeting alone.

### Seaborn after graph-guided prompt steering

We then added graph-conditioned agent guidance:

- explicit `Likely Change Regions` in the injected context,
- prompt steering toward the graph-ranked source cluster,
- and reminders to avoid repeated rereads without an edit attempt.

This preserved the improved Seaborn localization:

- file precision: about `0.6`
- file recall: about `0.5`
- file F1: about `0.545455`
- line precision: about `0.026984`
- line recall: about `0.087629`
- line F1: about `0.041262`

But it still did not produce an end-to-end solve.

Interpretation:

- for Seaborn, the bottleneck now appears to be less about context finding and
  more about turning good context into a confident concrete edit.

### Seaborn after graph commitment rule

We then added a stricter graph-conditioned loop rule:

- after the model has read a primary graph-ranked source file and the failing
  test,
- extra broad `search` / `read_file` actions are blocked,
- and the model is forced toward `edit_file` or `run_tests`.

Result:

- still not resolved,
- but the model finally committed to multiple concrete edit attempts in
  `seaborn/_core/plot.py`,
- and line-level retrieval improved further:
  - line precision: about `0.060183`
  - line recall: about `0.28866`
  - line F1: about `0.0996`

Interpretation:

- this is the clearest evidence yet that the remaining Seaborn bottleneck is
  now mostly edit-quality on the right code region, not context discovery.

### Seaborn after test-grounded hypothesis scaffold

We then added:

- `Primary Test Expectations`
- `Working Hypothesis`

and tightened the failing-test anchoring so the context points at the exact
test defs rather than a much larger surrounding window.

Result:

- still not resolved,
- but this became the strongest Seaborn graph result so far:
  - file precision: about `1.0`
  - file recall: about `0.5`
  - file F1: about `0.666667`
  - line precision: about `0.089528`
  - line recall: about `0.28866`
  - line F1: about `0.136669`

Interpretation:

- for Seaborn, the remaining gap now looks much more like edit-quality than
  missing context or weak localization.

## 11. Official ContextBench Export Readiness

We have now added the missing artifact/export layer needed for official
`ContextBench` scoring.

What changed:

- every task run now writes `workspace/.artifacts/evaluation_bundle.json`,
- the bundle stores:
  - task metadata,
  - prepared context,
  - run record,
  - evaluation result,
  - and for `ContextBench`, an official-eval-ready
    `contextbench_prediction`
- runner turn traces now preserve:
  - retrieved artifact ids,
  - and injected section titles
- a new CLI exports prediction JSONL from run bundles:
  - `repo_graph_pack.cli.export_contextbench_predictions`

Interpretation:

- we are no longer blocked on trajectory-format conversion,
- the main remaining gap is now the first full official verified scoring run,
- which should be the next paper-grade milestone.

## 12. Official Scoring Smoke Test

We then validated the full official scoring path on a fresh `graph_pack` run of
the Flask verified task:

- task:
  - `SWE-Bench-Verified__python__maintenance__bugfix__2e76c8cd`
- repo:
  - `pallets/flask`
- run root:
  - `/tmp/repo_graph_pack_official_smoke/flask_graph_pack_v1`

The important milestone here is not just the task result, but that:

- the new harness wrote `evaluation_bundle.json`,
- the new export CLI produced a valid prediction JSONL,
- the official `ContextBench` evaluator loaded it successfully,
- and the evaluator completed end to end against the verified gold parquet.

Official smoke-test outcome:

- harness run: resolved
- official final file coverage / precision: `1.0 / 0.2`
- official final line coverage / precision: `1.0 / 0.0251289`
- official trajectory AUC line coverage: `0.857143`
- official line redundancy: `0.452557`
- official edit localization recall / precision: `0.0 / 0.0`

Interpretation:

- the official scoring path is now technically validated,
- the next step is no longer “figure out how to talk to the evaluator,”
- but “run a real frozen multi-task condition and analyze the official table.”

## 13. First Frozen Official Chunk

We then completed the first real frozen multi-task official chunk on the
verified Python manifest.

Chunk definition:

- condition:
  - `hybrid_flat`
- manifest:
  - `manifests/contextbench_verified_python_chunk000.jsonl`
- size:
  - `2`
- tasks:
  - `deb49033`
  - `71f348da`

Run root:

- `/tmp/repo_graph_pack_official/contextbench_verified_chunk000_hybrid`

Local harness result:

- `0 / 2` resolved
- `0 / 2` tests passed

But the run still produced useful retrieval evidence.

Official chunk averages:

- final file coverage / precision:
  - `0.888889 / 0.513889`
- final line coverage / precision:
  - `0.863036 / 0.112217`
- trajectory AUC line coverage:
  - `0.749634`
- trajectory line redundancy:
  - `0.676264`

Per-task pattern:

- `71f348da` achieved perfect file and line coverage, but low precision.
- `deb49033` achieved stronger file precision and still strong line recall.
- neither task resolved end to end.

Interpretation:

- this is now the first completed frozen official chunk, not just a smoke test,
- the official chunked workflow is operational,
- `hybrid_flat` can localize hard Astropy tasks well enough to achieve strong
  official coverage,
- but that still does not close the repair gap.

## 14. First Official Chunk Comparison

We then completed the matching `graph_pack` run on the exact same chunk-0
tasks and compared it against `hybrid_flat`.

Official `graph_pack` chunk averages:

- final file coverage / precision:
  - `0.888889 / 0.391667`
- final line coverage / precision:
  - `0.863036 / 0.098346`
- trajectory AUC line coverage:
  - `0.42973`
- trajectory line redundancy:
  - `0.549058`

For direct comparison, `hybrid_flat` on the same chunk had:

- final file coverage / precision:
  - `0.888889 / 0.513889`
- final line coverage / precision:
  - `0.863036 / 0.112217`
- trajectory AUC line coverage:
  - `0.749634`
- trajectory line redundancy:
  - `0.676264`

Interpretation:

- `graph_pack` matched `hybrid_flat` on chunk-level coverage,
- but it underperformed on precision,
- and it underperformed substantially on trajectory AUC coverage,
- while also consuming more model tokens locally.

Current lesson:

- on the first official chunk, the graph method is not yet stronger than the
  simple hybrid baseline,
- so the right next step is not blind scaling,
- but a method-level diagnosis of why graph expansion is hurting trajectory
  quality on these Astropy tasks.

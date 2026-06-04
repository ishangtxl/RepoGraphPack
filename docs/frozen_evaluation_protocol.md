# Frozen Evaluation Protocol

This document freezes the benchmark protocol for the paper-facing phase of
`RepoGraphPack`.

Its main purpose is to stop us from drifting into per-instance optimization or
changing the benchmark definition after we have already seen partial results.

## 1. Main Principle

We separate the project into three stages:

1. plumbing and backend validation,
2. development-time method iteration,
3. frozen reporting.

Only stage 3 is allowed to produce headline paper tables.

## 2. Frozen Benchmark Roles

### A. Primary Retrieval Benchmark

`ContextBench` is the main retrieval benchmark.

Primary reporting target:

- `Contextbench/ContextBench`
- config: `contextbench_verified`
- language filter: `python`

Why this is the main retrieval table:

- it is the official verified subset,
- it is large enough to support a strong paper claim,
- and it supports official process-aware retrieval metrics.

### B. Scale-Up Retrieval Benchmark

After the verified run is stable, we scale to the full Python slice of
`ContextBench`.

This is the scale-up / appendix benchmark, not the first headline table.

### C. Primary End-to-End Repair Benchmark

`SWE-bench Verified` is the main downstream repair benchmark.

Reporting target:

- full attempted run under one fixed harness,
- with one shared exclusion list applied to all conditions.

## 3. Development vs Frozen Reporting

### Development Sets

These are allowed for debugging and method iteration:

- the current backend-ready two-task subset,
- the earlier five-task ContextBench pilot,
- any small explicitly labeled pilot slice.

These are **not** headline result sets.

### Frozen Reporting Sets

Once we begin official reporting:

- no more condition-specific tuning on the frozen set,
- no per-instance manual prompt changes,
- no cherry-picking tasks in or out after seeing outcomes,
- and no switching evaluation rules mid-table.

## 4. Frozen Conditions

The main comparison set is:

- `no_retrieval`
- `observation_masking`
- `bm25_flat`
- `hybrid_flat`
- `graph_pack`

If one condition is excluded from a frozen table, the reason must be a global
method-level issue, not poor performance.

## 5. Execution Rules

- Same model for every condition in a comparison table.
- Same max-turn budget for every condition on a task.
- Same Docker-backed execution path for public benchmark validation.
- Same patch/test application logic for all conditions.
- Same manifest for every compared condition.
- Gold context is never available during generation.
- Gold context is used only offline for scoring.

## 6. Exclusion Rules

Tasks may be excluded from a frozen report only if the failure is clearly
infrastructural and reproducible.

Required rule:

- replay the task at least twice under the same backend before exclusion.

Allowed exclusion reasons:

- repository checkout failure,
- reproducible container/bootstrap failure,
- benchmark command not runnable after benchmark test patch application,
- corrupted benchmark metadata.

Not allowed as exclusion reasons:

- model failure,
- low retrieval quality,
- poor edit quality,
- low resolved rate.

## 7. Required Artifacts Per Run

Every run must persist:

- task metadata,
- prepared context,
- model run record,
- evaluation result,
- and for ContextBench tasks, an official-eval-ready prediction object.

Current artifact path:

- `workspace/.artifacts/evaluation_bundle.json`

This bundle is now the canonical handoff artifact for post-hoc scoring.

## 8. Official ContextBench Workflow

### Step 1: Build the frozen verified manifest

```bash
PYTHONPATH=src .venv/bin/python -m repo_graph_pack.cli.build_manifest \
  --benchmark contextbench \
  --hf-dataset Contextbench/ContextBench \
  --hf-config contextbench_verified \
  --hf-split train \
  --languages python \
  --output manifests/contextbench_verified_python.jsonl
```

### Step 2: Run the frozen condition(s)

```bash
PYTHONPATH=src .venv/bin/python -m repo_graph_pack.cli.run_manifest \
  --benchmark contextbench \
  --manifest manifests/contextbench_verified_python.jsonl \
  --conditions no_retrieval bm25_flat hybrid_flat graph_pack \
  --model-name opus \
  --built-in-runner claude_foundry \
  --run-root /tmp/repo_graph_pack_official/contextbench_verified
```

### Step 3: Export official-eval-ready predictions

```bash
PYTHONPATH=src python -m repo_graph_pack.cli.export_contextbench_predictions \
  --input-root /tmp/repo_graph_pack_official/contextbench_verified/graph_pack \
  --output /tmp/repo_graph_pack_official/contextbench_verified/graph_pack.pred.jsonl
```

### Step 4: Score with the official ContextBench evaluator

```bash
python -m contextbench.evaluate \
  --gold path/to/contextbench_verified.parquet \
  --pred /tmp/repo_graph_pack_official/contextbench_verified/graph_pack.pred.jsonl \
  --out /tmp/repo_graph_pack_official/contextbench_verified/graph_pack.official.jsonl
```

## 9. Required Report Tables

### Table A: ContextBench Verified

Primary metrics:

- final file coverage and precision,
- final symbol coverage and precision,
- final span coverage and precision,
- final line coverage and precision,
- trajectory AUC coverage,
- trajectory redundancy,
- edit localization recall and precision.

### Table B: SWE-bench Verified

Primary metrics:

- `resolved_rate`
- `tests_passed_rate`
- average turns
- average input/output tokens
- average estimated cost

### Table C: Efficiency / Budget

Primary metrics:

- success per 1k input tokens,
- retrieval quality per 1k injected tokens,
- budget sensitivity curves.

## 10. What We Explicitly Will Not Do

- tune prompts separately for individual benchmark instances,
- report pilot subsets as if they were final benchmark results,
- replace the frozen benchmark with a friendlier subset after seeing failures,
- or claim official ContextBench performance from local proxy metrics alone.

## 11. Immediate Next Step

The next paper-grade execution path is:

1. materialize the verified ContextBench Python manifest,
2. run at least one frozen condition end to end on it,
3. export prediction JSONL from the new evaluation bundles,
4. score with the official evaluator,
5. then lock the first official retrieval table before any further tuning.

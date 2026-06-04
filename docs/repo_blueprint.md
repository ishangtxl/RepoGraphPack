# Repo Blueprint

This document explains how the new research subproject is structured and what
gets built in what order.

## 1. Design Principle

The project is evaluation-first.

That means:

- benchmarks and metrics come before method complexity,
- baselines come before our own system,
- logging and reproducibility come before scaling,
- the method must plug into a shared harness rather than define its own rules.

## 2. High-Level Architecture

```text
benchmark task
  -> benchmark adapter
  -> condition strategy
  -> model adapter
  -> patch/test evaluation
  -> telemetry + artifact export
  -> aggregated metrics
```

Later, for `RepoGraphPack` specifically:

```text
task
  -> query analysis
  -> lexical retrieval
  -> dense retrieval
  -> hybrid fusion
  -> graph expansion
  -> reranking
  -> budgeted hierarchical context pack
  -> model
  -> patch/test loop
```

## 3. Package Layout

### `src/repo_graph_pack/config.py`

Shared configs for:

- run conditions,
- token budgets,
- retrieval knobs,
- benchmark execution.

### `src/repo_graph_pack/schemas.py`

Neutral data structures used across methods and benchmarks:

- code spans,
- retrieved artifacts,
- prepared context packs,
- turn traces,
- run records.

### `src/repo_graph_pack/telemetry.py`

Simple JSONL telemetry writer used by every condition so the analysis layer has
consistent run logs.

### `src/repo_graph_pack/eval/`

Evaluation interfaces and orchestration.

- `task.py`
  - benchmark task and result schemas.
- `interfaces.py`
  - benchmark adapter, condition strategy, model adapter, trajectory exporter.
- `runner.py`
  - the main orchestrator.

### `src/repo_graph_pack/benchmarks/`

Benchmark-specific adapters.

- `swebench_verified.py`
- `contextbench.py`

Later:

- `swe_contextbench.py`
- `recube.py`

### `src/repo_graph_pack/methods/`

Context-management strategies.

Immediate:

- no retrieval,
- observation masking.

Soon after:

- flat lexical,
- flat hybrid,
- graph pack.

### `src/repo_graph_pack/retrieval/`

Retrieval building blocks for our method:

- lexical retrieval,
- dense retrieval,
- fusion,
- graph expansion,
- reranking.

### `src/repo_graph_pack/packing/`

Budgeting and prompt-pack construction.

## 4. Build Order

### Step 1

Scaffold the repo and freeze the charter.

### Step 2

Build the evaluation substrate and minimal tests.

### Step 3

Implement the first two baselines:

- no retrieval,
- observation masking.

### Step 4

Add the flat retrieval baselines.

### Step 5

Implement `RepoGraphPack`.

### Step 6

Run pilot experiments on a small public subset.

### Step 7

Scale and analyze.

## 5. Interface Boundaries

### Benchmark adapters own:

- loading task metadata,
- preparing workspaces,
- evaluating patches,
- benchmark-specific exports.

### Condition strategies own:

- what context is injected,
- whether tools are masked or unrestricted,
- method-specific metadata about retrieval and injection.

### Model adapters own:

- speaking to the underlying model,
- returning standardized turn traces and patch outputs.

### The runner owns:

- orchestration,
- artifact directories,
- telemetry emission,
- condition fairness.

## 6. First Implementation Milestone

The first milestone is successful when:

- a fake benchmark task can run through the shared runner,
- a condition can produce a `PreparedContext`,
- a fake model can return a `RunRecord`,
- telemetry is written to disk,
- the benchmark adapter can return an `EvaluationResult`,
- unit tests pass.

That milestone matters because it proves the architecture is sound before we
touch any benchmark-specific or retrieval-specific complexity.


# Experiment Charter

This document freezes the research contract for the `RepoGraphPack` study.

It exists so we do not drift into a moving-target paper where methods,
benchmarks, and success criteria change after we have seen results.

## 1. Study Objective

Build and evaluate an open repository-context system that selects and injects
code context under fixed budgets, then compare it against strong non-graph
baselines.

## 2. Primary Research Question

Can budgeted, graph-guided context injection improve repository-level coding
performance and retrieval quality compared with flat retrieval, observation
masking, and tool-only exploration?

## 3. Secondary Questions

### RQ2

How much of any downstream gain comes from better localization rather than from
more total context?

### RQ3

How does performance change under different context budgets and retrieval
granularities?

### RQ4

When should a system skip retrieval or reduce injected context because the task
is already local and obvious?

## 4. Non-Goals for V1

- No learned retriever training in the first paper version.
- No claim that memory or "compounding context" is the main contribution.
- No dependence on private codebases for primary evidence.
- No agent-specific prompt hacks that make comparisons unfair.

## 5. System Under Test

Working name: `RepoGraphPack`

V1 method components:

1. Repository parsing into file and symbol nodes.
2. Lexical retrieval.
3. Dense retrieval.
4. Hybrid fusion.
5. Graph expansion over repository structure.
6. Reranking.
7. Budgeted hierarchical packing with:
   - task summary,
   - localization map,
   - symbol cards,
   - targeted code excerpts,
   - optional grounded plan.

## 6. Benchmark Plan

### Development Benchmarks

- Small pilot subset of `SWE-bench Verified`.
- Small pilot subset of `ContextBench Verified`.

These are used only to validate the harness, the logging, and the condition
setup. They are not enough for final claims.

### Primary Reporting Benchmarks

- `SWE-bench Verified`
  - Purpose: end-to-end issue resolution.
- `ContextBench`
  - Purpose: retrieval precision/recall/F1 and process-aware evaluation.

### Secondary Benchmarks

- `SWE-ContextBench`
  - Purpose: related-task context reuse, only if we pursue reuse claims.
- `ReCUBE`
  - Purpose: context utilization after retrieval, useful as a phase-two or
    appendix benchmark.

## 7. Experimental Conditions

These conditions are the primary comparison set.

### C0: No Retrieval

The model gets the task only. No repository context is injected. This is the
minimal lower bound.

### C1: Observation Masking

The model interacts with tools, but tool observations are truncated to a fixed
budget. This is a serious efficiency baseline.

### C2: Flat BM25 Retrieval

Lexical top-k files or snippets are injected without graph structure.

### C3: Flat Hybrid Retrieval

Lexical and dense retrieval are fused, but packed as a flat top-k context.

### C4: Tool-Only Exploration

No initial injected pack. The model navigates with tools interactively.

### C5: RepoGraphPack

Our graph-guided, budgeted hierarchical injection method.

## 8. Primary Metrics

### End-to-End Metrics

- `resolution_rate`
- `tests_passed`
- `turn_count`
- `wall_time_seconds`
- `input_tokens`
- `output_tokens`
- `cached_input_tokens`
- `estimated_cost_usd`

### Retrieval Metrics

- `context_precision`
- `context_recall`
- `context_f1`
- file-level coverage,
- span-level coverage,
- retrieval efficiency per 1k injected tokens.

### Process Metrics

- retrieved artifact count,
- injected token count,
- tools used,
- files read,
- snippets injected,
- retrieval skipped vs triggered.

## 9. Primary Hypotheses

### H1

`RepoGraphPack` improves context precision and context F1 over flat retrieval.

### H2

`RepoGraphPack` improves resolution rate or success-per-token over observation
masking and tool-only exploration.

### H3

Hierarchical packing outperforms flat top-k concatenation under equal token
budgets.

### H4

Selective or reduced retrieval helps on locally-scoped tasks where extra
repository context would mostly add noise.

## 10. Evaluation Rules

- Same base model across all conditions within a comparison table.
- Same repo snapshot for every condition on a given task.
- Same max-turn policy for every condition on a given benchmark.
- Same patch application and test execution pipeline.
- No use of gold patches or gold context during generation.
- Gold context may only be used offline for scoring.
- A task excluded for one condition must be excluded for all conditions in the
  same comparison set.

## 11. Development vs Final Split Policy

- Pilot tasks are for plumbing, not for headline results.
- After the pilot, we freeze:
  - primary benchmarks,
  - primary conditions,
  - primary metrics,
  - exclusion rules.
- Ablations can be added later, but they must not replace the frozen main
  comparison.

## 12. Statistical Plan

Primary reporting should include:

- paired bootstrap confidence intervals,
- paired significance tests where appropriate,
- effect sizes,
- per-repository breakdowns,
- per-complexity breakdowns,
- budget sensitivity curves.

We will not rely on a single average metric without uncertainty estimates.

## 13. Artifact Logging Requirements

Each run must save:

- benchmark name,
- task id,
- repo + commit,
- condition,
- prompt bundle,
- retrieved artifacts,
- injected sections,
- turn-level usage,
- patch output,
- test result,
- trajectory export when the benchmark requires it.

## 14. Exit Criteria for the First Paper Draft

We can begin writing the full paper only after:

1. two public benchmarks run end to end,
2. all primary conditions execute through the same harness,
3. pilot results expose no obvious validity issues,
4. we have at least one full result table and one failure-analysis slice.


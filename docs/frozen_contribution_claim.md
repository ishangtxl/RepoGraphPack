# Frozen Contribution Claim

This document freezes the paper-facing contribution claim for
`RepoGraphPack`.

It exists to keep the project scientifically honest while we scale the
evaluation.

## 1. One-Paragraph Claim

`RepoGraphPack` is an open, budgeted repository-context system for coding
agents that combines flat retrieval with a dual-graph view of the repository
and the task. Its main contribution is not merely “using a graph,” but using
graph-structured repository and task signals to select a smaller, more
task-aligned context pack, guide the agent toward likely change regions, and
reduce wasted exploration. The expected paper result is that this method
improves retrieval quality and localization fidelity on official process-aware
benchmarks, while also revealing that better localization does not
automatically close the downstream repair gap.

## 2. Primary Contribution Claims

### Claim A: Method

We contribute an open dual-graph context pipeline with:

- a static repository graph over files, symbols, imports, and test links,
- a task graph over issue terms, symbol hints, and test targets,
- graph-guided reranking on top of strong flat retrieval,
- budgeted snippet packing rather than unconstrained file dumping,
- and runner-side guidance that pushes the model toward editing the highest
  value regions instead of broad repeated exploration.

### Claim B: Efficiency Mechanism

We contribute an explicit token-waste reduction strategy based on:

- path-aware demotion of docs/examples/meta files for bug-fix tasks,
- local gating when one source file clearly dominates,
- strict limits on injected file count and snippet count,
- excerpt budgeting instead of full-file inclusion,
- and graph-conditioned suppression of redundant search once enough evidence is
  available.

### Claim C: Scientific Finding

We contribute empirical evidence that:

- graph-guided context can improve where the model looks,
- especially on harder tasks where flat retrieval is less stable,
- but improved localization alone does not guarantee higher end-to-end repair
  success.

This retrieval-to-repair gap is part of the contribution, not an embarrassment
to hide.

## 3. What We Are Not Claiming

We are **not** claiming:

- that BM25, hybrid retrieval, or code graphs are individually new,
- that `RepoGraphPack` universally lowers total token usage on every task,
- that better retrieval automatically yields better `% resolved`,
- that our current method is the best end-to-end coding agent overall,
- or that the private Dual-Graph implementation has been reproduced exactly.

## 4. Allowed Headline Framing

The paper may say:

- `RepoGraphPack` is an open, budgeted dual-graph context method,
- it improves process-aware localization on public coding benchmarks,
- and it exposes a measurable retrieval-to-repair gap.

The paper should **not** say:

- `RepoGraphPack` solves token efficiency in general,
- `RepoGraphPack` is cheaper than all baselines,
- or `RepoGraphPack` consistently improves final repair success across all
  tasks.

## 5. Minimum Evidence Needed

The claim is valid only if the frozen evaluation shows at least one of the
following on the official verified benchmark runs:

- better file/symbol/span/line retrieval quality than the strongest flat
  baseline,
- better edit-localization signal on hard tasks,
- or comparable repair success with meaningfully better retrieval efficiency or
  tighter context control.

If the official results show no retrieval advantage, we must narrow the claim.

## 6. Current Honest Status

Today, the strongest honest interim statement is:

- `hybrid_flat` is a strong simple baseline and is currently cheaper on at
  least one solved public task,
- `graph_pack` is currently strongest on a harder public task at localization,
- and the main unresolved bottleneck is now edit quality after the correct code
  region has already been identified.

## 7. Frozen Paper Thesis

The paper thesis is:

**Better repository context selection should be evaluated as a process problem,
not only as a final-resolution problem. `RepoGraphPack` is valuable if it can
show that graph-guided budgeted context materially improves localization and
context discipline on official benchmarks, even when the final repair loop
still remains imperfect.**

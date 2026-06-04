# Code Review Graph Study Notes

This note records what is useful for `RepoGraphPack` after reviewing
`tirth8205/code-review-graph`.

This project is closer to our setting than Graphify. It is code-focused,
Tree-sitter based, MCP-oriented, and explicitly motivated by reducing token
waste in AI coding workflows. The main difference is scope: `code-review-graph`
is built around code review and blast-radius analysis for changed files, while
`RepoGraphPack` is built around issue-conditioned context selection for public
coding-agent benchmarks.

## What Code Review Graph Appears To Do

`code-review-graph` builds a persistent local graph of a repository in SQLite.
It parses source files with Tree-sitter, stores nodes for code entities, stores
edges for relations such as calls, imports, inheritance, and tests, and exposes
the graph through MCP tools for coding assistants.

Its core workflow is:

```text
source repo -> Tree-sitter parser -> SQLite graph -> graph queries / blast radius -> minimal review context
```

Notable features:

- incremental graph updates from file saves and git commits,
- blast-radius analysis for changed files,
- risk-scored review guidance,
- test-gap detection,
- compact MCP tools such as `get_minimal_context`,
- graph traversal with explicit token budgets,
- hub, bridge, knowledge-gap, and surprising-connection analysis,
- token-efficiency benchmarks,
- search-quality benchmarks,
- build-performance benchmarks,
- and multi-platform assistant integration.

## Ideas Worth Adding To Our Study

### 1. Add Patch Impact Diagnostics

The strongest useful idea is blast-radius analysis.

For our benchmark, we can adapt this after a model produces a patch:

- changed files,
- changed functions/classes,
- caller/dependent files within 1-2 graph hops,
- test files connected to the changed region,
- whether the final patch touches a hub or bridge node,
- and whether the changed region has direct or transitive test coverage.

This would let us distinguish between:

- the model edited the right region with low collateral impact,
- the model edited the right file but a broad/high-risk function,
- the model patched a hub without validating dependents,
- or the model made a low-risk local edit but still failed.

That would strengthen the retrieval-to-repair-gap story.

### 2. Add Risk-Scored Context Ranking

The reviewed project computes review risk using signals like flow
participation, cross-community callers, test coverage gaps, security-sensitive
names, and caller count.

For `RepoGraphPack`, these can become optional ranking features:

- boost source files/functions with many callers only when the issue suggests a
  behavioral or integration bug,
- prioritize files connected to failing tests,
- down-rank high-degree generic hubs unless the task explicitly names them,
- surface test gaps in the context report,
- and mark high-risk candidate regions before the model edits.

This should be an analysis/ranking layer, not an excuse to always include large
hubs.

### 3. Add Minimal-First Context Routing

`code-review-graph` has an ultra-compact `get_minimal_context` style entry
point that returns graph stats, risk, top entities, and suggested next tools.

Our equivalent could be a first section in `context_report.md`:

- repository size and estimated full-repo tokens,
- top selected files,
- top likely change regions,
- primary evidence types,
- uncertainty/gaps,
- and the next recommended action for the agent.

This is useful because current `graph_pack` context can still be too rich or
too scattered. A minimal-first report would make the injected context easier to
audit and possibly easier for the runner to follow.

### 4. Compare Naive File, Diff, And Packed Context

Their eval separates:

- naive tokens from full changed-file contents,
- standard tokens from git diff,
- graph tokens from review context.

For our paper, the analogous table should be:

- full repository source tokens,
- gold patch file tokens,
- benchmark issue/test text tokens,
- injected context tokens,
- total run input tokens,
- and useful retrieval per 1k injected tokens.

This would make the cost story more precise than simply reporting total model
input tokens.

### 5. Add Search MRR As A Small Sanity Benchmark

`code-review-graph` uses expected-query configs and reports reciprocal rank.

We should not replace ContextBench with hand-written queries, but a small MRR
sanity suite could still be useful for development:

- query: issue title or extracted symbol hint,
- expected: gold file or gold symbol,
- metric: first gold rank and reciprocal rank.

This would catch obvious ranking regressions before running expensive agent
chunks.

### 6. Add Graph Analysis Metrics To Result Tables

Several of its analysis tools map cleanly to paper diagnostics:

- hub-node involvement,
- bridge-node involvement,
- knowledge gaps,
- surprising cross-community edges,
- test-gap count,
- community dispersion,
- and graph traversal depth from task/test seed to selected files.

These are not primary official metrics, but they can explain why a context pack
is precise, noisy, or brittle.

### 7. Add A Token-Budgeted Traversal Ablation

The project exposes BFS/DFS traversal from a matched node with a token budget.

This reinforces the value of adding a `graph_bfs_pack` ablation:

- seed with task terms or test targets,
- traverse graph neighbors under a fixed token budget,
- pack snippets without hybrid reranking,
- compare against `hybrid_flat` and full `graph_pack`.

If this simple ablation performs close to `graph_pack`, our novelty claim must
shift toward auditability/evaluation rather than scoring sophistication. If it
performs worse, it strengthens the case for task-aware dual-graph ranking.

## Ideas Not Worth Adopting As Core Claims

### Code Review As The Main Benchmark

The reviewed project is centered on changed-file review. Our work is centered
on issue-conditioned bug repair and official benchmark localization. We should
borrow diagnostics, not replace our benchmark with PR-review tasks.

### Graph-Derived Ground Truth

Their impact-accuracy benchmark compares predicted impact against files
derived from changed files plus graph import/call relationships. That is useful
for internal evaluation, but for our paper we should avoid letting the same
graph define both predictions and ground truth. Official ContextBench/SWE-bench
labels should remain the main evidence.

### Broad Platform Support

MCP install support across many coding tools is good product engineering, but
it is not central to our paper. We already have runner abstractions for Foundry
and Claude Code.

### Multi-Language Parser Breadth

The broad language support is impressive, but our frozen main benchmark is
Python. Expanding parser coverage now would distract from evaluation quality.

## Concrete Additions For RepoGraphPack

Recommended implementation additions:

1. Generate `context_report.md` per run.
2. Add naive/full-repo, gold-file, injected-context, and total-run token
   accounting to evaluation bundles.
3. Add evidence labels for every selected file/snippet.
4. Add patch-impact diagnostics after model output: changed functions, graph
   dependents, test-gap count, hub/bridge involvement, and blast-radius size.
5. Add graph-analysis diagnostics to the summary script and paper tables.
6. Add `graph_bfs_pack` as a simple traversal baseline/ablation.
7. Add a cheap MRR-style localization sanity check for development runs.

Recommended paper additions:

1. Related-work paragraph separating persistent code-review graphs from
   benchmarked issue-conditioned context packing.
2. A diagnostic table showing context compression and patch-impact metrics.
3. A figure showing how a model patch maps back onto selected context, graph
   neighbors, and tests.
4. A limitation that graph-derived impact metrics are explanatory diagnostics,
   not replacements for official benchmark labels.

## Bottom Line

The most useful takeaway from `code-review-graph` is the review-oriented
diagnostic layer:

- blast radius,
- risk scoring,
- test-gap detection,
- minimal-first context,
- token-budgeted traversal,
- and benchmark tables that separate token efficiency, impact accuracy, search
  quality, and build performance.

For `RepoGraphPack`, this points to the next high-value engineering direction:
not another retrieval tweak, but richer evaluation artifacts that explain what
the selected context and final patch imply structurally.

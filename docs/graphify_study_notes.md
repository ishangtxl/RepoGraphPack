# Graphify Study Notes

This note records what is useful for `RepoGraphPack` after reviewing
`safishamsi/graphify`.

The goal is not to reuse Graphify's technical idea directly. Graphify is a
general multimodal knowledge-graph tool for code, documents, PDFs, images,
audio, and video. Our work is narrower: benchmarked repository-context
selection for coding agents on public repair/localization tasks.

The useful overlap is in evaluation framing, auditability, and token-accounting
language.

## What Graphify Appears To Do

Graphify builds a persistent graph over a project or mixed corpus, then exports
human- and agent-readable artifacts such as `graph.json`, `graph.html`, a
`GRAPH_REPORT.md`, and optional wiki-style community pages.

Its pipeline is organized as:

```text
detect -> extract -> build_graph -> cluster -> analyze -> report -> export
```

It emphasizes:

- deterministic AST extraction for code,
- semantic extraction for non-code material,
- graph community detection,
- "god node" and surprising-connection reports,
- explicit confidence labels such as `EXTRACTED`, `INFERRED`, and `AMBIGUOUS`,
- persistent graph artifacts for repeated agent use,
- and token-reduction reporting against a naive full-corpus baseline.

## Ideas Worth Adding To Our Study

### 1. Add a Naive Full-Repository Token Baseline

Graphify reports token reduction as:

```text
naive corpus tokens / graph query context tokens
```

We should add a similar accounting table, but adapted to coding-agent
benchmarks:

- naive source repo token estimate,
- injected context tokens per condition,
- total model input tokens per run,
- retrieved useful-line precision per 1k injected tokens,
- resolved rate per 1k input tokens where available.

This would make our "token waste" discussion much clearer. Right now we talk
about budgeted context and total run tokens, but we do not consistently show
the compression ratio against the full repository.

### 2. Add an Audit Report Per Context Pack

Graphify's `GRAPH_REPORT.md` is useful because it turns a graph into a short
human-readable audit trail.

We should add a `context_report.md` artifact per run with:

- selected files,
- selected snippets,
- why each file was included,
- whether the evidence came from lexical retrieval, graph neighbors, tests, or
  symbol hints,
- dropped generic hubs,
- likely change regions,
- and known gaps.

This would strengthen both reproducibility and qualitative analysis. It also
makes the method easier for reviewers to inspect without reading raw JSON
bundles.

### 3. Track Evidence Type: Extracted vs Inferred

Graphify labels edges as `EXTRACTED`, `INFERRED`, or `AMBIGUOUS`.

Our graph currently mixes several kinds of signals:

- direct source facts such as imports and definitions,
- benchmark-derived test links,
- lexical issue matches,
- symbol hints,
- heuristic subtree or locality boosts.

We should expose these as evidence labels in the context bundle and report.
This would let us ask whether failures come from reliable structural evidence
or from weaker inferred heuristics.

### 4. Report Graph Path Quality, Not Only Retrieval Quality

Graphify's reports focus on communities, hubs, and surprising connections. For
our setting, the equivalent paper metrics could be:

- generic-hub rate: how often `__init__.py`, `utils`, `exceptions`, or package
  roots enter the pack,
- community dispersion: how many source subtrees the pack spans,
- gold-path distance: graph distance from initial selected files to gold files,
- test-to-source distance: distance from failing tests to selected source files,
- and first-gold-step: how early the trajectory reaches a gold file.

These are especially useful because our chunk-0 diagnosis showed that early
generic hub selection can destroy trajectory AUC even when final coverage is
reasonable.

### 5. Include a Small-Corpus vs Large-Corpus Framing

Graphify explicitly says small corpora may not show compression wins because
they fit in context, while larger corpora are where graph compression matters.

We should adopt this framing carefully:

- on tiny tasks, graph context may help mainly with structure and explanation,
- on medium/large repositories, graph context should be evaluated for token
  reduction and search discipline,
- therefore our paper should not overclaim cost reduction from a two-task pilot
  slice.

This supports our existing conservative thesis.

### 6. Add a Simple Graph-BFS Baseline Or Ablation

Graphify's token benchmark uses a BFS-style query subgraph around matching
nodes. We do not need to copy the implementation, but a simple ablation would
be useful:

- `graph_bfs_pack`: seed from task terms, take bounded graph neighbors, no
  hybrid reranking,
- compare against `hybrid_flat` and `graph_pack`,
- show whether our value comes from the full dual-graph scoring/packing logic
  or merely from graph neighborhood expansion.

This would make the contribution claim cleaner.

## Ideas Not Worth Adopting Right Now

### Multimodal Extraction

Graphify's support for PDFs, images, audio, video, and mixed research corpora
is impressive, but it does not fit our benchmark problem. It would distract
from the paper unless we pivoted to knowledge-base construction rather than
coding-agent repair.

### Community Detection As The Core Method

Graphify uses community detection for explainability and corpus navigation.
For our benchmark, the task is not general understanding; it is selecting the
smallest useful context for a concrete bug. Community detection may be useful
as an analysis feature, but it should not become the central algorithm unless
we have strong evidence.

### Always-On Hooking As Novelty

Graphify's always-on assistant hooks are useful product engineering. Our work
already has runner-side guidance and context injection. We can mention this as
related engineering context, but it should not be our novelty claim.

## Concrete Additions For RepoGraphPack

Recommended implementation additions:

1. Add `context_report.md` generation beside `evaluation_bundle.json`.
2. Add naive repository token estimates to each evaluation bundle.
3. Add evidence labels for retrieval/graph signals in selected artifacts.
4. Add graph-quality diagnostics: generic-hub rate, community dispersion,
   first-gold-step, and graph distance to gold files where labels exist.
5. Add a `graph_bfs_pack` ablation after the current result aggregation script.

Recommended paper additions:

1. Related work paragraph positioning Graphify-style graph memory systems as
   broad corpus-navigation tools, while framing `RepoGraphPack` as a narrower
   benchmarked coding-agent context method.
2. A token-reduction table comparing full-repo tokens, injected-context tokens,
   and total run tokens.
3. A qualitative audit figure showing one `context_report.md` with selected
   files, evidence types, and dropped hubs.
4. A limitations paragraph saying graph structure is valuable for navigation
   and auditability, but does not automatically solve edit quality.

## Bottom Line

The main thing we should take from Graphify is not its multimodal graph
construction. The strongest addition for our study is an audit-and-accounting
layer:

- clearer token compression accounting,
- evidence-labeled context packs,
- human-readable context reports,
- and graph-quality diagnostics that explain why a pack was sharp, noisy, or
  too narrow.

These additions would make our paper more credible even if `graph_pack` remains
a trade-off rather than a clean win over `hybrid_flat`.

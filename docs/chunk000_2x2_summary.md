# Chunk-0 2x2 Summary

This note summarizes the first completed 2x2 comparison on the frozen
`ContextBench` verified chunk-0.

Chunk:

- `manifests/contextbench_verified_python_chunk000.jsonl`

Tasks:

- `SWE-Bench-Verified__python__maintenance__bugfix__deb49033`
- `SWE-Bench-Verified__python__maintenance__bugfix__71f348da`

Compared cells:

- Foundry runner + `hybrid_flat`
- Foundry runner + `graph_pack`
- Claude Code runner + `hybrid_flat`
- Claude Code runner + `graph_pack`

## 1. Official Chunk Averages

| Cell | File Prec | Line Prec | File Cov | Line Cov | AUC Line | Redundancy Line |
|---|---:|---:|---:|---:|---:|---:|
| Foundry + `hybrid_flat` | `0.513889` | `0.112217` | `0.888889` | `0.863036` | `0.749634` | `0.676264` |
| Foundry + `graph_pack` (latest fixed frontier) | `0.475` | `0.105202` | `0.888889` | `0.607717` | `0.457425` | `0.290423` |
| Claude Code + `hybrid_flat` | `0.463636` | `0.08161` | `0.944444` | `0.863036` | `0.726173` | `0.084227` |
| Claude Code + `graph_pack` | `0.443182` | `0.148359` | `0.888889` | `0.863036` | `0.598086` | `0.144614` |

## 2. Main Findings

### A. `hybrid_flat` remains the strongest simple baseline

It is still the most reliable overall retrieval condition across the two
runners.

### B. Claude Code materially changes the behavior of the same retrieval method

Compared with the Foundry-backed `hybrid_flat` run, Claude Code:

- dramatically reduced trajectory redundancy,
- kept coverage and AUC broadly competitive,
- but did not improve precision.

### C. `graph_pack` still does not dominate

Across both runners:

- `graph_pack` tends to produce sharper line-level localization,
- but still gives up too much process coverage or file-level stability,
- so it does not yet beat `hybrid_flat` cleanly on this chunk.

### D. Runner quality matters, but does not erase method differences

The Claude Code runner improved the behavior of both methods relative to the
earlier Foundry-backed runs, but:

- it did not make `graph_pack` obviously superior,
- and it did not solve either task end to end.

## 3. Best Current Interpretation

The current evidence supports the following more precise story:

1. Repository context method quality matters.
2. Runner quality also matters.
3. A stronger runner can reduce redundancy substantially.
4. But even with a stronger runner, `graph_pack` is still not yet stronger than
   the simple hybrid baseline on this first frozen chunk.

## 4. Recommended Next Step

Do not launch many more chunks blindly yet.

Instead choose one of these two paths:

1. paper-analysis path
   - freeze this 2x2 chunk as the first serious public comparison,
   - write the analysis section around it,
   - then scale after the narrative is stable

2. graph improvement path
   - make one more general graph-pack change targeted at process coverage,
   - rerun the same chunk once,
   - only scale if the graph method finally improves over `hybrid_flat`

The recommended path is `1` unless we already have a very specific,
generalizable graph-pack fix in mind.

# RepoGraphPack Q1 Paper Evidence Audit

This audit summarizes the current evidence package for RepoGraphPack and what remains before the work can be positioned as a strong paper. It replaces the older retrieval-only framing with the current ContextBench localization evidence and the new Codex CLI + Azure OpenAI `gpt-5.5` patch-producing repair evidence.

## Executive Summary

RepoGraphPack now has two credible evidence tracks:

1. **Context/localization:** On the checked-in official ContextBench verified-Python artifact, full `graph_pack` is the strongest condition on File F1, Line F1, AUC File, and AUC Line.
2. **Downstream repair:** On a paired 100-task SWE-bench Verified slice using Codex CLI with Azure OpenAI `gpt-5.5`, `graph_pack` reaches `81/100` Pass@1 versus `56/100` for `bm25_flat` and `53/100` for `hybrid_flat`.

An equal-budget flat-baseline run now partially addresses the main budget confound. With graph-style packing knobs on the same 100 tasks, `bm25_flat_equal_budget` reaches `72/100` and `hybrid_flat_equal_budget` reaches `75/100`. This closes much of the original gap, so budget mattered. `graph_pack` remains higher as a point estimate at `81/100`, but the paired equal-budget differences are not statistically significant at 0.05. Draft 1 should say this plainly.

The paper can now make a cautious downstream repair claim over flat retrieval baselines for the 100-task slice. It should still be precise: the strongest current downstream evidence is a 100-task slice, not full SWE-bench Verified, and the no-call graph ablation is nearly as strong as full `graph_pack` on repair.

Important reproducibility note: a later same-image mechanism rerun produced `graph_pack = 91/100`, and three frozen-image `graph_pack` replicates scored `91/100`, `90/100`, and `88/100`. The paper should still keep `81/100` as the main paired repair result because the flat baselines were not replicated under the same replicate protocol. The replicate packet is useful as reproducibility evidence, not as a replacement for the paired comparison table.

## Draft Figures

The first draft can use these generated SVG figures:

| Figure | Path | Purpose |
|---|---|---|
| ContextBench File/Line F1 | `outputs/figures/contextbench_file_line_f1.svg` | Main localization result. |
| Repair100 Pass@1 | `outputs/figures/repair100_pass1.svg` | Main downstream repair result. |
| Paired wins/losses | `outputs/figures/repair100_paired_wins_losses.svg` | Task-level paired comparison against `graph_pack`. |
| Mechanism ablation | `outputs/figures/repair100_mechanism_ablation.svg` | No-call, line anchoring, and budget ablations. |
| Tokens vs Pass@1 | `outputs/figures/repair100_token_vs_pass1.svg` | Shows the token/cost caveat. |

![ContextBench File/Line F1](figures/contextbench_file_line_f1.svg)

![Repair100 Pass@1](figures/repair100_pass1.svg)

## Core Results For The Paper

### ContextBench Verified Python Localization

The current official table is sourced from `artifacts/contextbench_official/full266_v3_gpt55/official_metrics_5way.md` and `.csv`.

| Condition | Valid / Total | Official File F1 | Official Line F1 | AUC File | AUC Line |
|---|---:|---:|---:|---:|---:|
| `bm25_flat` | 262 / 262 | 0.176322 | 0.011241 | 0.212581 | 0.008658 |
| `hybrid_flat` | 261 / 262 | 0.098765 | 0.005037 | 0.104891 | 0.002049 |
| `graph_pack_no_call` | 262 / 262 | 0.259259 | 0.077049 | 0.362904 | 0.075924 |
| `graph_pack` | 262 / 262 | 0.284392 | 0.085157 | 0.412493 | 0.089018 |

Interpretation: graph-guided context packing improves official file and line localization over flat BM25 and flat hybrid baselines. It also improves over the no-call ablation on localization, which suggests call expansion helps retrieval/localization.

### SWE-bench Verified Repair100 Paired Pass@1

The primary repair artifact is:

- Report: `run_data/reports/20260507_swebench_verified_codex_cli_gpt55_repair100_paired_comparison_v1.md`
- Summary: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_paired_comparison_v1.json`
- Task IDs: `run_data/manifests/20260507_swebench_verified_codex_cli_gpt55_repair100_task_ids.txt`

Run contract:

- Benchmark: `swebench_verified`
- Agent backend: `codex_cli`
- Provider/model: Azure OpenAI `gpt-5.5`
- Codex policy: `full_auto=true`, `approval_policy=never`, `sandbox=workspace-write`
- Image digest: `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400`
- Codex CLI: `codex-cli 0.128.0`
- Manual intervention: none after task failures

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 56/100 | 0.5600 | [0.4623, 0.6533] | 100/100 | 69/100 | 100/100 | 100/100 |
| `hybrid_flat` | 53/100 | 0.5300 | [0.4329, 0.6249] | 100/100 | 62/100 | 100/100 | 100/100 |
| `graph_pack_no_call` | 78/100 | 0.7800 | [0.6893, 0.8500] | 100/100 | 87/100 | 100/100 | 100/100 |
| `graph_pack` | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 100/100 |

Validity wording:

- `patch_nonempty = 100/100` for every condition.
- `tests_recorded = 100/100` for every condition.
- `eval_bundle_saved = 100/100` and `telemetry_saved = 100/100` for every condition.
- `patch_applied` is not an exclusion filter and is not 100/100: `bm25_flat=69/100`, `hybrid_flat=62/100`, `graph_pack_no_call=87/100`, `graph_pack=90/100`.

### Paired Wins/Losses And Sign Tests

Paired tests use discordant task outcomes versus full `graph_pack`. The reported p-values are exact two-sided sign tests, equivalent to an exact McNemar-style test on discordant pairs.

| Baseline | graph_pack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Discordant Pairs | Exact Two-Sided p |
|---|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 34 | 9 | 47 | 10 | 43 | 0.00017016 |
| `hybrid_flat` | 36 | 8 | 45 | 11 | 44 | 0.00002545 |
| `graph_pack_no_call` | 6 | 3 | 75 | 16 | 9 | 0.50781250 |

Interpretation:

- The repair gain over flat baselines is statistically strong on the 100-task paired slice.
- There is not strong evidence that call expansion improves repair Pass@1 yet. `graph_pack_no_call` is a strong ablation and must be discussed honestly.
- Localization and repair tell slightly different stories: call expansion helps ContextBench localization, but the current repair slice does not show a significant Pass@1 gain from call expansion.

### Repair100 Reproducibility Audit And Mechanism Rerun

After the paired result, a same-image mechanism rerun produced:

| Condition | Resolved / 100 | Use |
|---|---:|---|
| `graph_pack` | 91/100 | mechanism rerun only |
| `graph_pack_no_call` | 90/100 | mechanism rerun only |
| `graph_pack_no_line_anchoring` | 86/100 | supported mechanism ablation |
| `graph_pack_smaller_budget` | 83/100 | supported budget ablation |
| `graph_pack_larger_budget` | 80/100 | supported budget ablation |

Audit artifact: `run_data/reports/20260507_swebench_verified_codex_cli_gpt55_repair100_repro_audit.md`.

The audit found identical task IDs, manifest SHA, git commit, Codex CLI version, model catalog checksum, max turns, and default context budget. It also found a different image digest/tag and ten per-task flips from unresolved to resolved, all associated with paired-run Codex subprocess return code `1` and rerun return code `0`. A follow-up `graph_pack` replicate packet on the paired image/config scored `91/100`, `90/100`, and `88/100` with mean `89.67/100` and sample standard deviation `1.53` tasks. Therefore, the safest interpretation is:

- use `81/100` for the paired repair table against flat baselines;
- use the `91/100` same-image rerun only to discuss mechanism trends;
- include the graph-only replicate packet as a reproducibility appendix;
- do not replace the paired `81/100` headline unless BM25/hybrid/no-call are also replicated.

Mechanism interpretation from the rerun: line anchoring appears useful, budget discipline matters, and call expansion still has weak/no evidence as the repair-critical component.

### Token And Efficiency Metrics

| Condition | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens | Resolved / 1M Input Tokens | Resolved / 1M Input+Output Tokens |
|---|---:|---:|---:|---:|---:|
| `bm25_flat` | 122032.69 | 1256.34 | 747.61 | 4.5889 | 4.5422 |
| `hybrid_flat` | 127022.92 | 1196.84 | 748.83 | 4.1725 | 4.1335 |
| `graph_pack_no_call` | 302458.29 | 2706.95 | 1982.42 | 2.5789 | 2.5560 |
| `graph_pack` | 287823.19 | 2641.90 | 1990.12 | 2.8142 | 2.7886 |

Interpretation: `graph_pack` solves many more tasks, but it uses more input context than flat baselines in this setup. The paper should claim higher repair success, not lower total token cost, unless a follow-up budget-controlled experiment proves cost reduction.

### Equal-Budget Flat Baselines

The equal-budget flat-baseline artifact is:

- Report: `run_data/reports/20260507_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1.md`
- Summary: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1.json`
- Per-task CSV: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1_per_task.csv`

Run contract:

- Benchmark: `swebench_verified`
- Agent backend: `codex_cli`
- Provider/model: Azure OpenAI `gpt-5.5`
- Conditions: `bm25_flat_equal_budget`, `hybrid_flat_equal_budget`
- Actual retrievers: `bm25_flat`, `hybrid_flat`
- Packing control: local retrieval gate disabled, `max_injected_files=3`, `max_snippets_per_file=2`
- Image digest: `sha256:fc4994a9a9e7aa4c18a4648dcbaf8c51209c89e295d4ed7c544bb507d66b487f`
- Codex CLI: `codex-cli 0.128.0`

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles | Avg Input Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 72/100 | 0.7200 | [0.6251, 0.7986] | 100/100 | 83/100 | 100/100 | 100/100 | 255922.64 | 949.79 |
| `hybrid_flat_equal_budget` | 75/100 | 0.7500 | [0.6570, 0.8245] | 100/100 | 85/100 | 100/100 | 100/100 | 258439.33 | 961.07 |
| `graph_pack` reference | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 100/100 | 287823.19 | 1990.12 |

| Equal-Budget Baseline | GraphPack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Exact Two-Sided p |
|---|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 17 | 8 | 64 | 11 | 0.10775214 |
| `hybrid_flat_equal_budget` | 12 | 6 | 69 | 13 | 0.23788452 |

Interpretation: the equal-budget flat controls make the paper more honest. They show that part of the original flat-vs-graph gap came from conservative flat context packing. `graph_pack` still has the higher point estimate, but the equal-budget paired differences are not significant at 0.05. Also, the control matches packing knobs, not exact realized injected-token count: flat contexts still average roughly 950-961 injected tokens versus roughly 1990 for original paired `graph_pack`.

## Failure Analysis For Draft 1

The repair100 per-task comparison supports a paper-ready failure analysis, but the wording should stay diagnostic rather than overclaim causal mechanisms.

### Graph Wins Over Flat Retrieval

Against `bm25_flat`, `graph_pack` has 34 task wins and 9 task losses. In the 34 graph wins, the BM25 failure categories are:

| BM25 failure category on graph wins | Count |
|---|---:|
| `patch_apply_failure` | 29 |
| `test_failure_after_valid_env` | 5 |

Against `hybrid_flat`, `graph_pack` has 36 task wins and 8 task losses. In the 36 graph wins, the hybrid failure categories are:

| Hybrid failure category on graph wins | Count |
|---|---:|
| `patch_apply_failure` | 32 |
| `test_failure_after_valid_env` | 4 |

Interpretation: the graph context often changes the repair trajectory enough to move tasks from invalid/non-replayable flat-baseline patches into resolved patches. This is strongest as a downstream outcome observation; it should not be framed as proof that every graph component is necessary.

### Flat Wins Over Graph

Flat baselines still win on a minority of tasks:

| Comparison | Flat wins | Graph failure category on flat wins |
|---|---:|---|
| `bm25_flat` over `graph_pack` | 9 | `patch_apply_failure` on 8, `test_failure_after_valid_env` on 1 |
| `hybrid_flat` over `graph_pack` | 8 | `patch_apply_failure` on 7, `test_failure_after_valid_env` on 1 |

Interpretation: graph-guided context is not uniformly better. Some tasks still fail because the produced patch is not replayable or because tests fail after a valid environment is available.

### No-Call Graph Is Close

The no-call graph ablation is close to full `graph_pack`:

| Comparison | Graph wins | No-call wins | Tie resolved | Tie unresolved | p-value |
|---|---:|---:|---:|---:|---:|
| `graph_pack` vs `graph_pack_no_call` | 6 | 3 | 75 | 16 | 0.50781250 |

Interpretation: call expansion improves ContextBench localization, but this 100-task repair slice does not show a statistically significant Pass@1 improvement from call expansion. The paper should emphasize graph-guided context selection broadly, not call expansion alone.

### Localization Is Helpful But Not Sufficient

The repair run also shows a localization-to-repair gap. Among unresolved `graph_pack` tasks, 14 still had nonzero file-level localization signal. Conversely, 32 resolved `graph_pack` tasks had zero file-level F1 in the local repair report. This means:

- better context often helps repair,
- but repair success also depends on model behavior, patch validity, environment fidelity, and test execution,
- so ContextBench localization and SWE-bench repair should be presented as complementary evidence rather than interchangeable metrics.

### Failure Buckets For `graph_pack`

For the paired 100-task `graph_pack` run:

| Outcome bucket | Count |
|---|---:|
| `resolved` | 81 |
| `patch_apply_failure` | 10 |
| `test_failure_after_valid_env` | 6 |
| `python_version_compatibility_failure` | 1 |
| `test_dependency_failure` | 1 |
| `repair_env_failure` | 1 |

These buckets should appear in the discussion or appendix so reviewers can see that unresolved tasks are not hidden behind the headline Pass@1 number.

## Smoke And Stability Run History

The repair pipeline progressed through staged gates:

1. One-task Codex CLI + Azure OpenAI `gpt-5.5` smoke run.
2. Fifteen-task stability runs used to harden the repair environment and artifact capture.
3. Twenty-five-task paired stability result:
   - `bm25_flat`: 22/25
   - `hybrid_flat`: 22/25
   - `graph_pack_no_call`: 23/25
   - `graph_pack`: 23/25
4. One-hundred-task paired repair result:
   - `bm25_flat`: 56/100
   - `hybrid_flat`: 53/100
   - `graph_pack_no_call`: 78/100
   - `graph_pack`: 81/100

The 25-task slice should be described as an early stability result. The 100-task paired slice is the first paper-relevant downstream repair result.

## What The Paper Can Now Claim

Strong, defensible claim:

> RepoGraphPack improves Python repository context localization on official ContextBench verified-Python metrics and improves downstream Codex CLI `gpt-5.5` repair Pass@1 over flat BM25 and hybrid retrieval baselines on a paired 100-task SWE-bench Verified slice.

Cautious call-expansion claim:

> Call expansion improves localization metrics, but the current 100-task repair slice does not show a statistically significant Pass@1 improvement over the no-call graph ablation.

Avoid:

- Claiming full SWE-bench Verified Pass@1 until a full 500-task run is completed.
- Claiming call expansion is repair-critical.
- Claiming lower cost or lower token use. The equal-budget control improves flat baselines and leaves exact realized-token matching unresolved.
- Claiming multi-language generality while the graph extractor is Python AST based.

## Remaining Work For A Stronger Paper

### 1. Full repair scale or clear scope

The 100-task repair result is strong. For the final paper, either:

- run the full SWE-bench Verified set if infrastructure and cost allow, or
- explicitly present the 100-task slice as a large paired repair slice and avoid calling it the full benchmark.

### 2. Stronger baselines

Add or clearly discuss missing baselines:

- Agentless-style hierarchical localization,
- tool-only agent exploration,
- long-context budget baseline,
- reranked BM25/hybrid under equal final packing budget,
- stronger embedding or dense retrieval baseline.

### 3. Mechanism ablations

The same-image mechanism rerun now covers no-call, no-line-anchoring, smaller budget, and larger budget. Still missing unsupported ablations:

- no AST symbol scoring,
- no test links,
- no import edges,
- no utility penalty,
- graph hop count sweep.

### 4. Failure taxonomy

The first draft now has a failure-analysis section for the paired 100-task repair run. For a stronger appendix, expand it with selected per-task examples from:

- `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_paired_comparison_v1_per_task.csv`
- raw context reports under `benchmark_runs/20260507_swebench_verified_codex_cli_gpt55_repair100_paired_v1/`

### 5. Reproducibility package

A compact repair100 verification packet should include:

- manifests and exact task IDs,
- Dockerfile and image digest,
- run commands and Azure/Codex config,
- compact raw outputs,
- official prediction JSONL for ContextBench,
- analysis scripts,
- no secrets.

## Recommended Paper Positioning

Best current positioning:

> RepoGraphPack is a Python repository-context method that improves official context localization and downstream repair success over flat retrieval baselines under a reproducible benchmark protocol.

More conservative alternative:

> RepoGraphPack improves official context localization and shows that graph-guided context selection can materially improve repair success over flat retrieval in a 100-task paired SWE-bench Verified slice, while also revealing that better localization does not automatically prove every graph mechanism improves repair.

## Priority Plan

1. Freeze the repair100 paired result and verification packet.
2. Add a reproducible analysis script for paired statistics and report generation.
3. Generate paper figures from ContextBench full266 and repair100 paired results. Done for Draft 1 under `outputs/figures/`.
4. Add failure taxonomy from repair100 outcomes. Draft 1 section added above.
5. Update the full paper draft around the current evidence, not the older retrieval-only story.
6. Incorporate the equal-budget BM25/hybrid baseline result into Draft 1. Done in the current evidence package.
7. Later: decide whether to run full SWE-bench Verified or present the 100-task slice as the largest stable repair result.

## Conclusion

The project is no longer only a retrieval/localization prototype. It now has official ContextBench localization evidence and patch-producing downstream repair evidence. The strongest current paired result is `graph_pack` at `81/100` Pass@1 versus `56/100` for BM25 and `53/100` for hybrid on the paired 100-task repair slice. Equal-budget flat controls improve to `72/100` and `75/100`, so the paper should be honest that context budget explains part of the original gain. The remaining point-estimate advantage still favors graph-guided packing, but the equal-budget paired differences are not statistically significant at 0.05. The other major nuance is that `graph_pack_no_call` is close at `78/100`, so call expansion is not yet proven to be the repair-critical component.

## Sources

- ContextBench paper/docs/leaderboard: https://arxiv.org/abs/2602.05892, https://contextbench.github.io/, https://euniai.github.io/ContextBench/
- SWE-bench paper/site: https://arxiv.org/abs/2310.06770, https://www.swebench.com/SWE-bench/
- SWE-bench Verified: https://openai.com/index/introducing-swe-bench-verified/, https://www.swebench.com/verified.html
- Agentless: https://arxiv.org/abs/2407.01489
- SWE-agent: https://arxiv.org/abs/2405.15793
- RepoCoder: https://aclanthology.org/2023.emnlp-main.151/
- GraphCodeBERT: https://arxiv.org/abs/2009.08366
- CodeRAG-Bench: https://arxiv.org/abs/2406.14497, https://aclanthology.org/2025.findings-naacl.176/
- ACM artifact badging: https://www.acm.org/publications/policies/artifact-review-badging

# RepoGraphPack: Graph-Guided Repository Context for Coding Agents

## Abstract

Coding agents rely heavily on repository context, but flat lexical and hybrid retrieval can miss the structural relationships needed for reliable edits. We introduce RepoGraphPack, a graph-guided repository context packing method that combines task-aware retrieval, static Python code structure, line anchoring, and budgeted snippet injection. We evaluate RepoGraphPack on two complementary tracks: official ContextBench verified-Python localization and downstream patch-producing repair on a paired 100-task SWE-bench Verified slice. On ContextBench, full `graph_pack` improves official File F1 from `0.176322` with BM25 to `0.284392`, and Line F1 from `0.011241` to `0.085157`. On the 100-task repair slice using Codex CLI with Azure OpenAI `gpt-5.5`, `graph_pack` resolves `81/100` tasks, compared with `56/100` for `bm25_flat` and `53/100` for `hybrid_flat`; paired exact sign tests support the gains over flat baselines. Equal-budget flat controls improve to `72/100` for BM25 and `75/100` for hybrid, showing that context budget explains part of the original gap while `graph_pack` retains the higher point estimate. Mechanism and reproducibility analyses show that line anchoring and budget discipline matter, while call expansion is not yet proven as the repair-critical component. The results support graph-guided context selection as a practical way to improve coding-agent repair success, while highlighting the need for careful budget controls and full-benchmark validation.

## 1. Introduction

Modern coding agents can edit large repositories, run tests, and iterate on failures, but their success depends strongly on the context they receive. A model that sees the wrong files may produce plausible but non-replayable patches, while a model that sees the right files can often make a small, targeted edit. This makes repository context selection a central part of coding-agent systems.

Flat retrieval is a natural starting point: BM25 and hybrid retrieval often find textually related files, and long-context models can absorb large snippets. But repositories are structured objects. Functions call other functions, tests encode expected behavior, imports connect modules, and failure-relevant lines often sit in neighborhoods that are not textually obvious from an issue statement. RepoGraphPack studies whether a graph-guided packing strategy can improve both localization and downstream repair.

We separate two questions that are often conflated. First, does the method retrieve and pack better repository context? Second, does that context improve patch-producing repair? We answer the first question with official ContextBench verified-Python localization metrics and the second with a paired 100-task SWE-bench Verified repair slice using Codex CLI and Azure OpenAI `gpt-5.5`.

Our current evidence supports a cautious but meaningful claim: graph-guided repository context improves official localization metrics and improves downstream repair Pass@1 over flat BM25 and hybrid retrieval on a paired 100-task SWE-bench Verified slice. We do not claim full SWE-bench Verified performance, state-of-the-art repair, lower token cost, or multi-language generality.

## 2. Related Work

SWE-bench and SWE-bench Verified frame repository repair as a realistic benchmark for coding agents: systems must understand an issue, edit a real repository, and satisfy tests. RepoGraphPack uses SWE-bench Verified as downstream repair evidence, but only on a frozen 100-task slice in this draft.

ContextBench focuses on repository context localization. It provides a complementary view of whether a method finds the files and lines needed for repair. RepoGraphPack uses official ContextBench verified-Python metrics to evaluate localization separately from downstream repair.

Agentless repair systems and tool-using agents show that much of repository repair can be decomposed into localization, patch generation, and validation. RepoGraphPack is not a replacement for the agent; it is a context-selection method that can feed a patch-producing agent. In our current repair experiments, the agent is Codex CLI configured for Azure OpenAI `gpt-5.5`.

Retrieval-augmented code generation and repository-level code completion systems such as RepoCoder show the value of retrieving repository context for generation. Graph-based code models such as GraphCodeBERT motivate the use of structural relations, but RepoGraphPack uses graph structure operationally at inference time to select and pack context for an agent rather than pretraining a model.

## 3. Method

RepoGraphPack builds a repository context pack for a task. The input is an issue statement, a repository snapshot, and optional test commands. The output is a bounded context bundle injected into a coding agent.

![RepoGraphPack method pipeline](figures/repographpack_method_pipeline.svg)

The method has four stages:

1. **Task-aware seeds.** Lexical and hybrid retrieval identify candidate files and snippets related to the issue statement and tests.
2. **Repository graph expansion.** Python AST structure, imports, tests, and optional call expansion connect candidate snippets to nearby code.
3. **Line anchoring and packing.** The system chooses line-anchored snippets under a context budget, preferring evidence-rich regions over generic repository hubs.
4. **Agent repair.** Codex CLI receives the packed context, edits the workspace, and leaves a patch and telemetry for the benchmark harness.

The main condition is `graph_pack`. The strongest graph ablation is `graph_pack_no_call`, which removes call expansion. Flat baselines use BM25 or hybrid retrieval without graph-guided packing.

## 4. Evaluation Protocol

We evaluate localization and repair separately.

For localization, we use official ContextBench verified-Python outputs from `artifacts/contextbench_official/full266_v3_gpt55/`. We report official File F1, Line F1, and trajectory AUC metrics.

For repair, we use a frozen 100-task SWE-bench Verified slice. All conditions run on the same task IDs with Codex CLI and Azure OpenAI `gpt-5.5`. Pass@1 is `resolved / total` under the benchmark harness. We use one first repair attempt per task, no manual task-specific intervention after failures, no reranking, and no manual patch selection. Validity gates such as nonempty patch, test recording, telemetry, and evaluation bundle capture are reported separately from Pass@1.

The repair slice is not the full SWE-bench Verified benchmark. The current paper claim is scoped to this 100-task paired slice.

## 5. Results: Context Localization

![ContextBench File and Line F1](figures/contextbench_file_line_f1.svg)

| Condition | Valid / Total | Official File F1 | Official Line F1 | AUC File | AUC Line |
|---|---:|---:|---:|---:|---:|
| `bm25_flat` | 262 / 262 | 0.176322 | 0.011241 | 0.212581 | 0.008658 |
| `hybrid_flat` | 261 / 262 | 0.098765 | 0.005037 | 0.104891 | 0.002049 |
| `graph_pack_no_call` | 262 / 262 | 0.259259 | 0.077049 | 0.362904 | 0.075924 |
| `graph_pack` | 262 / 262 | 0.284392 | 0.085157 | 0.412493 | 0.089018 |

RepoGraphPack improves official ContextBench localization over flat BM25 and hybrid baselines. The no-call graph ablation is already much stronger than flat retrieval, and full `graph_pack` further improves localization. This supports the idea that graph structure and call expansion help context localization.

## 6. Results: Downstream Repair

![Repair100 Pass@1](figures/repair100_pass1.svg)

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat` | 56/100 | 0.5600 | [0.4623, 0.6533] | 100/100 | 69/100 | 100/100 | 100/100 |
| `hybrid_flat` | 53/100 | 0.5300 | [0.4329, 0.6249] | 100/100 | 62/100 | 100/100 | 100/100 |
| `graph_pack_no_call` | 78/100 | 0.7800 | [0.6893, 0.8500] | 100/100 | 87/100 | 100/100 | 100/100 |
| `graph_pack` | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 100/100 |

Full `graph_pack` resolves 81 tasks, compared with 56 for BM25 and 53 for hybrid retrieval. The repair gain is not just a localization metric improvement; it appears in resolved benchmark outcomes.

![Paired wins and losses](figures/repair100_paired_wins_losses.svg)

| Baseline | GraphPack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Exact Two-Sided p |
|---|---:|---:|---:|---:|---:|
| `bm25_flat` | 34 | 9 | 47 | 10 | 0.00017016 |
| `hybrid_flat` | 36 | 8 | 45 | 11 | 0.00002545 |
| `graph_pack_no_call` | 6 | 3 | 75 | 16 | 0.50781250 |

The paired tests show strong gains over flat baselines. The no-call graph ablation is close to full `graph_pack`, so call expansion is not yet proven as the repair-critical mechanism.

### Equal-Budget Flat Controls

To test whether the repair gains come only from giving Codex more context, we reran the flat baselines with graph-style packing knobs on the same frozen 100-task set: local retrieval gate disabled, up to 3 files, and up to 2 snippets per file.

| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles |
|---|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 72/100 | 0.7200 | [0.6251, 0.7986] | 100/100 | 83/100 | 100/100 | 100/100 |
| `hybrid_flat_equal_budget` | 75/100 | 0.7500 | [0.6570, 0.8245] | 100/100 | 85/100 | 100/100 | 100/100 |
| `graph_pack` reference | 81/100 | 0.8100 | [0.7222, 0.8749] | 100/100 | 90/100 | 100/100 | 100/100 |

| Baseline | GraphPack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Exact Two-Sided p |
|---|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 17 | 8 | 64 | 11 | 0.10775214 |
| `hybrid_flat_equal_budget` | 12 | 6 | 69 | 13 | 0.23788452 |

The equal-budget flat baselines close much of the original gap, so part of the flat-vs-graph difference was due to conservative flat context packing. `graph_pack` remains higher as a point estimate, but the paired differences against equal-budget flats are not significant at 0.05 on this 100-task slice. This strengthens the paper by making the budget caveat explicit rather than hiding it.

## 7. Ablations And Reproducibility

![Mechanism ablation](figures/repair100_mechanism_ablation.svg)

| Condition | Resolved / 100 | Interpretation |
|---|---:|---|
| `graph_pack` | 91/100 | same-image mechanism rerun |
| `graph_pack_no_call` | 90/100 | call expansion weak for repair |
| `graph_pack_no_line_anchoring` | 86/100 | line anchoring appears useful |
| `graph_pack_smaller_budget` | 83/100 | less context hurts |
| `graph_pack_larger_budget` | 80/100 | more context does not automatically help |

The mechanism runs are not a replacement for the paired BM25/hybrid comparison because they use a later same-image ablation package. They are useful for explaining mechanisms. They suggest that line anchoring and budget discipline matter more than call expansion for this repair slice.

GraphPack-only replicates on the paired image/config scored 91/100, 90/100, and 88/100, with mean 89.67 and sample standard deviation 1.53 tasks. This indicates that the original paired `graph_pack=81/100` is conservative, but it remains the correct headline paired number unless flat baselines are also replicated.

## 8. Failure Analysis

GraphPack wins over flat retrieval often correspond to flat-baseline patch failures. Against BM25, `graph_pack` has 34 wins; BM25's failure categories on those tasks are 29 patch-apply failures and 5 test failures. Against hybrid, `graph_pack` has 36 wins; hybrid's failure categories on those tasks are 32 patch-apply failures and 4 test failures.

Flat baselines still win on some tasks. BM25 wins 9 tasks over `graph_pack`; on those tasks, `graph_pack` has 8 patch-apply failures and 1 test failure. Hybrid wins 8 tasks; `graph_pack` has 7 patch-apply failures and 1 test failure. This shows graph-guided context is not uniformly better.

The no-call graph comparison is especially important. Full `graph_pack` wins 6 tasks over no-call and loses 3. With 75 tasks tied resolved and 16 tied unresolved, this is not strong evidence that call expansion drives repair success. The paper should say graph-guided context helps repair, not that call expansion is the causal driver.

The localization-to-repair relationship is also imperfect. Among unresolved `graph_pack` tasks, 14 still had nonzero file-level localization signal. Conversely, 32 resolved `graph_pack` tasks had zero file-level F1 in the local repair report. Localization helps, but patch validity, environment fidelity, and model behavior still matter.

Representative qualitative cases:

- `SWE-Bench-Verified__python__maintenance__bugfix__4f685b8e` (`pydata/xarray`): `graph_pack` and no-call resolved; BM25 and hybrid failed with patch-apply failures.
- `SWE-Bench-Verified__python__maintenance__bugfix__2d5d4dcd` (`django/django`): `graph_pack` and no-call resolved; BM25 failed tests and hybrid failed patch application.
- `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` (`astropy/astropy`): BM25 and hybrid resolved; `graph_pack` failed tests, showing flat retrieval can still win.
- `SWE-Bench-Verified__python__maintenance__bugfix__0f3c174a` (`sphinx-doc/sphinx`): all conditions failed, showing that better context is not sufficient for every repair.

## 9. Token And Cost Discussion

![Token vs Pass@1](figures/repair100_token_vs_pass1.svg)

| Condition | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens | Resolved / 1M Input Tokens |
|---|---:|---:|---:|---:|
| `bm25_flat` | 122032.69 | 1256.34 | 747.61 | 4.5889 |
| `hybrid_flat` | 127022.92 | 1196.84 | 748.83 | 4.1725 |
| `graph_pack_no_call` | 302458.29 | 2706.95 | 1982.42 | 2.5789 |
| `graph_pack` | 287823.19 | 2641.90 | 1990.12 | 2.8142 |

GraphPack solves more tasks but uses more average input tokens than the original flat baselines. Equal-budget flat controls improve substantially, which means context budget explains part of the original flat-baseline gap. However, `graph_pack` retains the higher point estimate under matched packing-budget controls. The current evidence supports a higher-repair-success claim, not a lower-token-cost claim.

## 10. Limitations

This draft has several important limitations.

First, the repair result is a 100-task SWE-bench Verified slice, not the full benchmark. Second, the graph extractor is Python-focused, so the paper should not claim multi-language generality. Third, equal-budget flat baselines were matched at the packing-budget level, not at exact realized injected-token count, so token efficiency remains a caveated result. Fourth, `graph_pack_no_call` is close to full `graph_pack` in repair, so call expansion should be treated as helpful for localization but not proven repair-critical. Fifth, agent nondeterminism affects point estimates, as shown by the `graph_pack` replicate spread.

## 11. Conclusion

RepoGraphPack improves official ContextBench verified-Python localization and improves downstream Codex CLI + Azure OpenAI `gpt-5.5` repair over flat BM25 and hybrid retrieval on a paired 100-task SWE-bench Verified slice. Equal-budget flat controls show that part of the original gain comes from context budget, but graph-guided packing retains the higher point estimate. The results support graph-guided repository context as a useful coding-agent component, while the ablations and failure analysis show that budget, graph mechanisms, and repair success must be evaluated separately.

## References To Fill

- SWE-bench and SWE-bench Verified.
- ContextBench.
- Agentless repair.
- SWE-agent and tool-using coding agents.
- RepoCoder and repository-level retrieval-augmented code generation.
- GraphCodeBERT and graph-based code representations.
- Artifact evaluation / reproducibility guidance.

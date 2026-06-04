# Equal-Budget Flat Baseline Repair100: 20260507_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1
## Purpose
This run addresses the Draft 1 reviewer concern: whether RepoGraphPack improves repair because of graph-guided context or simply because it gives Codex more context than flat baselines. The two new conditions use the same frozen 100 SWE-bench Verified task IDs as the paired repair100 run and map to the flat retrievers with graph_pack-style packing knobs: local retrieval gate disabled, up to 3 files, and up to 2 snippets per file.
## Run Configuration
- Source run: `20260508_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1`
- Artifact prefix: `20260507_swebench_verified_codex_cli_gpt55_repair100_equal_budget_baselines_v1`
- Benchmark: `swebench_verified`
- Backend/model: `codex_cli` + Azure OpenAI `gpt-5.5`
- Codex CLI: `codex-cli 0.128.0`
- Image: `registry.example.com/repo-graph-pack-benchmark:gpt55-codex-equal-budget-v1`
- Image digest: `sha256:fc4994a9a9e7aa4c18a4648dcbaf8c51209c89e295d4ed7c544bb507d66b487f`
- Model catalog SHA256: `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454`
- Git commit: `d34f91b557e63ba726c297c1d93220bc7aef3d4d`
- Manifest: `manifests/contextbench_verified_python.jsonl`
- Manifest SHA256: `b49c7af6c4c1af2343b274e45c76bc2ef9c876fc545da90bf55982f118958a78`
- Max turns: `20`
- Codex policy: `full_auto=true`, `approval_policy=never`, `sandbox=workspace-write`
- Equal-budget flat packing: `disable_local_retrieval_gate=true`, `max_injected_files=3`, `max_snippets_per_file=2`

## Results
| Condition | Resolved / 100 | Pass@1 | 95% CI | Patch Nonempty | Patch Applied | Tests Recorded | Eval Bundles | Avg Input Tokens | Avg Output Tokens | Avg Injected Tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 72/100 | 0.7200 | [0.6251, 0.7986] | 100/100 | 83/100 | 100/100 | 100/100 | 255922.64 | 2387.50 | 949.79 |
| `hybrid_flat_equal_budget` | 75/100 | 0.7500 | [0.6570, 0.8245] | 100/100 | 85/100 | 100/100 | 100/100 | 258439.33 | 2335.16 | 961.07 |

For reference, the original paired repair100 `graph_pack` result remains `81/100` Pass@1 with 95% CI [0.7222, 0.8749]. The original flat baselines were `bm25_flat=56/100` and `hybrid_flat=53/100`.

## Paired Comparison Versus Original `graph_pack`
| Equal-Budget Baseline | GraphPack Wins | Baseline Wins | Tie Resolved | Tie Unresolved | Discordant Pairs | Exact Two-Sided p |
|---|---:|---:|---:|---:|---:|---:|
| `bm25_flat_equal_budget` | 17 | 8 | 64 | 11 | 25 | 0.10775214 |
| `hybrid_flat_equal_budget` | 12 | 6 | 69 | 13 | 18 | 0.23788452 |

Interpretation: both equal-budget flat baselines improve substantially over their original flat runs and close much of the gap. They still trail the original paired `graph_pack=81/100` as point estimates, but the paired sign tests are not significant at 0.05 on this frozen 100-task set.

## Validity Checks
| Artifact | Count | Expected |
|---|---:|---:|
| `summary_json` | 40 | 40 |
| `metadata_json` | 40 | 40 |
| `metrics_jsonl` | 40 | 40 |
| `telemetry_jsonl_gz` | 40 | 40 |
| `evaluation_bundles_tar_gz` | 40 | 40 |
| `evaluation_bundle_json` | 200 | 200 |
| `context_report_md` | 200 | 200 |

No workspace setup failures were recorded. Patch nonempty and test recording are 100/100 for both equal-budget conditions.

## Failure Categories

### `bm25_flat_equal_budget`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 17 |
| `repair_env_failure` | 1 |
| `resolved` | 72 |
| `test_dependency_failure` | 1 |
| `test_failure_after_valid_env` | 9 |

### `hybrid_flat_equal_budget`

| Category | Count |
|---|---:|
| `patch_apply_failure` | 14 |
| `repair_env_failure` | 1 |
| `resolved` | 75 |
| `test_dependency_failure` | 1 |
| `test_failure_after_valid_env` | 9 |

## Token-Budget Caveat
This run matches the flat baselines to `graph_pack` at the packing-budget level: local-gate disabled, up to 3 files, and up to 2 snippets per file. It does not force exact realized injected-token equality. The realized flat contexts remain smaller (`bm25_flat_equal_budget` ~950 injected tokens, `hybrid_flat_equal_budget` ~961) than original paired `graph_pack` (~1990) because the flat retrievers selected shorter/sparser snippets. Therefore the correct Draft 1 wording is: GraphPack retains a point-estimate repair advantage over flat retrieval under matched packing-budget controls, but context budget explains part of the original flat-baseline gap and the equal-budget paired differences are not statistically significant on this 100-task slice.

## Paper Interpretation
- Equal-budget BM25 improved from `56/100` to `72/100`, reducing but not closing the gap to `graph_pack=81/100`.
- Equal-budget hybrid improved from `53/100` to `75/100`, reducing but not closing the gap to `graph_pack=81/100`.
- Part of the original gain is explained by the conservative flat baseline packing budget. Graph-guided context retains a point-estimate advantage under the matched packing-budget control, but this equal-budget difference is not statistically significant on the current 100-task slice.
- The paper should not claim lower token cost; it should claim better Pass@1 at higher/structured context quality and report token metrics transparently.

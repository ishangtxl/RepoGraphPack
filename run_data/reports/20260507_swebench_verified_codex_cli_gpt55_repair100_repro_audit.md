# Repair100 Reproducibility Audit

## Question

Why does `graph_pack` score `81/100` in `repair100_paired_comparison_v1` but `91/100` in `repair100_mechanism_ablation_v1`?

## Short Answer

Do **not** treat `91/100` as the paper result yet. The audit found a strict image/config difference between the two runs, and the per-task flips are consistent with Codex agent nondeterminism across attempts. The main paired paper table should keep `81/100` because it is paired against BM25/hybrid/no-call under one run package. The `91/100` result is useful as a same-image mechanism rerun, not as a replacement main result.

## Run Comparison

| Field | Paired comparison v1 | Mechanism same-image rerun | Match? |
|---|---|---|---|
| GraphPack resolved | 81/100 | 91/100 | no |
| Task IDs | 100 from paired manifest | 100 from frozen task file | True |
| Manifest SHA | `b49c7af6c4c1af2343b274e45c76bc2ef9c876fc545da90bf55982f118958a78` | `b49c7af6c4c1af2343b274e45c76bc2ef9c876fc545da90bf55982f118958a78` | True |
| Git commit | `e4e4a0626ef9f212095e08d5d44095257b171bce` | `e4e4a0626ef9f212095e08d5d44095257b171bce` | True |
| Image tag | `gpt55-codex-repair25-v2` | `gpt55-codex-mechanism-ablation-v1` | no |
| Image digest | `sha256:ce5f00f70eceb3188b97817de53b77ee6819a05104c1387e69ffe31c497d1400` | `sha256:4f713776c4c78d0ca8d43b74e957760e03959e463d9019ded2533f77f4866e25` | False |
| Codex CLI version | `codex-cli 0.128.0` | `codex-cli 0.128.0` | true |
| Model catalog SHA | `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454` | `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454` | true |
| Max turns | `20` | `20` | True |
| Context budget | default | default | True |
| graph_pack group_0 command | same command | same command | True |

## Image-Level Code Check

Both images were pulled and key files were checksummed.

| File | Paired image SHA256 | Mechanism image SHA256 | Match? |
|---|---|---|---|
| `/app/src/repo_graph_pack/runners/codex_cli.py` | `dd2b4979246c2a7e085a24b9bab4d92cece6e53a02fcde4bc64d9dd903a6f8e1` | `dd2b4979246c2a7e085a24b9bab4d92cece6e53a02fcde4bc64d9dd903a6f8e1` | True |
| `/app/src/repo_graph_pack/patch_utils.py` | `fdef6ba205dc12f654b78c394f85f5c0d67467291b72625ba9151ece69e77846` | `fdef6ba205dc12f654b78c394f85f5c0d67467291b72625ba9151ece69e77846` | True |
| `/app/src/repo_graph_pack/cli/run_manifest.py` | `55a726c71a06925c3bddc47236d921112449ab94696ca4e26e6db0c6cec20fc2` | `b7b8028d07892490413156f562df5a2a64bf271f61832a5a5e1db8d5e9bdebc6` | False |
| `/app/src/repo_graph_pack/cli/run_task.py` | `cab6f06b8d464b4692e2d25670c372ab3d66be90d3241d1b4347a260cfa0251c` | `b663f723860bad51cda6b36b44e8781ab707899ac382b134566ca05ec61da007` | False |
| `/entrypoint.sh` | `4ee004ebb4f332567820451de6e4744e4266f57003929f5a5734415048631865` | `a041b1fcb5b15a32f8c0bc9cea8ce177abc495cdc854d4a282cac389054e0543` | False |
| `/app/model-catalogs/gpt-5.5-400k.json` | `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454` | `5f51da0631a47335c6d56b88c56669316b2b39d749b703c4f644d9a77c649454` | True |

`codex_cli.py`, `patch_utils.py`, and the model catalog match exactly. `run_manifest.py` and `entrypoint.sh` differ because the mechanism image added optional ablation flags and metadata fields. For plain `graph_pack`, those new flags were not passed, but the image digest still differs, so strict reproducibility treats these runs as non-identical.

## Per-Task Flips

- `0 -> 1`: 10 tasks
- `1 -> 0`: 0 tasks
- unchanged: 90 tasks

| Task ID | Paired result | Mechanism result | Paired patch applied | Mechanism patch applied | Paired return code | Mechanism return code | Paired failure summary |
|---|---:|---:|---:|---:|---:|---:|---|
| `SWE-Bench-Verified__python__maintenance__bugfix__3185b834` | False | True | True | True | `1` | `0` | ============================== 1 failed in 0.56s =============================== |
| `SWE-Bench-Verified__python__maintenance__bugfix__1ce4c38e` | False | True | False | True | `1` | `0` | ============================== 1 failed in 0.35s =============================== |
| `SWE-Bench-Verified__python__maintenance__bugfix__deb49033` | False | True | False | True | `1` | `0` | ============================== 4 failed in 0.37s =============================== |
| `SWE-Bench-Verified__python__maintenance__bugfix__1a760e52` | False | True | False | True | `1` | `0` | FAILED (failures=2) |
| `SWE-Bench-Verified__python__maintenance__bugfix__7489fdd8` | False | True | False | True | `1` | `0` | FAILED (failures=9) |
| `SWE-Bench-Verified__python__maintenance__bugfix__3e44d93a` | False | True | False | True | `1` | `0` | FAILED (failures=2) |
| `SWE-Bench-Verified__python__maintenance__bugfix__986c9e85` | False | True | False | True | `1` | `0` | FAILED (failures=1, skipped=110) |
| `SWE-Bench-Verified__python__maintenance__bugfix__1c5aa714` | False | True | False | True | `1` | `0` | FAILED (failures=1) |
| `SWE-Bench-Verified__python__maintenance__bugfix__2ccbdc72` | False | True | False | True | `1` | `0` | FAILED (errors=1, skipped=1) |
| `SWE-Bench-Verified__python__maintenance__bugfix__cecff61c` | False | True | False | True | `1` | `0` | FAILED (failures=1) |

All ten flips are improvements from unresolved to resolved. There are no regressions. All ten improved tasks had paired-run Codex subprocess return code `1`; the mechanism rerun returned `0` for those tasks and produced valid source patches.

## Root Cause Assessment

The discrepancy is not caused by different task IDs, manifest SHA, max turns, Codex CLI version, model catalog, or default context budget. Those match. The discrepancy has two relevant causes:

1. **Strict config drift:** the image digest/tag changed. Even though the core runner and patch utilities are byte-identical, the run package is not identical, so `91/100` is not a drop-in replacement for the paired `81/100` table.
2. **Likely agent nondeterminism:** the ten flipped tasks all changed from Codex subprocess return code `1` to `0`, from no/failed source patch application to successful patch application, while using the same task/context shape. This is characteristic of stochastic agent execution rather than a deterministic retrieval change.

## Decision For Paper

- Keep `graph_pack = 81/100` as the main paired repair result against BM25/hybrid/no-call.
- Use the same-image mechanism result only to discuss mechanism trends: line anchoring and budget discipline appear useful; call expansion remains weak for repair.
- Do not mix `81/100` and `91/100` in a single claim without saying the latter is a rerun on a different image package.
- Before claiming a higher point estimate, run at least three graph_pack replicates on one frozen image/config and report mean/std/CI.

## Artifacts

- Summary JSON: `run_data/summaries/20260507_swebench_verified_codex_cli_gpt55_repair100_repro_audit.json`
- Paired run report: `run_data/reports/20260507_swebench_verified_codex_cli_gpt55_repair100_paired_comparison_v1.md`
- Mechanism report: `run_data/reports/20260507_swebench_verified_codex_cli_gpt55_repair100_mechanism_ablation_v1.md`

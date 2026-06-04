# Provenance: RepoGraphPack Q1 Paper Evidence Audit

- **Date:** 2026-05-06
- **Rounds:** 1 direct research round
- **Sources consulted:** project docs/source/artifacts; web sources for ContextBench, SWE-bench, SWE-bench Verified, Agentless, SWE-agent, RepoCoder, GraphCodeBERT, CodeRAG-Bench, ACM artifact badging
- **Sources accepted:** `README.md`, `docs/experiment_charter.md`, `docs/frozen_evaluation_protocol.md`, `docs/frozen_contribution_claim.md`, `docs/repo_blueprint.md`, `docs/model_runner_contract.md`, `src/repo_graph_pack/**`, `artifacts/contextbench_official/full266_v3_gpt55/**`, and the external URLs listed in `outputs/repographpack-paper.md`
- **Sources rejected:** git commit/history by user instruction; third-party leaderboard claims not needed for the core audit
- **Verification:** PASS WITH NOTES
- **Plan:** archived before submission cleanup
- **Research files:** archived before submission cleanup

## Verification Notes

- Current official metrics were read from `artifacts/contextbench_official/full266_v3_gpt55/official_metrics_5way.md` and `.csv`.
- Repair-run gap was checked against `benchmark_runs/full266_v3_gpt55/reports/repair_metrics.csv`.
- Context report count was checked with `find benchmark_runs/full266_v3_gpt55 -path '*context_report.md' -type f | wc -l`, returning 1310.
- Quick paired bootstrap deltas were computed directly from official JSONL rows using a one-off script. They should be turned into a checked-in script before being used as paper claims.
- Local test suite was not run for this research-only artifact because the available system Python is 3.9.6 and lacks `pytest`; the project requires Python >=3.11.

# RepoGraphPack

RepoGraphPack is a research prototype for graph-guided repository context
packing. It evaluates whether structured code graphs, lexical retrieval, and
budgeted context selection improve repository-level coding tasks compared with
flat retrieval and no-retrieval baselines.

The repository is organized for reproducible experiments: source code,
benchmark adapters, command-line tools, tests, curated manifests, and compact
evaluation artifacts are checked in. Raw workspaces, logs, credentials, and
large transient benchmark downloads are intentionally excluded.

## Highlights

- Static Python repository graph construction with file, symbol, import, call,
  and test-evidence signals.
- Retrieval baselines for no retrieval, BM25-style lexical retrieval, hybrid
  retrieval, and graph-expanded packing.
- ContextBench and SWE-bench Verified adapters for evaluation workflows.
- Runner interfaces for local subprocesses, Azure OpenAI, Codex CLI, Claude
  Foundry, and Claude Code based experiments.
- Curated official ContextBench outputs for the graph-pack ablation study.

## Repository Layout

```text
src/repo_graph_pack/       Python package
tests/                     Unit and CLI regression tests
scripts/                   Benchmark orchestration and analysis utilities
manifests/                 Curated benchmark manifests and task slices
artifacts/                 Compact official evaluation outputs
run_data/                  Reproducibility records for selected runs
docs/                      Protocols, claims, contracts, and design notes
outputs/                   Paper-facing report and figures
model-catalogs/            Model catalog data used by Codex CLI runs
```

## Setup

RepoGraphPack requires Python 3.11 or newer.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[dev]'
```

Install benchmark extras only when you need dataset-backed manifest generation
or scoring:

```bash
python -m pip install -e '.[dev,bench]'
```

## Tests

```bash
PYTHONPATH=src pytest
```

## Common Commands

Build a small manifest:

```bash
PYTHONPATH=src python -m repo_graph_pack.cli.build_manifest \
  --benchmark contextbench \
  --output manifests/contextbench_verified_python_chunk000.jsonl \
  --max-records 10
```

Run a manifest:

```bash
PYTHONPATH=src python -m repo_graph_pack.cli.run_manifest \
  --manifest manifests/contextbench_verified_python_chunk000.jsonl \
  --condition graph_pack \
  --model-backend subprocess
```

Export ContextBench predictions:

```bash
PYTHONPATH=src python -m repo_graph_pack.cli.export_contextbench_predictions \
  --input-dir <run-artifact-dir> \
  --output predictions.jsonl
```

Inspect the parallel benchmark deployment plan without requiring cloud
credentials:

```bash
bash scripts/deploy_parallel_benchmark.sh \
  --manifest manifests/contextbench_verified_python_chunk000.jsonl \
  --tasks-per-container 2 \
  --conditions hybrid_flat,graph_pack_no_call,graph_pack \
  --dry-run
```

## Configuration

Runtime credentials are read from environment variables and must not be checked
into git. Start from `.env.example` when configuring a private environment.

Relevant variables include:

- `AZURE_OPENAI_API_KEY`
- `AZURE_OPENAI_ENDPOINT`
- `AZURE_OPENAI_DEPLOYMENT`
- `ANTHROPIC_FOUNDRY_API_KEY`
- `ANTHROPIC_FOUNDRY_BASE_URL`
- `RESOURCE_GROUP`
- `ACR_NAME`
- `STORAGE_ACCOUNT`
- `FILE_SHARE`

## Evaluation Artifacts

The official ContextBench ablation outputs used by the paper-facing analysis
are in `artifacts/contextbench_official/full266_v3_gpt55/`. The paper draft and
figures are in `outputs/`.

For new runs, write raw downloads and task workspaces outside git first. Promote
only compact manifests, summaries, and reports needed for review.

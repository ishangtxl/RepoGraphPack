from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from repo_graph_pack.benchmarks.common import WorkspacePreparationError
from repo_graph_pack.benchmarks.contextbench import ContextBenchAdapter
from repo_graph_pack.benchmarks.swebench_verified import SweBenchVerifiedAdapter
from repo_graph_pack.config import ConditionName, RetrievalConfig, RunConfig, TokenBudgetConfig
from repo_graph_pack.eval.runner import EvaluationRunner
from repo_graph_pack.eval.subprocess_model import SubprocessModelAdapter
from repo_graph_pack.methods.strategies import (
    Bm25FlatStrategy,
    GraphPackStrategy,
    HybridFlatStrategy,
    NoRetrievalStrategy,
    ObservationMaskingStrategy,
)
from repo_graph_pack.telemetry import JsonlTelemetrySink


def main() -> None:
    parser = argparse.ArgumentParser(description="Run one benchmark task through the research harness.")
    parser.add_argument("--benchmark", choices=("swebench_verified", "contextbench"), required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument(
        "--condition",
        choices=(
            ConditionName.NO_RETRIEVAL,
            ConditionName.OBSERVATION_MASKING,
            ConditionName.BM25_FLAT,
            ConditionName.HYBRID_FLAT,
            ConditionName.GRAPH_PACK,
        ),
        required=True,
    )
    parser.add_argument("--model-name", required=True)
    parser.add_argument("--model-command")
    parser.add_argument(
        "--built-in-runner",
        choices=("claude_foundry", "claude_code"),
    )
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--observation-limit", type=int, default=2_000)
    parser.add_argument("--disable-call-expansion", action="store_true", help="Disable call-graph expansion for ablation")
    parser.add_argument("--disable-line-anchoring", action="store_true", help="Disable graph snippet line anchoring for ablation")
    parser.add_argument("--disable-local-retrieval-gate", action="store_true", help="Disable dominant-file gate for budget-matched flat baselines")
    parser.add_argument("--max-input-tokens", type=int, help="Override max input token budget for budget ablations")
    parser.add_argument("--max-injected-files", type=int, help="Override injected file count for budget ablations")
    parser.add_argument("--max-snippets-per-file", type=int, help="Override snippets per file for budget ablations")
    args = parser.parse_args()

    if not args.model_command and not args.built_in_runner:
        raise ValueError("Provide either --model-command or --built-in-runner")
    if args.model_command and args.built_in_runner:
        raise ValueError("Use exactly one runner source: --model-command or --built-in-runner")

    manifest_path = Path(args.manifest).expanduser().resolve()
    run_root = Path(args.run_root).expanduser().resolve()

    if args.benchmark == "swebench_verified":
        benchmark = SweBenchVerifiedAdapter(manifest_path=manifest_path)
    else:
        benchmark = ContextBenchAdapter(manifest_path=manifest_path)

    tasks = {task.task_id: task for task in benchmark.load_tasks()}
    if args.task_id not in tasks:
        raise KeyError(f"Task id not found in manifest: {args.task_id}")

    if args.condition == ConditionName.NO_RETRIEVAL:
        condition = NoRetrievalStrategy()
    elif args.condition == ConditionName.OBSERVATION_MASKING:
        condition = ObservationMaskingStrategy(
            observation_limit_chars=args.observation_limit
        )
    elif args.condition == ConditionName.BM25_FLAT:
        condition = Bm25FlatStrategy()
    elif args.condition == ConditionName.GRAPH_PACK:
        condition = GraphPackStrategy()
    else:
        condition = HybridFlatStrategy()

    default_retrieval = RetrievalConfig()
    retrieval_config = RetrievalConfig(
        enable_call_expansion=not args.disable_call_expansion,
        enable_graph_line_anchoring=not args.disable_line_anchoring,
        enable_local_retrieval_gate=not args.disable_local_retrieval_gate,
        max_injected_files=(
            args.max_injected_files
            if args.max_injected_files is not None
            else default_retrieval.max_injected_files
        ),
        max_snippets_per_file=(
            args.max_snippets_per_file
            if args.max_snippets_per_file is not None
            else default_retrieval.max_snippets_per_file
        ),
    )
    budget_config = (
        TokenBudgetConfig(max_input_tokens=args.max_input_tokens)
        if args.max_input_tokens is not None
        else TokenBudgetConfig()
    )
    config = RunConfig(
        benchmark_name=benchmark.name,
        condition=ConditionName(args.condition),
        model_name=args.model_name,
        max_turns=args.max_turns,
        budget=budget_config,
        retrieval=retrieval_config,
    )
    telemetry = JsonlTelemetrySink(run_root / "telemetry.jsonl")
    if args.built_in_runner == "claude_foundry":
        model_command = [sys.executable, "-m", "repo_graph_pack.runners.claude_foundry"]
    elif args.built_in_runner == "claude_code":
        model_command = [sys.executable, "-m", "repo_graph_pack.runners.claude_code"]
    else:
        model_command = shlex.split(args.model_command)
    model = SubprocessModelAdapter(command=model_command)

    runner = EvaluationRunner(
        benchmark=benchmark,
        condition=condition,
        model=model,
        config=config,
        run_root=run_root,
        telemetry=telemetry,
    )
    try:
        result = runner.run_task(tasks[args.task_id])
        summary = {
            "task_id": result.task_id,
            "benchmark": result.benchmark_name,
            "condition": result.condition_name,
            "resolved": result.resolved,
            "tests_passed": result.tests_passed,
            "metrics": result.metrics,
            "notes": result.notes,
        }
    except WorkspacePreparationError as exc:
        if telemetry:
            telemetry.emit("workspace_setup_failed", exc.to_dict())
        summary = {
            "task_id": args.task_id,
            "benchmark": benchmark.name,
            "condition": args.condition,
            "resolved": False,
            "tests_passed": False,
            "metrics": {},
            "notes": ["workspace_setup_failed", f"{exc.phase}: {exc.message}"],
            "workspace_setup_failed": True,
            "error": exc.to_dict(),
        }
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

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
    parser = argparse.ArgumentParser(description="Run multiple benchmark tasks through the research harness.")
    parser.add_argument("--benchmark", choices=("swebench_verified", "contextbench"), required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument(
        "--conditions",
        nargs="+",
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
    parser.add_argument("--built-in-runner", choices=("claude_foundry", "claude_code"))
    parser.add_argument("--run-root", required=True)
    parser.add_argument("--max-turns", type=int, default=20)
    parser.add_argument("--max-tasks", type=int)
    parser.add_argument("--task-ids", nargs="*")
    parser.add_argument("--observation-limit", type=int, default=2_000)
    parser.add_argument("--disable-call-expansion", action="store_true", help="Disable call-graph expansion for ablation")
    parser.add_argument("--disable-line-anchoring", action="store_true", help="Disable graph snippet line anchoring for ablation")
    parser.add_argument("--disable-local-retrieval-gate", action="store_true", help="Disable dominant-file gate for budget-matched flat baselines")
    parser.add_argument("--max-input-tokens", type=int, help="Override max input token budget for budget ablations")
    parser.add_argument("--max-injected-files", type=int, help="Override injected file count for budget ablations")
    parser.add_argument("--max-snippets-per-file", type=int, help="Override snippets per file for budget ablations")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if not args.model_command and not args.built_in_runner:
        raise ValueError("Provide either --model-command or --built-in-runner")
    if args.model_command and args.built_in_runner:
        raise ValueError("Use exactly one runner source: --model-command or --built-in-runner")

    manifest_path = Path(args.manifest).expanduser().resolve()
    run_root = Path(args.run_root).expanduser().resolve()

    benchmark = load_benchmark_adapter(args.benchmark, manifest_path)
    tasks = benchmark.load_tasks()
    if args.task_ids:
        wanted = set(args.task_ids)
        tasks = [task for task in tasks if task.task_id in wanted]
    if args.max_tasks is not None:
        tasks = tasks[: args.max_tasks]

    plan = {
        "benchmark": benchmark.name,
        "task_count": len(tasks),
        "task_ids": [task.task_id for task in tasks],
        "conditions": list(args.conditions),
        "run_root": str(run_root),
        "disable_call_expansion": args.disable_call_expansion,
        "disable_line_anchoring": args.disable_line_anchoring,
        "disable_local_retrieval_gate": args.disable_local_retrieval_gate,
        "max_input_tokens": args.max_input_tokens,
        "max_injected_files": args.max_injected_files,
        "max_snippets_per_file": args.max_snippets_per_file,
    }
    if args.dry_run:
        print(json.dumps(plan, ensure_ascii=True, indent=2))
        return

    if args.built_in_runner == "claude_foundry":
        model_command = [sys.executable, "-m", "repo_graph_pack.runners.claude_foundry"]
    elif args.built_in_runner == "claude_code":
        model_command = [sys.executable, "-m", "repo_graph_pack.runners.claude_code"]
    else:
        model_command = shlex.split(args.model_command)
    model = SubprocessModelAdapter(command=model_command)

    summary: dict[str, list[dict[str, object]]] = {}
    for condition_name in args.conditions:
        condition = build_condition(condition_name, args.observation_limit)
        condition_root = run_root / str(condition_name)
        telemetry = JsonlTelemetrySink(condition_root / "telemetry.jsonl")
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
            condition=ConditionName(condition_name),
            model_name=args.model_name,
            max_turns=args.max_turns,
            budget=budget_config,
            retrieval=retrieval_config,
        )
        runner = EvaluationRunner(
            benchmark=benchmark,
            condition=condition,
            model=model,
            config=config,
            run_root=condition_root,
            telemetry=telemetry,
        )
        condition_results = runner.run_suite(tasks)
        completed_results = [
            r for r in condition_results
            if not r.metadata.get("workspace_setup_failed")
        ]
        skipped_results = [
            r for r in condition_results
            if r.metadata.get("workspace_setup_failed")
        ]
        summary[str(condition_name)] = {
            "completed_count": len(completed_results),
            "skipped_workspace_setup_count": len(skipped_results),
            "skipped_task_ids": [r.task_id for r in skipped_results],
            "tasks": [
                {
                    "task_id": result.task_id,
                    "resolved": result.resolved,
                    "tests_passed": result.tests_passed,
                    "metrics": result.metrics,
                    "workspace_setup_failed": result.metadata.get("workspace_setup_failed", False),
                }
                for result in condition_results
            ],
        }

    print(json.dumps(summary, ensure_ascii=True, indent=2))


def load_benchmark_adapter(name: str, manifest_path: Path):
    if name == "swebench_verified":
        return SweBenchVerifiedAdapter(manifest_path=manifest_path)
    return ContextBenchAdapter(manifest_path=manifest_path)


def build_condition(name: str, observation_limit: int):
    if name == ConditionName.NO_RETRIEVAL:
        return NoRetrievalStrategy()
    if name == ConditionName.OBSERVATION_MASKING:
        return ObservationMaskingStrategy(observation_limit_chars=observation_limit)
    if name == ConditionName.BM25_FLAT:
        return Bm25FlatStrategy()
    if name == ConditionName.HYBRID_FLAT:
        return HybridFlatStrategy()
    if name == ConditionName.GRAPH_PACK:
        return GraphPackStrategy()
    raise ValueError(f"Unsupported condition: {name}")


if __name__ == "__main__":
    main()

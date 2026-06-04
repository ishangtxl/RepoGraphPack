#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any


CONDITIONS = ("hybrid_flat", "graph_pack_no_call", "graph_pack")

OFFICIAL_METRIC_PATHS = {
    "official_final_file_coverage": ("final", "file", "coverage"),
    "official_final_file_precision": ("final", "file", "precision"),
    "official_final_symbol_coverage": ("final", "symbol", "coverage"),
    "official_final_symbol_precision": ("final", "symbol", "precision"),
    "official_final_span_coverage": ("final", "span", "coverage"),
    "official_final_span_precision": ("final", "span", "precision"),
    "official_final_line_coverage": ("final", "line", "coverage"),
    "official_final_line_precision": ("final", "line", "precision"),
    "official_traj_auc_file": ("trajectory", "auc_coverage", "file"),
    "official_traj_auc_symbol": ("trajectory", "auc_coverage", "symbol"),
    "official_traj_auc_span": ("trajectory", "auc_coverage", "span"),
    "official_traj_auc_line": ("trajectory", "auc_coverage", "line"),
    "official_traj_redundancy_file": ("trajectory", "redundancy", "file"),
    "official_traj_redundancy_symbol": ("trajectory", "redundancy", "symbol"),
    "official_traj_redundancy_span": ("trajectory", "redundancy", "span"),
    "official_traj_redundancy_line": ("trajectory", "redundancy", "line"),
    "official_editloc_recall": ("editloc", "recall"),
    "official_editloc_precision": ("editloc", "precision"),
}


@dataclass(frozen=True)
class TaskMetric:
    task_id: str
    condition: str
    file_f1: float
    line_f1: float
    workspace_setup_failed: bool


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate paper-hardening reports from full 266-task RepoGraphPack artifacts."
    )
    parser.add_argument(
        "--input-dir",
        default="artifacts/contextbench_official/full266_v3_gpt55",
        help="Directory containing per_task_metrics.csv and related compact artifacts.",
    )
    parser.add_argument(
        "--manifest",
        default="manifests/contextbench_verified_python.jsonl",
        help="ContextBench manifest used for repo/task metadata.",
    )
    parser.add_argument(
        "--reports-root",
        default="artifacts/contextbench_official/full266_v3_gpt55/reports",
        help="Directory where official metrics and failure-analysis reports are written.",
    )
    parser.add_argument(
        "--official-jsonl",
        help="Optional official ContextBench evaluation JSONL. Missing fields are reported as NA.",
    )
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    reports_root = Path(args.reports_root)
    failure_dir = reports_root / "failure_analysis_full266"
    reports_root.mkdir(parents=True, exist_ok=True)
    failure_dir.mkdir(parents=True, exist_ok=True)

    metrics = read_task_metrics(input_dir / "per_task_metrics.csv")
    manifest_meta = read_manifest_metadata(Path(args.manifest))
    by_task = group_by_task(metrics)

    official_rows = read_official_rows(Path(args.official_jsonl)) if args.official_jsonl else []

    official_metrics_path = reports_root / "official_metrics_full266.csv"
    write_official_metrics_table(
        path=official_metrics_path,
        metrics=metrics,
        official_rows=official_rows,
    )
    write_metric_definitions(reports_root / "metric_definitions.md")

    buckets = build_failure_buckets(by_task)
    write_bucket_csv(
        failure_dir / "zero_score_all_methods.csv",
        buckets["zero_score_all_methods"],
        manifest_meta,
    )
    write_bucket_csv(
        failure_dir / "hybrid_only_wins.csv",
        buckets["hybrid_only_wins"],
        manifest_meta,
    )
    write_bucket_csv(
        failure_dir / "graph_only_wins.csv",
        buckets["graph_only_wins"],
        manifest_meta,
    )
    write_delta_csv(
        failure_dir / "call_expansion_wins.csv",
        buckets["call_expansion_wins"],
        manifest_meta,
    )
    write_delta_csv(
        failure_dir / "call_expansion_losses.csv",
        buckets["call_expansion_losses"],
        manifest_meta,
    )
    write_skipped_csv(
        failure_dir / "skipped_workspace_failures.csv",
        buckets["skipped_workspace_failures"],
        manifest_meta,
    )
    write_per_repo_summary(
        failure_dir / "per_repo_summary.csv",
        metrics=metrics,
        manifest_meta=manifest_meta,
    )
    write_failure_report(
        reports_root / "failure_analysis_full266.md",
        buckets=buckets,
        official_jsonl_present=bool(official_rows),
        official_metrics_path=official_metrics_path,
        failure_dir=failure_dir,
    )

    print(
        json.dumps(
            {
                "input_dir": str(input_dir),
                "reports_root": str(reports_root),
                "task_count": len(by_task),
                "official_rows": len(official_rows),
                "outputs": {
                    "official_metrics": str(official_metrics_path),
                    "metric_definitions": str(reports_root / "metric_definitions.md"),
                    "failure_report": str(reports_root / "failure_analysis_full266.md"),
                    "failure_dir": str(failure_dir),
                },
            },
            indent=2,
            ensure_ascii=True,
        )
    )


def read_task_metrics(path: Path) -> list[TaskMetric]:
    rows: list[TaskMetric] = []
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            rows.append(
                TaskMetric(
                    task_id=str(row["task_id"]),
                    condition=str(row["condition"]),
                    file_f1=parse_float(row.get("file_f1", "0")),
                    line_f1=parse_float(row.get("line_f1", "0")),
                    workspace_setup_failed=parse_bool(row.get("workspace_setup_failed", "false")),
                )
            )
    return rows


def read_manifest_metadata(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    metadata: dict[str, dict[str, str]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            task_id = str(row.get("task_id", ""))
            if not task_id:
                continue
            metadata[task_id] = {
                "repo": str(row.get("repo", "")),
                "language": str(row.get("language", "")),
                "complexity": str(row.get("complexity", "")),
                **parse_task_id(task_id),
            }
    return metadata


def read_official_rows(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def group_by_task(metrics: list[TaskMetric]) -> dict[str, dict[str, TaskMetric]]:
    by_task: dict[str, dict[str, TaskMetric]] = defaultdict(dict)
    for metric in metrics:
        by_task[metric.task_id][metric.condition] = metric
    return dict(by_task)


def build_failure_buckets(
    by_task: dict[str, dict[str, TaskMetric]],
) -> dict[str, list[dict[str, Any]]]:
    buckets: dict[str, list[dict[str, Any]]] = {
        "zero_score_all_methods": [],
        "hybrid_only_wins": [],
        "graph_only_wins": [],
        "call_expansion_wins": [],
        "call_expansion_losses": [],
        "skipped_workspace_failures": [],
    }

    for task_id, conditions in sorted(by_task.items()):
        skipped = [metric for metric in conditions.values() if metric.workspace_setup_failed]
        for metric in skipped:
            buckets["skipped_workspace_failures"].append(
                metric_row(metric, {"task_id": task_id})
            )

        valid = {
            condition: metric
            for condition, metric in conditions.items()
            if not metric.workspace_setup_failed
        }
        if not all(condition in valid for condition in CONDITIONS):
            continue

        hy = valid["hybrid_flat"]
        gn = valid["graph_pack_no_call"]
        gf = valid["graph_pack"]

        if hy.file_f1 == 0 and gn.file_f1 == 0 and gf.file_f1 == 0:
            buckets["zero_score_all_methods"].append(
                comparison_row(task_id, hy, gn, gf)
            )

        best_graph_file = max(gn.file_f1, gf.file_f1)
        best_graph_line = max(gn.line_f1, gf.line_f1)
        if hy.file_f1 > best_graph_file:
            buckets["hybrid_only_wins"].append(
                comparison_row(task_id, hy, gn, gf)
            )
        if best_graph_file > hy.file_f1 or best_graph_line > hy.line_f1:
            buckets["graph_only_wins"].append(
                comparison_row(task_id, hy, gn, gf)
            )

        delta = call_delta_row(task_id, gn, gf)
        if delta["file_f1_delta"] > 0 or delta["line_f1_delta"] > 0:
            buckets["call_expansion_wins"].append(delta)
        if delta["file_f1_delta"] < 0 or delta["line_f1_delta"] < 0:
            buckets["call_expansion_losses"].append(delta)

    buckets["hybrid_only_wins"].sort(key=lambda row: row["hybrid_vs_best_graph_file_delta"], reverse=True)
    buckets["graph_only_wins"].sort(key=lambda row: row["best_graph_vs_hybrid_file_delta"], reverse=True)
    buckets["call_expansion_wins"].sort(key=lambda row: (row["file_f1_delta"], row["line_f1_delta"]), reverse=True)
    buckets["call_expansion_losses"].sort(key=lambda row: (row["file_f1_delta"], row["line_f1_delta"]))
    return buckets


def write_official_metrics_table(
    path: Path,
    metrics: list[TaskMetric],
    official_rows: list[dict[str, Any]],
) -> None:
    local_by_condition = aggregate_local_metrics(metrics)
    official_by_condition = aggregate_official_metrics(official_rows)

    fieldnames = [
        "condition",
        "local_tasks",
        "local_skipped",
        "local_avg_file_f1",
        "local_avg_line_f1",
        "local_file_hit_pct",
        "local_line_hit_pct",
        *OFFICIAL_METRIC_PATHS.keys(),
        "official_final_file_f1",
        "official_final_symbol_f1",
        "official_final_span_f1",
        "official_final_line_f1",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        for condition in CONDITIONS:
            local = local_by_condition.get(condition, {})
            official = official_by_condition.get(condition, {})
            row = {
                "condition": condition,
                "local_tasks": format_number(local.get("tasks", 0)),
                "local_skipped": format_number(local.get("skipped", 0)),
                "local_avg_file_f1": format_number(local.get("avg_file_f1")),
                "local_avg_line_f1": format_number(local.get("avg_line_f1")),
                "local_file_hit_pct": format_number(local.get("file_hit_pct")),
                "local_line_hit_pct": format_number(local.get("line_hit_pct")),
            }
            for metric_name in OFFICIAL_METRIC_PATHS:
                row[metric_name] = format_number_or_na(official.get(metric_name))
            row["official_final_file_f1"] = format_number_or_na(
                f1_or_none(
                    official.get("official_final_file_precision"),
                    official.get("official_final_file_coverage"),
                )
            )
            row["official_final_symbol_f1"] = format_number_or_na(
                f1_or_none(
                    official.get("official_final_symbol_precision"),
                    official.get("official_final_symbol_coverage"),
                )
            )
            row["official_final_span_f1"] = format_number_or_na(
                f1_or_none(
                    official.get("official_final_span_precision"),
                    official.get("official_final_span_coverage"),
                )
            )
            row["official_final_line_f1"] = format_number_or_na(
                f1_or_none(
                    official.get("official_final_line_precision"),
                    official.get("official_final_line_coverage"),
                )
            )
            writer.writerow(row)


def aggregate_local_metrics(metrics: list[TaskMetric]) -> dict[str, dict[str, float]]:
    by_condition: dict[str, list[TaskMetric]] = defaultdict(list)
    for metric in metrics:
        by_condition[metric.condition].append(metric)

    aggregates: dict[str, dict[str, float]] = {}
    for condition, rows in by_condition.items():
        valid = [row for row in rows if not row.workspace_setup_failed]
        aggregates[condition] = {
            "tasks": float(len(rows)),
            "skipped": float(len(rows) - len(valid)),
            "avg_file_f1": mean(row.file_f1 for row in valid),
            "avg_line_f1": mean(row.line_f1 for row in valid),
            "file_hit_pct": 100.0 * sum(1 for row in valid if row.file_f1 > 0) / len(valid)
            if valid
            else 0.0,
            "line_hit_pct": 100.0 * sum(1 for row in valid if row.line_f1 > 0) / len(valid)
            if valid
            else 0.0,
        }
    return aggregates


def aggregate_official_metrics(rows: list[dict[str, Any]]) -> dict[str, dict[str, float]]:
    by_condition: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row.get("error"):
            continue
        condition = str(row.get("condition") or row.get("metadata", {}).get("condition") or "unknown")
        by_condition[condition].append(row)

    aggregates: dict[str, dict[str, float]] = {}
    for condition, condition_rows in by_condition.items():
        output: dict[str, float] = {}
        for metric_name, path in OFFICIAL_METRIC_PATHS.items():
            values = [
                float(value)
                for row in condition_rows
                if (value := nested_get(row, path)) is not None
            ]
            if values:
                output[metric_name] = mean(values)
        aggregates[condition] = output
    return aggregates


def write_metric_definitions(path: Path) -> None:
    path.write_text(
        """# Metric Definitions

## Current Local Metrics

- `local_avg_file_f1`: RepoGraphPack local file-level retrieval F1.
- `local_avg_line_f1`: RepoGraphPack local line-overlap retrieval F1.
- `local_file_hit_pct`: percentage of non-skipped tasks with `file_f1 > 0`.
- `local_line_hit_pct`: percentage of non-skipped tasks with `line_f1 > 0`.

These are computed by the RepoGraphPack harness on ContextBench tasks. They are
valid retrieval/localization diagnostics, but they are not official
ContextBench trajectory metrics.

## Official ContextBench Metrics

Official metrics are populated only when an official ContextBench evaluation
JSONL is supplied. Missing official fields are written as `NA`, not `0`.

- `official_final_*_coverage`: final gold-context coverage for file, symbol,
  span, or line granularity.
- `official_final_*_precision`: final context precision for file, symbol, span,
  or line granularity.
- `official_final_*_f1`: harmonic mean of official precision and coverage.
- `official_traj_auc_*`: trajectory area-under-coverage curve when available.
- `official_traj_redundancy_*`: repeated or redundant context over trajectory
  when available.
- `official_editloc_*`: edit-localization metrics. These should remain `NA` for
  retrieval-only runs that do not produce patches.

## Interpretation Rule

`NA` means the metric was not produced by the current scoring path. It must not
be averaged as zero.
""",
        encoding="utf-8",
    )


def write_bucket_csv(
    path: Path,
    rows: list[dict[str, Any]],
    manifest_meta: dict[str, dict[str, str]],
) -> None:
    fieldnames = [
        "task_id",
        "repo",
        "dataset",
        "task_type",
        "hybrid_file_f1",
        "no_call_file_f1",
        "full_file_f1",
        "hybrid_line_f1",
        "no_call_line_f1",
        "full_line_f1",
        "hybrid_vs_best_graph_file_delta",
        "best_graph_vs_hybrid_file_delta",
    ]
    write_rows(path, enrich_rows(rows, manifest_meta), fieldnames)


def write_delta_csv(
    path: Path,
    rows: list[dict[str, Any]],
    manifest_meta: dict[str, dict[str, str]],
) -> None:
    fieldnames = [
        "task_id",
        "repo",
        "dataset",
        "task_type",
        "no_call_file_f1",
        "full_file_f1",
        "file_f1_delta",
        "no_call_line_f1",
        "full_line_f1",
        "line_f1_delta",
    ]
    write_rows(path, enrich_rows(rows, manifest_meta), fieldnames)


def write_skipped_csv(
    path: Path,
    rows: list[dict[str, Any]],
    manifest_meta: dict[str, dict[str, str]],
) -> None:
    fieldnames = ["task_id", "repo", "dataset", "task_type", "condition"]
    write_rows(path, enrich_rows(rows, manifest_meta), fieldnames)


def write_rows(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=fieldnames,
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_per_repo_summary(
    path: Path,
    metrics: list[TaskMetric],
    manifest_meta: dict[str, dict[str, str]],
) -> None:
    grouped: dict[tuple[str, str], list[TaskMetric]] = defaultdict(list)
    for metric in metrics:
        repo = manifest_meta.get(metric.task_id, {}).get("repo") or "unknown"
        grouped[(repo, metric.condition)].append(metric)

    fieldnames = [
        "repo",
        "condition",
        "tasks",
        "skipped",
        "avg_file_f1",
        "avg_line_f1",
        "file_hit_pct",
        "line_hit_pct",
    ]
    rows: list[dict[str, Any]] = []
    for (repo, condition), task_metrics in sorted(grouped.items()):
        valid = [metric for metric in task_metrics if not metric.workspace_setup_failed]
        rows.append(
            {
                "repo": repo,
                "condition": condition,
                "tasks": len(task_metrics),
                "skipped": len(task_metrics) - len(valid),
                "avg_file_f1": format_number(mean(metric.file_f1 for metric in valid)),
                "avg_line_f1": format_number(mean(metric.line_f1 for metric in valid)),
                "file_hit_pct": format_number(
                    100.0 * sum(1 for metric in valid if metric.file_f1 > 0) / len(valid)
                    if valid
                    else 0.0
                ),
                "line_hit_pct": format_number(
                    100.0 * sum(1 for metric in valid if metric.line_f1 > 0) / len(valid)
                    if valid
                    else 0.0
                ),
            }
        )
    write_rows(path, rows, fieldnames)


def write_failure_report(
    path: Path,
    buckets: dict[str, list[dict[str, Any]]],
    official_jsonl_present: bool,
    official_metrics_path: Path,
    failure_dir: Path,
) -> None:
    lines = [
        "# Full 266 Failure Analysis",
        "",
        "## Scope",
        "",
        "This report analyzes the full verified Python ContextBench slice using",
        "RepoGraphPack local retrieval/localization metrics.",
        "",
        "Official ContextBench trajectory/AUC/redundancy metrics: "
        + ("available in the supplied official JSONL." if official_jsonl_present else "not available yet (`NA` in official metrics table)."),
        "",
        "## Bucket Counts",
        "",
        "| Bucket | Count |",
        "| --- | ---: |",
    ]
    for key in [
        "zero_score_all_methods",
        "hybrid_only_wins",
        "graph_only_wins",
        "call_expansion_wins",
        "call_expansion_losses",
        "skipped_workspace_failures",
    ]:
        lines.append(f"| `{key}` | {len(buckets[key])} |")

    lines.extend(
        [
            "",
            "## Top Call Expansion Wins",
            "",
            *format_delta_table(buckets["call_expansion_wins"][:10]),
            "",
            "## Top Call Expansion Losses",
            "",
            *format_delta_table(buckets["call_expansion_losses"][:10]),
            "",
            "## Hybrid-Only Wins",
            "",
            *format_comparison_table(buckets["hybrid_only_wins"][:10]),
            "",
            "## Graph Wins Over Hybrid",
            "",
            *format_comparison_table(buckets["graph_only_wins"][:10]),
            "",
            "## Output Files",
            "",
            f"- Official/local merged metrics: `{official_metrics_path}`",
            f"- Failure-analysis CSV directory: `{failure_dir}`",
            "- `zero_score_all_methods.csv`",
            "- `hybrid_only_wins.csv`",
            "- `graph_only_wins.csv`",
            "- `call_expansion_wins.csv`",
            "- `call_expansion_losses.csv`",
            "- `skipped_workspace_failures.csv`",
            "- `per_repo_summary.csv`",
            "",
            "## Immediate Findings To Inspect",
            "",
            "1. Zero-score tasks need case studies before ranking changes.",
            "2. Hybrid-only wins should be checked for keyword/symbol signals that graph ranking downweighted.",
            "3. Call-expansion losses should decide whether adaptive call expansion is worth implementing.",
            "4. Skipped tasks remain workspace setup failures, not retrieval failures.",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def format_delta_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Task | File Delta | Line Delta |",
        "| --- | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['task_id']}` | {row['file_f1_delta']:.6f} | {row['line_f1_delta']:.6f} |"
        )
    if not rows:
        lines.append("| none | 0 | 0 |")
    return lines


def format_comparison_table(rows: list[dict[str, Any]]) -> list[str]:
    lines = [
        "| Task | Hybrid File F1 | No-Call File F1 | Full File F1 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for row in rows:
        lines.append(
            f"| `{row['task_id']}` | {row['hybrid_file_f1']:.6f} | {row['no_call_file_f1']:.6f} | {row['full_file_f1']:.6f} |"
        )
    if not rows:
        lines.append("| none | 0 | 0 | 0 |")
    return lines


def enrich_rows(
    rows: list[dict[str, Any]],
    manifest_meta: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    enriched = []
    for row in rows:
        meta = manifest_meta.get(str(row.get("task_id")), {})
        enriched.append({**row, **meta})
    return enriched


def comparison_row(
    task_id: str,
    hy: TaskMetric,
    gn: TaskMetric,
    gf: TaskMetric,
) -> dict[str, Any]:
    best_graph_file = max(gn.file_f1, gf.file_f1)
    return {
        "task_id": task_id,
        "hybrid_file_f1": hy.file_f1,
        "no_call_file_f1": gn.file_f1,
        "full_file_f1": gf.file_f1,
        "hybrid_line_f1": hy.line_f1,
        "no_call_line_f1": gn.line_f1,
        "full_line_f1": gf.line_f1,
        "hybrid_vs_best_graph_file_delta": hy.file_f1 - best_graph_file,
        "best_graph_vs_hybrid_file_delta": best_graph_file - hy.file_f1,
    }


def call_delta_row(task_id: str, no_call: TaskMetric, full: TaskMetric) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "no_call_file_f1": no_call.file_f1,
        "full_file_f1": full.file_f1,
        "file_f1_delta": full.file_f1 - no_call.file_f1,
        "no_call_line_f1": no_call.line_f1,
        "full_line_f1": full.line_f1,
        "line_f1_delta": full.line_f1 - no_call.line_f1,
    }


def metric_row(metric: TaskMetric, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    row = {
        "task_id": metric.task_id,
        "condition": metric.condition,
        "file_f1": metric.file_f1,
        "line_f1": metric.line_f1,
        "workspace_setup_failed": metric.workspace_setup_failed,
    }
    if extra:
        row.update(extra)
    return row


def parse_task_id(task_id: str) -> dict[str, str]:
    parts = task_id.split("__")
    return {
        "dataset": parts[0] if len(parts) > 0 else "",
        "task_language": parts[1] if len(parts) > 1 else "",
        "task_category": parts[2] if len(parts) > 2 else "",
        "task_type": parts[3] if len(parts) > 3 else "",
        "task_short_id": parts[4] if len(parts) > 4 else "",
    }


def nested_get(payload: dict[str, Any], path: tuple[str, ...]) -> Any:
    current: Any = payload
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


def f1_or_none(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def parse_float(value: Any) -> float:
    if value in (None, "", "NA"):
        return 0.0
    return float(value)


def parse_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes"}


def mean(values: Any) -> float:
    collected = list(values)
    if not collected:
        return 0.0
    return sum(collected) / len(collected)


def format_number(value: Any) -> str:
    if value is None:
        return "NA"
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    if isinstance(value, int):
        return str(value)
    return f"{float(value):.6f}"


def format_number_or_na(value: float | None) -> str:
    return "NA" if value is None else format_number(value)


if __name__ == "__main__":
    main()

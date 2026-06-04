from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


DEFAULT_CONDITIONS = (
    "no_retrieval",
    "bm25_flat",
    "hybrid_flat",
    "graph_pack_no_call",
    "graph_pack",
)
PRIMARY_CONDITIONS = ("bm25_flat", "hybrid_flat", "graph_pack_no_call", "graph_pack")
GRAPH_CONDITIONS = ("graph_pack_no_call", "graph_pack")
FLAT_CONDITIONS = ("bm25_flat", "hybrid_flat")


@dataclass(frozen=True)
class TaskMeta:
    task_id: str
    repo: str
    dataset: str
    language: str
    category: str
    task_type: str
    complexity: str


@dataclass(frozen=True)
class OfficialScore:
    task_id: str
    condition: str
    valid: bool
    error: str
    file_coverage: float | None
    file_precision: float | None
    file_f1: float | None
    line_coverage: float | None
    line_precision: float | None
    line_f1: float | None
    auc_file: float | None
    auc_line: float | None
    redundancy_file: float | None
    redundancy_line: float | None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build official ContextBench failure-analysis buckets from official evaluator JSONL."
    )
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--official-dir", required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--report-output", required=True)
    parser.add_argument("--conditions", nargs="*", default=list(DEFAULT_CONDITIONS))
    args = parser.parse_args()

    manifest_path = Path(args.manifest).expanduser().resolve()
    official_dir = Path(args.official_dir).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    report_output = Path(args.report_output).expanduser().resolve()
    conditions = tuple(args.conditions)

    task_meta = load_manifest(manifest_path)
    scores_by_condition = {
        condition: load_official_scores(official_dir / f"official_{condition}.jsonl", condition)
        for condition in conditions
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_output.parent.mkdir(parents=True, exist_ok=True)

    write_invalid_rows(output_dir / "skipped_or_invalid_official_rows.csv", task_meta, scores_by_condition)
    write_per_repo_summary(output_dir / "per_repo_summary_official.csv", task_meta, scores_by_condition)

    primary_task_ids = common_valid_task_ids(scores_by_condition, PRIMARY_CONDITIONS)
    bucket_rows = build_bucket_rows(task_meta, scores_by_condition, primary_task_ids)

    zero_rows = [row for row in bucket_rows if all(float(row[f"{condition}_file_f1"]) == 0.0 for condition in PRIMARY_CONDITIONS)]
    graph_rows = [
        row
        for row in bucket_rows
        if max(float(row[f"{condition}_file_f1"]) for condition in GRAPH_CONDITIONS)
        > max(float(row[f"{condition}_file_f1"]) for condition in FLAT_CONDITIONS)
    ]
    bm25_rows = [
        row
        for row in bucket_rows
        if float(row["bm25_flat_file_f1"])
        > max(
            float(row["hybrid_flat_file_f1"]),
            float(row["graph_pack_no_call_file_f1"]),
            float(row["graph_pack_file_f1"]),
        )
    ]
    hybrid_rows = [
        row
        for row in bucket_rows
        if float(row["hybrid_flat_file_f1"])
        > max(
            float(row["bm25_flat_file_f1"]),
            float(row["graph_pack_no_call_file_f1"]),
            float(row["graph_pack_file_f1"]),
        )
    ]
    call_wins = [row for row in bucket_rows if float(row["call_expansion_file_delta"]) > 0.0]
    call_losses = [row for row in bucket_rows if float(row["call_expansion_file_delta"]) < 0.0]

    write_rows(output_dir / "zero_score_all_methods_official.csv", zero_rows)
    write_rows(output_dir / "graph_only_wins_official.csv", sorted(graph_rows, key=lambda row: float(row["best_graph_vs_best_flat_file_delta"]), reverse=True))
    write_rows(output_dir / "bm25_only_wins_official.csv", sorted(bm25_rows, key=lambda row: float(row["bm25_vs_best_other_file_delta"]), reverse=True))
    write_rows(output_dir / "hybrid_only_wins_official.csv", sorted(hybrid_rows, key=lambda row: float(row["hybrid_vs_best_other_file_delta"]), reverse=True))
    write_rows(output_dir / "call_expansion_wins_official.csv", sorted(call_wins, key=lambda row: float(row["call_expansion_file_delta"]), reverse=True))
    write_rows(output_dir / "call_expansion_losses_official.csv", sorted(call_losses, key=lambda row: float(row["call_expansion_file_delta"])))

    report = build_report(
        manifest_path=manifest_path,
        official_dir=official_dir,
        output_dir=output_dir,
        primary_valid_count=len(primary_task_ids),
        total_manifest_count=len(task_meta),
        zero_rows=zero_rows,
        graph_rows=graph_rows,
        bm25_rows=bm25_rows,
        hybrid_rows=hybrid_rows,
        call_wins=call_wins,
        call_losses=call_losses,
        invalid_count=sum(1 for condition_scores in scores_by_condition.values() for score in condition_scores.values() if not score.valid),
    )
    report_output.write_text(report, encoding="utf-8")

    summary = {
        "manifest": str(manifest_path),
        "official_dir": str(official_dir),
        "output_dir": str(output_dir),
        "report_output": str(report_output),
        "primary_valid_tasks": len(primary_task_ids),
        "zero_score_all_methods": len(zero_rows),
        "graph_only_wins": len(graph_rows),
        "bm25_only_wins": len(bm25_rows),
        "hybrid_only_wins": len(hybrid_rows),
        "call_expansion_wins": len(call_wins),
        "call_expansion_losses": len(call_losses),
    }
    print(json.dumps(summary, ensure_ascii=True, indent=2))


def load_manifest(path: Path) -> dict[str, TaskMeta]:
    tasks: dict[str, TaskMeta] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        task_id = str(row["task_id"])
        parts = task_id.split("__")
        tasks[task_id] = TaskMeta(
            task_id=task_id,
            repo=str(row.get("repo", "")),
            dataset=parts[0] if len(parts) > 0 else "",
            language=str(row.get("language", parts[1] if len(parts) > 1 else "")),
            category=parts[2] if len(parts) > 2 else "",
            task_type=parts[3] if len(parts) > 3 else "",
            complexity=str(row.get("complexity", "")),
        )
    return tasks


def load_official_scores(path: Path, condition: str) -> dict[str, OfficialScore]:
    scores: dict[str, OfficialScore] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        task_id = str(row.get("instance_id", ""))
        error = str(row.get("error", ""))
        valid = not error
        file_coverage = nested_float(row, ("final", "file", "coverage")) if valid else None
        file_precision = nested_float(row, ("final", "file", "precision")) if valid else None
        line_coverage = nested_float(row, ("final", "line", "coverage")) if valid else None
        line_precision = nested_float(row, ("final", "line", "precision")) if valid else None
        scores[task_id] = OfficialScore(
            task_id=task_id,
            condition=condition,
            valid=valid,
            error=error,
            file_coverage=file_coverage,
            file_precision=file_precision,
            file_f1=f1(file_precision, file_coverage) if valid else None,
            line_coverage=line_coverage,
            line_precision=line_precision,
            line_f1=f1(line_precision, line_coverage) if valid else None,
            auc_file=nested_float(row, ("trajectory", "auc_coverage", "file")) if valid else None,
            auc_line=nested_float(row, ("trajectory", "auc_coverage", "line")) if valid else None,
            redundancy_file=nested_float(row, ("trajectory", "redundancy", "file")) if valid else None,
            redundancy_line=nested_float(row, ("trajectory", "redundancy", "line")) if valid else None,
        )
    return scores


def nested_float(payload: dict, path: tuple[str, ...]) -> float | None:
    current: object = payload
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    if current is None:
        return None
    return float(current)


def f1(precision: float | None, recall: float | None) -> float | None:
    if precision is None or recall is None:
        return None
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def common_valid_task_ids(
    scores_by_condition: dict[str, dict[str, OfficialScore]], conditions: Iterable[str]
) -> list[str]:
    condition_list = list(conditions)
    if not condition_list:
        return []
    common = set(scores_by_condition[condition_list[0]].keys())
    for condition in condition_list[1:]:
        common &= set(scores_by_condition[condition].keys())
    return sorted(
        task_id
        for task_id in common
        if all(scores_by_condition[condition][task_id].valid for condition in condition_list)
    )


def build_bucket_rows(
    task_meta: dict[str, TaskMeta],
    scores_by_condition: dict[str, dict[str, OfficialScore]],
    task_ids: Iterable[str],
) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for task_id in task_ids:
        meta = task_meta.get(task_id, fallback_meta(task_id))
        bm25 = scores_by_condition["bm25_flat"][task_id]
        hybrid = scores_by_condition["hybrid_flat"][task_id]
        no_call = scores_by_condition["graph_pack_no_call"][task_id]
        full = scores_by_condition["graph_pack"][task_id]
        best_graph_file = max(score_value(no_call.file_f1), score_value(full.file_f1))
        best_flat_file = max(score_value(bm25.file_f1), score_value(hybrid.file_f1))
        row = base_meta_row(meta)
        for condition in PRIMARY_CONDITIONS:
            score = scores_by_condition[condition][task_id]
            row.update(score_columns(condition, score))
        row.update(
            {
                "best_graph_file_f1": format_metric(best_graph_file),
                "best_flat_file_f1": format_metric(best_flat_file),
                "best_graph_vs_best_flat_file_delta": format_metric(best_graph_file - best_flat_file),
                "call_expansion_file_delta": format_metric(score_value(full.file_f1) - score_value(no_call.file_f1)),
                "call_expansion_line_delta": format_metric(score_value(full.line_f1) - score_value(no_call.line_f1)),
                "bm25_vs_best_other_file_delta": format_metric(
                    score_value(bm25.file_f1)
                    - max(score_value(hybrid.file_f1), score_value(no_call.file_f1), score_value(full.file_f1))
                ),
                "hybrid_vs_best_other_file_delta": format_metric(
                    score_value(hybrid.file_f1)
                    - max(score_value(bm25.file_f1), score_value(no_call.file_f1), score_value(full.file_f1))
                ),
            }
        )
        rows.append(row)
    return rows


def score_columns(condition: str, score: OfficialScore) -> dict[str, str]:
    return {
        f"{condition}_file_f1": format_metric(score.file_f1),
        f"{condition}_line_f1": format_metric(score.line_f1),
        f"{condition}_file_coverage": format_metric(score.file_coverage),
        f"{condition}_file_precision": format_metric(score.file_precision),
        f"{condition}_line_coverage": format_metric(score.line_coverage),
        f"{condition}_line_precision": format_metric(score.line_precision),
        f"{condition}_auc_file": format_metric(score.auc_file),
        f"{condition}_auc_line": format_metric(score.auc_line),
        f"{condition}_redundancy_file": format_metric(score.redundancy_file),
        f"{condition}_redundancy_line": format_metric(score.redundancy_line),
    }


def write_invalid_rows(
    path: Path,
    task_meta: dict[str, TaskMeta],
    scores_by_condition: dict[str, dict[str, OfficialScore]],
) -> None:
    rows: list[dict[str, str]] = []
    for condition, scores in scores_by_condition.items():
        for score in scores.values():
            if score.valid:
                continue
            meta = task_meta.get(score.task_id, fallback_meta(score.task_id))
            row = base_meta_row(meta)
            row.update({"condition": condition, "error": score.error})
            rows.append(row)
    write_rows(path, rows)


def write_per_repo_summary(
    path: Path,
    task_meta: dict[str, TaskMeta],
    scores_by_condition: dict[str, dict[str, OfficialScore]],
) -> None:
    rows: list[dict[str, str]] = []
    repos = sorted({meta.repo for meta in task_meta.values()})
    for repo in repos:
        repo_task_ids = [task_id for task_id, meta in task_meta.items() if meta.repo == repo]
        for condition, scores in scores_by_condition.items():
            repo_scores = [scores[task_id] for task_id in repo_task_ids if task_id in scores]
            valid_scores = [score for score in repo_scores if score.valid]
            rows.append(
                {
                    "repo": repo,
                    "condition": condition,
                    "tasks": str(len(repo_scores)),
                    "invalid": str(len(repo_scores) - len(valid_scores)),
                    "avg_file_f1": format_metric(mean(score.file_f1 for score in valid_scores)),
                    "avg_line_f1": format_metric(mean(score.line_f1 for score in valid_scores)),
                    "avg_auc_file": format_metric(mean(score.auc_file for score in valid_scores)),
                    "avg_auc_line": format_metric(mean(score.auc_line for score in valid_scores)),
                    "file_hit_pct": format_metric(percent(sum(1 for score in valid_scores if score_value(score.file_f1) > 0), len(valid_scores))),
                    "line_hit_pct": format_metric(percent(sum(1 for score in valid_scores if score_value(score.line_f1) > 0), len(valid_scores))),
                }
            )
    write_rows(path, rows)


def mean(values: Iterable[float | None]) -> float | None:
    usable = [value for value in values if value is not None]
    if not usable:
        return None
    return sum(usable) / len(usable)


def percent(count: int, total: int) -> float | None:
    if total == 0:
        return None
    return 100 * count / total


def score_value(value: float | None) -> float:
    return 0.0 if value is None else value


def format_metric(value: float | None) -> str:
    if value is None:
        return "NA"
    return f"{value:.6f}"


def base_meta_row(meta: TaskMeta) -> dict[str, str]:
    return {
        "task_id": meta.task_id,
        "repo": meta.repo,
        "dataset": meta.dataset,
        "language": meta.language,
        "category": meta.category,
        "task_type": meta.task_type,
        "complexity": meta.complexity,
    }


def fallback_meta(task_id: str) -> TaskMeta:
    parts = task_id.split("__")
    return TaskMeta(
        task_id=task_id,
        repo="",
        dataset=parts[0] if len(parts) > 0 else "",
        language=parts[1] if len(parts) > 1 else "",
        category=parts[2] if len(parts) > 2 else "",
        task_type=parts[3] if len(parts) > 3 else "",
        complexity="",
    )


def write_rows(path: Path, rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = sorted({key for row in rows for key in row})
    if not fieldnames:
        fieldnames = ["task_id"]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def build_report(
    *,
    manifest_path: Path,
    official_dir: Path,
    output_dir: Path,
    primary_valid_count: int,
    total_manifest_count: int,
    zero_rows: list[dict[str, str]],
    graph_rows: list[dict[str, str]],
    bm25_rows: list[dict[str, str]],
    hybrid_rows: list[dict[str, str]],
    call_wins: list[dict[str, str]],
    call_losses: list[dict[str, str]],
    invalid_count: int,
) -> str:
    manifest_display = display_path(manifest_path)
    official_display = display_path(official_dir)
    output_display = display_path(output_dir)
    return "\n".join(
        [
            "# Official Full 266 Failure Analysis",
            "",
            "## Scope",
            "",
            "This report uses official ContextBench evaluator rows from the full verified Python run.",
            "It is retrieval/localization evidence only; it is not repair `Pass@1` because these runs do not produce model patches.",
            "",
            f"- Manifest: `{manifest_display}`",
            f"- Official rows: `{official_display}`",
            f"- Output CSV directory: `{output_display}`",
            f"- Primary valid tasks: {primary_valid_count} / {total_manifest_count}",
            f"- Invalid official rows across all conditions: {invalid_count}",
            "",
            "## Bucket Counts",
            "",
            "| Bucket | Count |",
            "| --- | ---: |",
            f"| `zero_score_all_methods_official` | {len(zero_rows)} |",
            f"| `graph_only_wins_official` | {len(graph_rows)} |",
            f"| `bm25_only_wins_official` | {len(bm25_rows)} |",
            f"| `hybrid_only_wins_official` | {len(hybrid_rows)} |",
            f"| `call_expansion_wins_official` | {len(call_wins)} |",
            f"| `call_expansion_losses_official` | {len(call_losses)} |",
            "",
            "## Top Call Expansion Wins",
            "",
            markdown_delta_table(call_wins, reverse=True),
            "",
            "## Top Call Expansion Losses",
            "",
            markdown_delta_table(call_losses, reverse=False),
            "",
            "## Output Files",
            "",
            "- `zero_score_all_methods_official.csv`",
            "- `graph_only_wins_official.csv`",
            "- `bm25_only_wins_official.csv`",
            "- `hybrid_only_wins_official.csv`",
            "- `call_expansion_wins_official.csv`",
            "- `call_expansion_losses_official.csv`",
            "- `per_repo_summary_official.csv`",
            "- `skipped_or_invalid_official_rows.csv`",
            "",
            "## Interpretation Rules",
            "",
            "- These buckets use official file F1 computed from official file precision and coverage.",
            "- `graph_only_wins_official` means the best graph condition beats both flat baselines on official file F1.",
            "- `call_expansion_*` compares `graph_pack` against `graph_pack_no_call` on official file F1.",
            "- Missing or invalid official rows are excluded from comparative buckets and listed separately.",
            "",
        ]
    )


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def markdown_delta_table(rows: list[dict[str, str]], *, reverse: bool) -> str:
    selected = sorted(rows, key=lambda row: float(row["call_expansion_file_delta"]), reverse=reverse)[:10]
    if not selected:
        return "No rows."
    lines = [
        "| Task | Repo | File Delta | Line Delta |",
        "| --- | --- | ---: | ---: |",
    ]
    for row in selected:
        lines.append(
            f"| `{row['task_id']}` | `{row['repo']}` | {row['call_expansion_file_delta']} | {row['call_expansion_line_delta']} |"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    main()

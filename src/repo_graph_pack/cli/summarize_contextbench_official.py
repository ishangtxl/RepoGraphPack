from __future__ import annotations

import argparse
import json
from pathlib import Path

METRIC_PATHS = {
    "final_file_coverage": ("final", "file", "coverage"),
    "final_file_precision": ("final", "file", "precision"),
    "final_symbol_coverage": ("final", "symbol", "coverage"),
    "final_symbol_precision": ("final", "symbol", "precision"),
    "final_span_coverage": ("final", "span", "coverage"),
    "final_span_precision": ("final", "span", "precision"),
    "final_line_coverage": ("final", "line", "coverage"),
    "final_line_precision": ("final", "line", "precision"),
    "traj_auc_file": ("trajectory", "auc_coverage", "file"),
    "traj_auc_symbol": ("trajectory", "auc_coverage", "symbol"),
    "traj_auc_span": ("trajectory", "auc_coverage", "span"),
    "traj_auc_line": ("trajectory", "auc_coverage", "line"),
    "traj_redundancy_file": ("trajectory", "redundancy", "file"),
    "traj_redundancy_symbol": ("trajectory", "redundancy", "symbol"),
    "traj_redundancy_span": ("trajectory", "redundancy", "span"),
    "traj_redundancy_line": ("trajectory", "redundancy", "line"),
    "editloc_recall": ("editloc", "recall"),
    "editloc_precision": ("editloc", "precision"),
}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Summarize official ContextBench evaluation JSONL output."
    )
    parser.add_argument("--input", required=True)
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    rows = [
        json.loads(line)
        for line in input_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    valid_rows = [row for row in rows if "error" not in row]
    error_counts: dict[str, int] = {}
    for row in rows:
        error = row.get("error")
        if error:
            error_counts[str(error)] = error_counts.get(str(error), 0) + 1

    summary = {
        "input_path": str(input_path),
        "num_total": len(rows),
        "num_valid": len(valid_rows),
        "error_counts": error_counts,
        "averages": {
            metric_name: round(mean_existing(valid_rows, path), 6)
            for metric_name, path in METRIC_PATHS.items()
            if has_any_value(valid_rows, path)
        },
        "instance_ids": [str(row.get("instance_id", "")) for row in rows],
    }
    print(json.dumps(summary, ensure_ascii=True, indent=2))


def mean_existing(rows: list[dict], path: tuple[str, ...]) -> float:
    values = [
        float(value) for row in rows if (value := nested_get(row, path)) is not None
    ]
    if not values:
        return 0.0
    return sum(values) / len(values)


def has_any_value(rows: list[dict], path: tuple[str, ...]) -> bool:
    return any(nested_get(row, path) is not None for row in rows)


def nested_get(payload: dict, path: tuple[str, ...]):
    current = payload
    for key in path:
        if not isinstance(current, dict) or key not in current:
            return None
        current = current[key]
    return current


if __name__ == "__main__":
    main()

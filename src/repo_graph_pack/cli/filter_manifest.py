from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Filter a JSONL manifest into a smaller slice.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--complexity")
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--max-records", type=int)
    parser.add_argument("--repos", nargs="*")
    args = parser.parse_args()

    input_path = Path(args.input).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()

    if args.offset < 0:
        raise ValueError("--offset must be non-negative")

    rows = [json.loads(line) for line in input_path.read_text().splitlines() if line.strip()]
    if args.complexity:
        rows = [row for row in rows if str(row.get("complexity")) == args.complexity]
    if args.repos:
        wanted = set(args.repos)
        rows = [row for row in rows if str(row.get("repo")) in wanted]
    if args.offset:
        rows = rows[args.offset :]
    if args.max_records is not None:
        rows = rows[: args.max_records]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

    print(
        json.dumps(
            {
                "output_path": str(output_path),
                "offset": args.offset,
                "record_count": len(rows),
                "task_ids": [row.get("task_id") for row in rows],
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

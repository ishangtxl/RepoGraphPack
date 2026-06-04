from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export official-ContextBench-ready prediction JSONL from RepoGraphPack run bundles."
    )
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--task-ids", nargs="*")
    args = parser.parse_args()

    input_root = Path(args.input_root).expanduser().resolve()
    output_path = Path(args.output).expanduser().resolve()
    wanted = set(args.task_ids or [])

    bundle_paths = sorted(input_root.glob("**/.artifacts/evaluation_bundle.json"))
    predictions: list[dict[str, object]] = []
    skipped = 0
    for bundle_path in bundle_paths:
        bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
        prediction = bundle.get("contextbench_prediction")
        if not isinstance(prediction, dict):
            skipped += 1
            continue
        task_id = str(prediction.get("instance_id", ""))
        if wanted and task_id not in wanted:
            continue
        predictions.append(prediction)
        if args.limit is not None and len(predictions) >= args.limit:
            break

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        for row in predictions:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

    print(
        json.dumps(
            {
                "input_root": str(input_root),
                "bundle_count": len(bundle_paths),
                "prediction_count": len(predictions),
                "skipped_without_contextbench_prediction": skipped,
                "output_path": str(output_path),
                "task_ids": [str(row.get("instance_id", "")) for row in predictions],
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

from __future__ import annotations

import argparse
import json
from pathlib import Path

from repo_graph_pack.benchmarks.manifests import (
    build_contextbench_slice,
    load_records_from_file,
    load_records_from_hf,
    write_contextbench_manifest,
    write_swebench_verified_manifest,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a local benchmark manifest for RepoGraphPack.")
    parser.add_argument("--benchmark", choices=("contextbench", "swebench_verified"), required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--source-file")
    parser.add_argument("--hf-dataset")
    parser.add_argument("--hf-config")
    parser.add_argument("--hf-split", default="train")
    parser.add_argument("--max-records", type=int)
    parser.add_argument("--slice-size", type=int)
    parser.add_argument("--languages", nargs="*")
    args = parser.parse_args()

    if not args.source_file and not args.hf_dataset:
        raise ValueError("Provide either --source-file or --hf-dataset")
    if args.source_file and args.hf_dataset:
        raise ValueError("Use exactly one input source: --source-file or --hf-dataset")

    if args.source_file:
        records = load_records_from_file(Path(args.source_file).expanduser().resolve())
    else:
        records = load_records_from_hf(
            dataset_name=args.hf_dataset,
            config_name=args.hf_config,
            split=args.hf_split,
        )

    output_path = Path(args.output).expanduser().resolve()
    if args.benchmark == "contextbench":
        if args.slice_size:
            records = build_contextbench_slice(records, target_count=args.slice_size)
        summary = write_contextbench_manifest(
            records=records,
            output_path=output_path,
            language_filter={item.lower() for item in args.languages} if args.languages else None,
            max_records=args.max_records,
        )
    else:
        summary = write_swebench_verified_manifest(
            records=records,
            output_path=output_path,
            max_records=args.max_records,
        )

    print(
        json.dumps(
            {
                "benchmark": summary.benchmark_name,
                "output_path": str(summary.output_path),
                "record_count": summary.record_count,
                "languages": summary.languages,
            },
            ensure_ascii=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

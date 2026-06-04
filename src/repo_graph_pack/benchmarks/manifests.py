from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(slots=True)
class ManifestBuildSummary:
    benchmark_name: str
    output_path: Path
    record_count: int
    languages: list[str]


def build_contextbench_slice(
    records: Iterable[dict[str, Any]],
    target_count: int,
) -> list[dict[str, Any]]:
    """
    Build a small, diverse pilot slice without hand-picking tasks.

    Strategy:
    - prefer unique repos first,
    - preserve complexity diversity when available,
    - otherwise fall back to the next unused tasks in source order.
    """

    normalized = [_normalize_contextbench_record(row) for row in records]
    if target_count <= 0:
        return []
    if len(normalized) <= target_count:
        return normalized

    by_complexity: dict[str, list[dict[str, Any]]] = {
        "simple": [],
        "medium": [],
        "complex": [],
    }
    for row in normalized:
        by_complexity.setdefault(str(row["complexity"]), []).append(row)

    selected: list[dict[str, Any]] = []
    seen_task_ids: set[str] = set()
    seen_repos: set[str] = set()

    # First pass: try to grab one task per complexity bucket from distinct repos.
    for bucket in ("simple", "medium", "complex"):
        for row in by_complexity.get(bucket, []):
            if row["task_id"] in seen_task_ids or row["repo"] in seen_repos:
                continue
            selected.append(row)
            seen_task_ids.add(str(row["task_id"]))
            seen_repos.add(str(row["repo"]))
            break
        if len(selected) >= target_count:
            return selected[:target_count]

    # Second pass: fill with new repos first.
    for row in normalized:
        if row["task_id"] in seen_task_ids:
            continue
        if row["repo"] in seen_repos:
            continue
        selected.append(row)
        seen_task_ids.add(str(row["task_id"]))
        seen_repos.add(str(row["repo"]))
        if len(selected) >= target_count:
            return selected[:target_count]

    # Final pass: fill any remaining slots regardless of repo repetition.
    for row in normalized:
        if row["task_id"] in seen_task_ids:
            continue
        selected.append(row)
        seen_task_ids.add(str(row["task_id"]))
        if len(selected) >= target_count:
            return selected[:target_count]

    return selected[:target_count]


def load_records_from_file(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".jsonl":
        return _load_jsonl(path)
    if suffix == ".json":
        return _load_json(path)
    if suffix == ".parquet":
        return _load_parquet(path)
    raise ValueError(f"Unsupported manifest source format: {path.suffix}")


def load_records_from_hf(
    dataset_name: str,
    config_name: str | None,
    split: str,
) -> list[dict[str, Any]]:
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "Hugging Face dataset loading requires the 'bench' extras: pip install -e .[bench]"
        ) from exc

    dataset = load_dataset(dataset_name, config_name, split=split)
    return [dict(row) for row in dataset]


def write_contextbench_manifest(
    records: Iterable[dict[str, Any]],
    output_path: Path,
    language_filter: set[str] | None = None,
    max_records: int | None = None,
) -> ManifestBuildSummary:
    normalized: list[dict[str, Any]] = []
    for row in records:
        language = str(row.get("language", "python")).lower()
        if language_filter and language not in language_filter:
            continue
        normalized.append(_normalize_contextbench_record(row))
        if max_records is not None and len(normalized) >= max_records:
            break

    _write_jsonl(output_path, normalized)
    languages = sorted({item["language"] for item in normalized})
    return ManifestBuildSummary(
        benchmark_name="contextbench",
        output_path=output_path,
        record_count=len(normalized),
        languages=languages,
    )


def write_swebench_verified_manifest(
    records: Iterable[dict[str, Any]],
    output_path: Path,
    max_records: int | None = None,
) -> ManifestBuildSummary:
    normalized: list[dict[str, Any]] = []
    for row in records:
        normalized.append(_normalize_swebench_verified_record(row))
        if max_records is not None and len(normalized) >= max_records:
            break

    _write_jsonl(output_path, normalized)
    languages = sorted({item["language"] for item in normalized})
    return ManifestBuildSummary(
        benchmark_name="swebench_verified",
        output_path=output_path,
        record_count=len(normalized),
        languages=languages,
    )


def _normalize_contextbench_record(row: dict[str, Any]) -> dict[str, Any]:
    task_id = str(row.get("instance_id") or row.get("task_id") or row.get("original_inst_id"))
    repo = str(row["repo"])
    repo_url = str(row.get("repo_url") or f"https://github.com/{repo}.git")
    gold_context = _normalize_gold_context_payload(row.get("gold_context"))
    gold_files = sorted({str(item["file"]) for item in gold_context if "file" in item})
    complexity = _classify_complexity(len(gold_files))

    return {
        "task_id": task_id,
        "repo": repo,
        "repo_url": repo_url,
        "base_commit": str(row["base_commit"]),
        "problem_statement": str(row["problem_statement"]),
        "language": str(row.get("language", "python")).lower(),
        "complexity": complexity,
        "gold_context": gold_context,
        "gold_files": gold_files,
        "patch": str(row.get("patch", "")),
        "test_patch": str(row.get("test_patch", "")),
        "test_commands": derive_test_commands_from_record(row),
        "f2p": row.get("f2p"),
        "p2p": row.get("p2p"),
        "source": str(row.get("source", "contextbench")),
        "original_record": row,
    }


def _normalize_swebench_verified_record(row: dict[str, Any]) -> dict[str, Any]:
    task_id = str(row.get("instance_id") or row.get("task_id"))
    repo = str(row["repo"])
    patch = str(row.get("patch", ""))
    gold_files = sorted(_extract_changed_files_from_patch(patch))
    complexity = _classify_complexity(len(gold_files))

    normalized = {
        "task_id": task_id,
        "repo": repo,
        "repo_url": str(row.get("repo_url") or f"https://github.com/{repo}.git"),
        "base_commit": str(row["base_commit"]),
        "problem_statement": str(row["problem_statement"]),
        "language": str(row.get("language", "python")).lower(),
        "complexity": complexity,
        "gold_files": gold_files,
        "patch": patch,
        "test_patch": str(row.get("test_patch", "")),
        "fail_to_pass": list(row.get("FAIL_TO_PASS", row.get("fail_to_pass", [])) or []),
        "pass_to_pass": list(row.get("PASS_TO_PASS", row.get("pass_to_pass", [])) or []),
        "hints_text": str(row.get("hints_text", "")),
        "original_record": row,
    }
    test_command = row.get("test_command")
    if test_command:
        normalized["test_command"] = str(test_command)
    return normalized


def _classify_complexity(file_count: int) -> str:
    if file_count <= 1:
        return "simple"
    if file_count <= 4:
        return "medium"
    return "complex"


def _normalize_gold_context_payload(value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, str):
        parsed = json.loads(value)
        if not isinstance(parsed, list):
            raise ValueError("gold_context string payload did not decode to a list")
        return [dict(item) for item in parsed]
    if isinstance(value, list):
        return [dict(item) for item in value]
    raise ValueError("Unsupported gold_context payload type")


def derive_test_commands_from_record(row: dict[str, Any]) -> list[str]:
    language = str(row.get("language", "")).lower()
    if language != "python":
        return []

    node_ids = parse_node_id_list(row.get("f2p"))
    valid_targets = [item for item in node_ids if looks_like_pytest_target(item)]
    if valid_targets:
        command = "python3 -m pytest " + " ".join(valid_targets)
        return [command]

    return derive_test_commands_from_test_patch(row.get("test_patch"))


def parse_node_id_list(value: Any) -> list[str]:
    if value is None:
        return []
    parsed = value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        try:
            parsed = json.loads(stripped)
        except json.JSONDecodeError:
            parsed = [stripped]
    if isinstance(parsed, list):
        return [str(item) for item in parsed if str(item).strip()]
    return []


def looks_like_pytest_target(value: str) -> bool:
    target = value.strip()
    if not target:
        return False
    if ".py" in target:
        return True
    return "::" in target


def derive_test_commands_from_test_patch(test_patch: Any) -> list[str]:
    patch_text = str(test_patch or "")
    if not patch_text.strip():
        return []

    changed_files = sorted(_extract_changed_files_from_patch(patch_text))
    if not changed_files:
        return []

    python_test_files = [
        path for path in changed_files
        if path.endswith(".py") and is_python_test_file_path(path)
    ]
    if python_test_files:
        pytest_targets = extract_pytest_targets_from_patch(patch_text, python_test_files)
        if pytest_targets:
            return ["python3 -m pytest " + " ".join(pytest_targets)]
        return ["python3 -m pytest " + " ".join(python_test_files)]

    inferred_test_files = []
    seen_test_files: set[str] = set()
    test_dirs = []
    seen_dirs: set[str] = set()
    for path in changed_files:
        if not path.startswith(("tests/", "test/")):
            continue
        parent = str(Path(path).parent)
        if parent in {"tests", "test"}:
            continue
        candidate_test_file = f"{parent}/tests.py"
        if not path.endswith(".py") and candidate_test_file not in seen_test_files:
            seen_test_files.add(candidate_test_file)
            inferred_test_files.append(candidate_test_file)
        if parent in seen_dirs:
            continue
        seen_dirs.add(parent)
        test_dirs.append(parent)

    if inferred_test_files:
        return ["python3 -m pytest " + " ".join(inferred_test_files)]

    if test_dirs:
        return ["python3 -m pytest " + " ".join(test_dirs)]

    return []


def _extract_changed_files_from_patch(patch_text: str) -> set[str]:
    files: set[str] = set()
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            files.add(line.removeprefix("+++ b/").strip())
    return files


def is_python_test_file_path(path: str) -> bool:
    parts = Path(path).parts
    name = Path(path).name
    return (
        path.startswith(("tests/", "test/"))
        or "tests" in parts
        or "test" in parts
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def extract_pytest_targets_from_patch(patch_text: str, test_files: list[str]) -> list[str]:
    test_file_set = set(test_files)
    targets: list[str] = []
    seen_targets: set[str] = set()
    current_file: str | None = None
    hunk_test_re = re.compile(r"@@.*@@\s+(?:async\s+)?def\s+(test_[A-Za-z0-9_]+)\s*\(")
    for line in patch_text.splitlines():
        if line.startswith("+++ b/"):
            candidate = line.removeprefix("+++ b/").strip()
            current_file = candidate if candidate in test_file_set else None
            continue
        if current_file is None or not line.startswith("@@"):
            continue
        match = hunk_test_re.search(line)
        if not match:
            continue
        target = f"{current_file}::{match.group(1)}"
        if target not in seen_targets:
            seen_targets.add(target)
            targets.append(target)
    return targets


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                records.append(json.loads(line))
    return records


def _load_json(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return [dict(item) for item in payload]
    if isinstance(payload, dict):
        if "data" in payload and isinstance(payload["data"], list):
            return [dict(item) for item in payload["data"]]
    raise ValueError("Unsupported JSON payload shape for manifest import")


def _load_parquet(path: Path) -> list[dict[str, Any]]:
    try:
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "Parquet import requires the 'bench' extras: pip install -e .[bench]"
        ) from exc

    table = pq.read_table(path)
    return table.to_pylist()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=True) + "\n")

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from repo_graph_pack.schemas import CodeSpan, RunRecord


class TaskComplexity(StrEnum):
    SIMPLE = "simple"
    MEDIUM = "medium"
    COMPLEX = "complex"


@dataclass(slots=True)
class TaskInstance:
    benchmark_name: str
    task_id: str
    repo: str
    base_commit: str
    problem_statement: str
    language: str
    complexity: TaskComplexity
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TaskGroundTruth:
    gold_files: list[str] = field(default_factory=list)
    gold_spans: list[CodeSpan] = field(default_factory=list)
    gold_patch: str | None = None


@dataclass(slots=True)
class EvaluationResult:
    task_id: str
    benchmark_name: str
    condition_name: str
    resolved: bool
    tests_passed: bool
    workspace: Path
    run_record: RunRecord
    metrics: dict[str, float] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

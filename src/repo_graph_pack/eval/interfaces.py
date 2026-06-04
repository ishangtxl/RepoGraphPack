from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable

from repo_graph_pack.config import RunConfig
from repo_graph_pack.eval.task import EvaluationResult, TaskGroundTruth, TaskInstance
from repo_graph_pack.schemas import PreparedContext, RunRecord


@runtime_checkable
class BenchmarkAdapter(Protocol):
    name: str

    def load_tasks(self) -> list[TaskInstance]:
        ...

    def load_ground_truth(self, task: TaskInstance) -> TaskGroundTruth:
        ...

    def prepare_workspace(self, task: TaskInstance, run_root: Path) -> Path:
        ...

    def evaluate_run(
        self,
        task: TaskInstance,
        workspace: Path,
        run_record: RunRecord,
    ) -> EvaluationResult:
        ...


@runtime_checkable
class ConditionStrategy(Protocol):
    name: str

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        ...


@runtime_checkable
class ModelAdapter(Protocol):
    def run_task(
        self,
        task: TaskInstance,
        workspace: Path,
        prepared_context: PreparedContext,
        config: RunConfig,
    ) -> RunRecord:
        ...


@runtime_checkable
class TrajectoryExporter(Protocol):
    def export(self, result: EvaluationResult, output_path: Path) -> Path:
        ...


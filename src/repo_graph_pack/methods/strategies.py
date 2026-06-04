from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from repo_graph_pack.config import RunConfig
from repo_graph_pack.eval.task import TaskInstance
from repo_graph_pack.graph.builder import build_graph_pack_context
from repo_graph_pack.methods.observation_masking import ObservationMaskMode, masking_runtime_hints
from repo_graph_pack.packing.flat import (
    build_flat_context_sections,
    flatten_sections_to_text,
    select_injected_artifacts,
)
from repo_graph_pack.retrieval.hybrid import build_flat_hybrid_retrieval
from repo_graph_pack.retrieval.lexical import build_flat_lexical_retrieval
from repo_graph_pack.schemas import ContextSection, PreparedContext


@dataclass(slots=True)
class NoRetrievalStrategy:
    name: str = "no_retrieval"

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        section = ContextSection(
            title="Task",
            purpose="Provide the issue statement without repository context.",
            body=task.problem_statement,
        )
        return PreparedContext(
            sections=[section],
            injected_text=task.problem_statement,
            metadata={"workspace": str(workspace)},
        )


@dataclass(slots=True)
class ObservationMaskingStrategy:
    observation_limit_chars: int = 2_000
    mask_mode: ObservationMaskMode = ObservationMaskMode.HEAD_TAIL
    name: str = "observation_masking"

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        section = ContextSection(
            title="Task",
            purpose="Provide the task while delegating context control to masked tool observations.",
            body=task.problem_statement,
        )
        return PreparedContext(
            sections=[section],
            injected_text=task.problem_statement,
            runtime_hints=masking_runtime_hints(
                limit_chars=self.observation_limit_chars,
                mode=self.mask_mode,
            ),
            metadata={
                "workspace": str(workspace),
                "observation_limit_chars": self.observation_limit_chars,
                "observation_mask_mode": str(self.mask_mode),
            },
        )


@dataclass(slots=True)
class Bm25FlatStrategy:
    name: str = "bm25_flat"

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        artifacts = build_flat_lexical_retrieval(
            task_text=task.problem_statement,
            workspace=workspace,
            config=config.retrieval,
        )
        selected_artifacts, selection_meta = select_injected_artifacts(
            task_text=task.problem_statement,
            artifacts=artifacts,
            config=config.retrieval,
        )
        sections = build_flat_context_sections(
            task_text=task.problem_statement,
            artifacts=selected_artifacts,
            budget=config.budget,
            retrieval_label="Flat lexical retrieval",
            retrieval_purpose="Flat ranked file list from lexical BM25 retrieval.",
            context_purpose="Flat lexical top-k snippets without graph structure.",
        )
        return PreparedContext(
            sections=sections,
            retrieved_artifacts=selected_artifacts,
            injected_text=flatten_sections_to_text(sections),
            metadata={
                "workspace": str(workspace),
                "retriever": "bm25_flat",
                "retrieved_file_count": len({artifact.file_path for artifact in selected_artifacts}),
                "retrieved_snippet_count": len(selected_artifacts),
                **selection_meta,
            },
        )


@dataclass(slots=True)
class HybridFlatStrategy:
    name: str = "hybrid_flat"

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        artifacts = build_flat_hybrid_retrieval(
            task_text=task.problem_statement,
            workspace=workspace,
            config=config.retrieval,
        )
        selected_artifacts, selection_meta = select_injected_artifacts(
            task_text=task.problem_statement,
            artifacts=artifacts,
            config=config.retrieval,
        )
        sections = build_flat_context_sections(
            task_text=task.problem_statement,
            artifacts=selected_artifacts,
            budget=config.budget,
            retrieval_label="Flat hybrid retrieval",
            retrieval_purpose="Flat ranked file list from hybrid lexical + semantic retrieval.",
            context_purpose="Flat hybrid top-k snippets without graph structure.",
        )
        return PreparedContext(
            sections=sections,
            retrieved_artifacts=selected_artifacts,
            injected_text=flatten_sections_to_text(sections),
            metadata={
                "workspace": str(workspace),
                "retriever": "hybrid_flat",
                "retrieved_file_count": len({artifact.file_path for artifact in selected_artifacts}),
                "retrieved_snippet_count": len(selected_artifacts),
                **selection_meta,
            },
        )


@dataclass(slots=True)
class GraphPackStrategy:
    name: str = "graph_pack"

    def build_initial_context(
        self,
        task: TaskInstance,
        workspace: Path,
        config: RunConfig,
    ) -> PreparedContext:
        return build_graph_pack_context(
            task=task,
            workspace=workspace,
            config=config,
        )

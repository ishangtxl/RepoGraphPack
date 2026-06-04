from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class ArtifactKind(StrEnum):
    FILE = "file"
    SYMBOL = "symbol"
    SNIPPET = "snippet"
    TEST = "test"


@dataclass(slots=True)
class CodeSpan:
    file_path: str
    start_line: int
    end_line: int
    content: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.start_line <= 0 or self.end_line <= 0:
            raise ValueError("line numbers must be positive")
        if self.end_line < self.start_line:
            raise ValueError("end_line must be >= start_line")


@dataclass(slots=True)
class RetrievedArtifact:
    artifact_id: str
    kind: ArtifactKind
    file_path: str
    symbol_name: str | None = None
    score: float = 0.0
    rationale: str = ""
    span: CodeSpan | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class ContextSection:
    title: str
    purpose: str
    body: str
    source_artifact_ids: list[str] = field(default_factory=list)


@dataclass(slots=True)
class PreparedContext:
    sections: list[ContextSection] = field(default_factory=list)
    retrieved_artifacts: list[RetrievedArtifact] = field(default_factory=list)
    injected_text: str = ""
    runtime_hints: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class TurnUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cached_input_tokens: int = 0
    cost_usd: float = 0.0
    latency_seconds: float = 0.0


@dataclass(slots=True)
class TurnTrace:
    turn_index: int
    prompt_text: str
    retrieved_artifact_ids: list[str] = field(default_factory=list)
    injected_section_titles: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    assistant_text: str = ""
    usage: TurnUsage = field(default_factory=TurnUsage)


@dataclass(slots=True)
class RunRecord:
    run_id: str
    task_id: str
    benchmark_name: str
    condition_name: str
    model_name: str
    turns: list[TurnTrace] = field(default_factory=list)
    retrieved_artifacts: list[RetrievedArtifact] = field(default_factory=list)
    patch_text: str = ""
    patch_applied: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def total_input_tokens(self) -> int:
        return sum(turn.usage.input_tokens for turn in self.turns)

    @property
    def total_output_tokens(self) -> int:
        return sum(turn.usage.output_tokens for turn in self.turns)

    @property
    def total_cached_input_tokens(self) -> int:
        return sum(turn.usage.cached_input_tokens for turn in self.turns)

    @property
    def total_cost_usd(self) -> float:
        return round(sum(turn.usage.cost_usd for turn in self.turns), 6)

    @property
    def total_latency_seconds(self) -> float:
        return round(sum(turn.usage.latency_seconds for turn in self.turns), 6)

    @property
    def retrieved_files(self) -> list[str]:
        ordered: list[str] = []
        seen: set[str] = set()
        for artifact in self.retrieved_artifacts:
            if artifact.file_path not in seen:
                seen.add(artifact.file_path)
                ordered.append(artifact.file_path)
        return ordered

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

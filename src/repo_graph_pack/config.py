from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class ConditionName(StrEnum):
    """Primary context-management conditions used in experiments."""

    NO_RETRIEVAL = "no_retrieval"
    OBSERVATION_MASKING = "observation_masking"
    BM25_FLAT = "bm25_flat"
    HYBRID_FLAT = "hybrid_flat"
    TOOL_ONLY = "tool_only"
    GRAPH_PACK = "graph_pack"


@dataclass(slots=True)
class TokenBudgetConfig:
    """
    Budget policy for injected context.

    The section fractions do not need to sum to 1.0 exactly. The remainder is
    intentionally left available for the system prompt, task statement, and
    format overhead.
    """

    max_input_tokens: int = 8_000
    localization_fraction: float = 0.15
    excerpt_fraction: float = 0.60
    plan_fraction: float = 0.15

    def __post_init__(self) -> None:
        if self.max_input_tokens <= 0:
            raise ValueError("max_input_tokens must be positive")
        for name, value in (
            ("localization_fraction", self.localization_fraction),
            ("excerpt_fraction", self.excerpt_fraction),
            ("plan_fraction", self.plan_fraction),
        ):
            if not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between 0 and 1")
        if self.localization_fraction + self.excerpt_fraction + self.plan_fraction > 1.0:
            raise ValueError("section fractions must sum to at most 1.0")

    @property
    def localization_tokens(self) -> int:
        return int(self.max_input_tokens * self.localization_fraction)

    @property
    def excerpt_tokens(self) -> int:
        return int(self.max_input_tokens * self.excerpt_fraction)

    @property
    def plan_tokens(self) -> int:
        return int(self.max_input_tokens * self.plan_fraction)


@dataclass(slots=True)
class RetrievalConfig:
    """Retrieval knobs that should stay explicit and easy to audit."""

    seed_file_k: int = 20
    seed_symbol_k: int = 20
    rerank_k: int = 40
    final_context_k: int = 12
    graph_hops: int = 2
    excerpt_line_window: int = 24
    excerpt_hits_per_file: int = 3
    max_file_chars: int = 50_000
    bm25_k1: float = 1.2
    bm25_b: float = 0.75
    hybrid_rrf_k: int = 60
    hybrid_path_weight: float = 0.15
    hybrid_semantic_weight: float = 1.0
    max_injected_files: int = 2
    max_snippets_per_file: int = 1
    test_file_penalty: float = 0.35
    enable_local_retrieval_gate: bool = True
    local_gate_score_ratio: float = 1.2
    enable_dense: bool = True
    enable_graph_expansion: bool = True
    enable_call_expansion: bool = True
    enable_graph_line_anchoring: bool = True

    def __post_init__(self) -> None:
        integer_fields = (
            "seed_file_k",
            "seed_symbol_k",
            "rerank_k",
            "final_context_k",
            "graph_hops",
            "excerpt_line_window",
            "excerpt_hits_per_file",
            "max_file_chars",
            "hybrid_rrf_k",
            "max_injected_files",
            "max_snippets_per_file",
        )
        for name in integer_fields:
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be positive")
        if self.bm25_k1 <= 0:
            raise ValueError("bm25_k1 must be positive")
        if not 0.0 <= self.bm25_b <= 1.0:
            raise ValueError("bm25_b must be between 0 and 1")
        if self.hybrid_path_weight < 0.0:
            raise ValueError("hybrid_path_weight must be non-negative")
        if self.hybrid_semantic_weight <= 0.0:
            raise ValueError("hybrid_semantic_weight must be positive")
        if not 0.0 < self.test_file_penalty <= 1.0:
            raise ValueError("test_file_penalty must be in (0, 1]")
        if self.local_gate_score_ratio <= 1.0:
            raise ValueError("local_gate_score_ratio must be greater than 1.0")


@dataclass(slots=True)
class RunConfig:
    """Top-level run configuration shared by all conditions."""

    benchmark_name: str
    condition: ConditionName
    model_name: str
    max_turns: int = 20
    temperature: float = 0.0
    artifact_dir_name: str = "artifacts"
    budget: TokenBudgetConfig = field(default_factory=TokenBudgetConfig)
    retrieval: RetrievalConfig = field(default_factory=RetrievalConfig)

    def __post_init__(self) -> None:
        if not self.benchmark_name.strip():
            raise ValueError("benchmark_name must be non-empty")
        if not self.model_name.strip():
            raise ValueError("model_name must be non-empty")
        if self.max_turns <= 0:
            raise ValueError("max_turns must be positive")
        if not 0.0 <= self.temperature <= 2.0:
            raise ValueError("temperature must be between 0 and 2")

    @property
    def run_label(self) -> str:
        return f"{self.benchmark_name}:{self.condition}:{self.model_name}"

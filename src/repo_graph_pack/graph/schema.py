from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class GraphNodeKind(StrEnum):
    FILE = "file"
    SYMBOL = "symbol"
    TERM = "term"
    TEST = "test"


class EdgeProvenance(StrEnum):
    """Whether an edge was directly observed or inferred."""

    EXTRACTED = "extracted"
    INFERRED = "inferred"


class GraphEdgeKind(StrEnum):
    CONTAINS = "contains"
    IMPORTS = "imports"
    IMPORTED_BY = "imported_by"
    TEST_REFERENCES = "test_references"
    TERM_MATCH = "term_match"
    SYMBOL_MATCH = "symbol_match"
    CALLS = "calls"


@dataclass(slots=True)
class GraphNode:
    node_id: str
    kind: GraphNodeKind
    label: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class GraphEdge:
    source_id: str
    target_id: str
    kind: GraphEdgeKind
    weight: float = 1.0
    provenance: EdgeProvenance = EdgeProvenance.EXTRACTED
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class RepoGraph:
    nodes: dict[str, GraphNode] = field(default_factory=dict)
    outgoing: dict[str, list[GraphEdge]] = field(default_factory=dict)

    def add_node(self, node: GraphNode) -> None:
        self.nodes[node.node_id] = node

    def add_edge(self, edge: GraphEdge) -> None:
        if edge.source_id not in self.nodes or edge.target_id not in self.nodes:
            raise KeyError("graph edges must reference existing nodes")
        self.outgoing.setdefault(edge.source_id, []).append(edge)

    def neighbors(
        self,
        node_id: str,
        kinds: set[GraphEdgeKind] | None = None,
    ) -> list[GraphEdge]:
        edges = self.outgoing.get(node_id, [])
        if kinds is None:
            return list(edges)
        return [edge for edge in edges if edge.kind in kinds]

    @property
    def edge_count(self) -> int:
        return sum(len(edges) for edges in self.outgoing.values())

"""
Data structures for parsing Langflow export JSON and the intermediate
representation (FlowPlan) used by the compiler.

LangflowExport and its child dataclasses model the JSON structure produced by
the Langflow API/export.  FlowPlan (and FlowNode / FlowEdge) form the
intermediate representation that is consumed by the graph builder to produce a
runnable LangGraph.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LangflowNode:
    """A node as exported from Langflow JSON."""
    node_id: str
    type: str               # e.g. "ChatOpenAI", "Prompt", "RetrievalQA"
    label: str
    template: dict[str, Any]  # node configuration parameters
    position: dict[str, float] | None = None  # {x, y} for UI layout


@dataclass
class LangflowEdge:
    """A connection between two Langflow nodes."""
    source_id: str
    target_id: str
    source_handle: str | None = None
    target_handle: str | None = None


@dataclass
class LangflowExport:
    """Top-level Langflow export JSON structure."""
    id: str
    name: str
    description: str
    nodes: list[LangflowNode]
    edges: list[LangflowEdge]
    raw: dict[str, Any]  # preserve original for debugging


# ── Intermediate Representation ──────────────────────────────────

@dataclass
class FlowNode:
    """A node in the intermediate representation (one LangGraph node)."""
    name: str                         # node name in the graph
    langflow_type: str                # original Langflow type for traceability
    impl_ref: str                     # "prepare" | "rag" | "chat" | "summarize" | ...
    config: dict[str, Any] = field(default_factory=dict)


@dataclass
class FlowEdge:
    """A directed edge in the intermediate representation."""
    source: str
    target: str
    condition: str | None = None      # None = unconditional edge
    condition_map: dict[str, str] | None = None  # {result_value: target_node}


@dataclass
class FlowPlan:
    """Intermediate representation — node mapping result ready for graph building."""
    flow_id: str
    title: str
    description: str
    nodes: list[FlowNode]
    edges: list[FlowEdge]

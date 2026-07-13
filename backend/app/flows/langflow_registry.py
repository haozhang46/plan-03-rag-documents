"""
Dynamically registered flows imported from Langflow exports.

Maintains a separate registry of user-imported flows that can be
queried alongside the built-in FLOW_SPECS in GraphRegistry.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from app.flows.specs import FlowSpec


@dataclass
class LangflowFlowRecord:
    """Persistent record of a user-imported Langflow flow."""
    flow_id: str
    title: str
    description: str
    original_json: dict  # The Langflow export JSON
    compiled_graph: CompiledStateGraph | None = None
    created_at: str = ""
    updated_at: str = ""


class DynamicFlowRegistry:
    """Manages user-imported (Langflow) flows that are not part of FLOW_SPECS."""

    def __init__(self):
        self._records: dict[str, LangflowFlowRecord] = {}

    def register(self, record: LangflowFlowRecord) -> None:
        """Register a compiled flow record."""
        self._records[record.flow_id] = record

    def get(self, flow_id: str) -> LangflowFlowRecord | None:
        return self._records.get(flow_id)

    def get_spec(self, flow_id: str) -> FlowSpec | None:
        """Return a FlowSpec for the dynamic flow, or None if not found."""
        record = self._records.get(flow_id)
        if not record or not record.compiled_graph:
            return None
        return FlowSpec(
            flow_id=flow_id,
            title=record.title,
            description=record.description,
            builder=lambda cp, _g=record.compiled_graph: _g,
        )

    def remove(self, flow_id: str) -> bool:
        if flow_id in self._records:
            del self._records[flow_id]
            return True
        return False

    def list_flows(self) -> list[dict]:
        return [
            {
                "flow_id": rid,
                "title": r.title,
                "description": r.description,
                "default_skill_names": [],
            }
            for rid, r in self._records.items()
        ]

    def __contains__(self, flow_id: str) -> bool:
        return flow_id in self._records

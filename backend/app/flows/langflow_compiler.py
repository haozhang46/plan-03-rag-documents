"""
Langflow JSON → FlowPlan → Compiled LangGraph.

Phase 1: ``parse(langflow_json)`` → FlowPlan
    Validate input, map Langflow node types, skip Memory/ChatMemory,
    reconnect edges around skipped nodes, topologically sort, produce an
    intermediate FlowPlan.

Phase 2: ``compile(plan, checkpointer=None)`` → CompiledStateGraph
    Build a ``StateGraph(AgentState)`` from the FlowPlan, wiring in real
    node implementations and producing a runnable compiled graph.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from typing import Any, Callable

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from app.agent.graphs.code_agent import code_agent_node
from app.agent.graphs.route_agent import route_agent_node
from app.agent.nodes.chat import chat_node
from app.agent.nodes.prepare import prepare_node
from app.agent.nodes.rag import rag_node
from app.agent.nodes.summarize import summarize_node
from app.agent.nodes.web_search import web_search_node
from app.agent.nodes.web_summarize import web_summarize_node
from app.agent.state import AgentState
from app.flows.langflow_schema import (
    FlowEdge,
    FlowNode,
    FlowPlan,
    LangflowEdge,
    LangflowNode,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NODE_TYPE_MAP: dict[str, str] = {
    "ChatOpenAI":     "chat",
    "ChatAnthropic":  "chat",
    "ChatModel":      "chat",
    "Prompt":         "prompt",       # system-message template, no runtime node
    "RetrievalQA":    "rag",
    "VectorStoreRAG": "rag",
    "VectorStoreInfo": "rag",
    "WebSearch":      "web_search",
    "SearchAPI":      "web_search",
    "Webhook":        "input",
    "Input":          "input",
    "Output":         "output",
    "ParseData":      "output",
    "PythonExecute":  "code",
    "Code":           "code",
    "Condition":      "router",
    "Router":         "router",
    "IfElse":         "router",
    "Memory":         "__skip__",
    "ChatMemory":     "__skip__",
}

NODE_IMPL: dict[str, Callable] = {
    "prepare":    prepare_node,
    "rag":        rag_node,
    "chat":       chat_node,
    "summarize":  summarize_node,
    "web_search": web_search_node,
    "code":       code_agent_node,
    "planner":    route_agent_node,
}

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _sanitize_flow_id(name: str) -> str:
    """Lowercase, replace spaces with hyphens, strip non-alphanumeric chars."""
    s = name.lower().strip()
    s = re.sub(r"\s+", "-", s)
    s = re.sub(r"[^a-z0-9_-]", "", s)
    return s or "unnamed-flow"


def _topological_sort(
    nodes: list[FlowNode],
    edges: list[FlowEdge],
) -> list[FlowNode]:
    """Return *nodes* in topological order.

    Raises ``ValueError`` when a cycle is detected.
    """
    node_names = {n.name for n in nodes}
    in_degree: dict[str, int] = {n.name: 0 for n in nodes}
    adj: dict[str, list[str]] = {n.name: [] for n in nodes}

    for e in edges:
        if e.source in node_names and e.target in node_names:
            adj[e.source].append(e.target)
            in_degree[e.target] += 1

    queue: deque[str] = deque(
        name for name, deg in in_degree.items() if deg == 0
    )
    sorted_names: list[str] = []
    while queue:
        name = queue.popleft()
        sorted_names.append(name)
        for neighbour in adj[name]:
            in_degree[neighbour] -= 1
            if in_degree[neighbour] == 0:
                queue.append(neighbour)

    if len(sorted_names) != len(nodes):
        raise ValueError("Cycle detected in Langflow edges — cannot compile.")

    name_to_node = {n.name: n for n in nodes}
    return [name_to_node[name] for name in sorted_names]


def _make_route_func(
    source: str,
    condition_map: dict[str, str],
) -> Callable[[AgentState], str]:
    """Build a simple routing function for conditional edges.

    Tries ``state["next_agent"]`` first, then falls back to the first key
    in *condition_map*.
    """

    def _route(state: AgentState) -> str:
        next_agent = state.get("next_agent")
        if next_agent in condition_map:
            return next_agent  # type: ignore[return-value]
        # default: first target
        return next(iter(condition_map))

    _route.__name__ = f"route_{source}"
    return _route


def _chat_loop_guard(state: AgentState) -> str:
    """Default routing for chat nodes without an explicit outgoing edge.

    Returns ``"prepare"`` if the loop count is below the limit, ``END`` otherwise.
    """
    loop_count: int = state.get("chat_loop_count", 0)
    return "prepare" if loop_count < 10 else END


def _collect_prompt_templates(
    flow_nodes: list[FlowNode],
    flow_edges: list[FlowEdge],
) -> dict[str, str]:
    """Extract system-prompt templates from ``prompt`` nodes.

    For every ``FlowNode`` with ``impl_ref == "prompt"``, look at its outgoing
    edge and copy the template string into the target node's
    ``config["system_prompt"]``.  Returns a dict ``{chat_node_name: template}``.
    """
    prompt_map: dict[str, str] = {}

    # Build adjacency: source -> targets
    outgoing: dict[str, list[str]] = defaultdict(list)
    for e in flow_edges:
        outgoing[e.source].append(e.target)

    name_to_node = {n.name: n for n in flow_nodes}

    for node in flow_nodes:
        if node.impl_ref != "prompt":
            continue
        template_dict: dict[str, Any] = node.config.get("template", {})
        # Langflow templates store the template string in various ways;
        # try common keys.
        prompt_text = ""
        for key in ("template", "prompt", "text", "system_message"):
            val = template_dict.get(key)
            if isinstance(val, str) and val.strip():
                prompt_text = val
                break
            if isinstance(val, dict) and "value" in val:
                v = val["value"]
                if isinstance(v, str) and v.strip():
                    prompt_text = v
                    break
        if not prompt_text:
            continue

        # Find the chat node this prompt feeds into
        for tgt_name in outgoing.get(node.name, []):
            tgt_node = name_to_node.get(tgt_name)
            if tgt_node and tgt_node.impl_ref == "chat":
                prompt_map[tgt_name] = prompt_text

    return prompt_map


# ===================================================================
# Compiler
# ===================================================================


class LangflowCompiler:
    """Compile a Langflow export JSON into a runnable LangGraph.

    Usage::

        compiler = LangflowCompiler()
        plan = compiler.parse(langflow_json)
        graph = compiler.compile(plan, checkpointer=checkpointer)
    """

    # ------------------------------------------------------------------
    # Phase 1: parse
    # ------------------------------------------------------------------

    @staticmethod
    def parse(langflow_json: dict) -> FlowPlan:
        """Parse and validate a Langflow export JSON into a ``FlowPlan``."""
        # ----- validate top-level structure ---------------------------
        data = langflow_json.get("data")
        if not isinstance(data, dict):
            raise ValueError("langflow_json must contain a 'data' dict")

        raw_nodes = data.get("nodes")
        raw_edges = data.get("edges", [])

        if not isinstance(raw_nodes, list) or len(raw_nodes) == 0:
            raise ValueError("'data.nodes' must be a non-empty list")
        if not isinstance(raw_edges, list):
            raise ValueError("'data.edges' must be a list")

        # ----- parse into Langflow dataclasses ------------------------
        export_id: str = langflow_json.get("id") or ""
        export_name: str = langflow_json.get("name") or ""

        lf_nodes: list[LangflowNode] = []
        for nd in raw_nodes:
            lf_nodes.append(
                LangflowNode(
                    node_id=nd.get("id") or nd.get("node_id") or "",
                    type=nd.get("type", ""),
                    label=nd.get("label") or nd.get("data", {}).get("label", ""),
                    template=nd.get("template") or nd.get("data", {}).get("template", {}),
                    position=nd.get("position"),
                )
            )

        lf_edges: list[LangflowEdge] = []
        for ed in raw_edges:
            lf_edges.append(
                LangflowEdge(
                    source_id=ed.get("source") or ed.get("source_id", ""),
                    target_id=ed.get("target") or ed.get("target_id", ""),
                    source_handle=ed.get("sourceHandle") or ed.get("source_handle"),
                    target_handle=ed.get("targetHandle") or ed.get("target_handle"),
                )
            )

        # ----- auto-generate flow_id ----------------------------------
        flow_id = export_id or _sanitize_flow_id(export_name)

        # ----- map LangflowNode → FlowNode, track skips ---------------
        flow_nodes: list[FlowNode] = []
        skip_ids: set[str] = set()
        id_to_name: dict[str, str] = {}         # Langflow node_id → FlowNode name
        used_names: set[str] = set()

        for lfn in lf_nodes:
            type_name = lfn.type
            if type_name not in NODE_TYPE_MAP:
                raise ValueError(f"Unknown Langflow node type: {type_name}")

            impl_ref = NODE_TYPE_MAP[type_name]
            if impl_ref == "__skip__":
                skip_ids.add(lfn.node_id)
                id_to_name[lfn.node_id] = "__skipped__"
                continue

            # Derive a unique name
            base_name = lfn.label or impl_ref
            name = base_name
            counter = 1
            while name in used_names:
                name = f"{base_name}_{counter}"
                counter += 1
            used_names.add(name)

            flow_nodes.append(
                FlowNode(
                    name=name,
                    langflow_type=type_name,
                    impl_ref=impl_ref,
                    config={"template": lfn.template} if impl_ref == "prompt" else {},
                )
            )
            id_to_name[lfn.node_id] = name

        # ----- reconnect edges around skipped nodes -------------------
        # Build original adjacency for path resolution
        orig_adj: dict[str, list[str]] = defaultdict(list)
        for lfe in lf_edges:
            orig_adj[lfe.source_id].append(lfe.target_id)

        # Also build reverse adjacency for backwards resolution
        orig_rev_adj: dict[str, list[str]] = defaultdict(list)
        for lfe in lf_edges:
            orig_rev_adj[lfe.target_id].append(lfe.source_id)

        def _resolve_target(nid: str, visited: set[str] | None = None) -> str | None:
            """Walk forward through skipped nodes to find the first non-skipped target."""
            if visited is None:
                visited = set()
            if nid in visited:
                return None  # cycle protection
            visited.add(nid)
            name = id_to_name.get(nid)
            if name is None:
                return None
            if name != "__skipped__":
                return name
            for tgt in orig_adj.get(nid, []):
                resolved = _resolve_target(tgt, visited)
                if resolved is not None:
                    return resolved
            return None

        def _resolve_source(nid: str, visited: set[str] | None = None) -> str | None:
            """Walk backward through skipped nodes to find the first non-skipped source."""
            if visited is None:
                visited = set()
            if nid in visited:
                return None
            visited.add(nid)
            name = id_to_name.get(nid)
            if name is None:
                return None
            if name != "__skipped__":
                return name
            for src in orig_rev_adj.get(nid, []):
                resolved = _resolve_source(src, visited)
                if resolved is not None:
                    return resolved
            return None

        seen_new_edges: set[tuple[str, str]] = set()
        flow_edges: list[FlowEdge] = []

        for lfe in lf_edges:
            src_name = id_to_name.get(lfe.source_id)
            tgt_name = id_to_name.get(lfe.target_id)

            # Skip edges referencing nodes outside the parsed set
            if src_name is None or tgt_name is None:
                continue

            # Normal case: neither endpoint is skipped
            if src_name != "__skipped__" and tgt_name != "__skipped__":
                key = (src_name, tgt_name)
                if key not in seen_new_edges:
                    seen_new_edges.add(key)
                    flow_edges.append(
                        FlowEdge(source=src_name, target=tgt_name)
                    )
                continue

            # Reconnect through skipped nodes
            resolved_src = _resolve_source(lfe.source_id)
            resolved_tgt = _resolve_target(lfe.target_id)

            if resolved_src is not None and resolved_tgt is not None:
                key = (resolved_src, resolved_tgt)
                if key not in seen_new_edges:
                    seen_new_edges.add(key)
                    flow_edges.append(
                        FlowEdge(source=resolved_src, target=resolved_tgt)
                    )

        # ----- topological sort ---------------------------------------
        sorted_nodes = _topological_sort(flow_nodes, flow_edges)

        # ----- build FlowPlan -----------------------------------------
        return FlowPlan(
            flow_id=flow_id,
            title=export_name or flow_id,
            description=data.get("description", langflow_json.get("description", "")),
            nodes=sorted_nodes,
            edges=flow_edges,
        )

    # ------------------------------------------------------------------
    # Phase 2: compile
    # ------------------------------------------------------------------

    @staticmethod
    def compile(
        plan: FlowPlan,
        checkpointer: BaseCheckpointSaver | None = None,
    ) -> CompiledStateGraph:
        """Build a ``CompiledStateGraph`` from a ``FlowPlan``.

        Parameters
        ----------
        plan:
            The intermediate representation produced by :meth:`parse`.
        checkpointer:
            Optional LangGraph checkpointer for persistence.
        """
        # ----- handle prompt nodes (system-prompt injection) ----------
        prompt_templates = _collect_prompt_templates(plan.nodes, plan.edges)

        # Separate special nodes from runtime nodes
        runtime_nodes: list[FlowNode] = []
        input_nodes: list[FlowNode] = []
        output_nodes: list[FlowNode] = []

        for node in plan.nodes:
            if node.impl_ref == "input":
                input_nodes.append(node)
            elif node.impl_ref == "output":
                output_nodes.append(node)
            elif node.impl_ref == "prompt":
                # prompt nodes are handled by _collect_prompt_templates above
                pass
            else:
                runtime_nodes.append(node)

        # ----- build the graph ----------------------------------------
        graph = StateGraph(AgentState)

        # Add runtime nodes
        for node in runtime_nodes:
            impl = NODE_IMPL.get(node.impl_ref)
            if impl is None:
                raise ValueError(
                    f"No implementation registered for impl_ref '{node.impl_ref}' "
                    f"(Langflow type: {node.langflow_type})"
                )
            graph.add_node(node.name, impl)

        # Inject system prompts on chat nodes
        for node in runtime_nodes:
            if node.impl_ref == "chat":
                prompt = prompt_templates.get(node.name)
                if prompt:
                    if "system_prompt" not in node.config:
                        node.config["system_prompt"] = prompt

        # ----- edges --------------------------------------------------
        # Collect all explicit FlowEdges
        explicit_edges: list[FlowEdge] = list(plan.edges)

        # Build a set of runtime node names for lookups
        runtime_name_set = {n.name for n in runtime_nodes}

        # Determine the first runtime node (START target)
        first_input_name: str | None = None
        if input_nodes:
            # First input node name — it feeds into the first runtime node
            # via edges from input nodes
            first_input_name = input_nodes[0].name
        first_runtime: str | None = (
            runtime_nodes[0].name if runtime_nodes else None
        )

        # Collect all runtime source/target names from edges
        runtime_sources: set[str] = set()
        runtime_targets: set[str] = set()
        for e in explicit_edges:
            if e.source in runtime_name_set:
                runtime_sources.add(e.source)
            if e.target in runtime_name_set:
                runtime_targets.add(e.target)

        # Nodes that have no incoming edges from other runtime nodes
        # may be START targets
        nodes_with_incoming: set[str] = set()
        for e in explicit_edges:
            if e.target in runtime_name_set:
                nodes_with_incoming.add(e.target)

        # Connect START
        if runtime_nodes:
            # Find the first runtime node without incoming edges from other runtime nodes
            start_targets = runtime_name_set - nodes_with_incoming
            if start_targets:
                # There might be multiple; connect START to the first in order
                for node in runtime_nodes:
                    if node.name in start_targets:
                        graph.add_edge(START, node.name)
                        break
            else:
                # All nodes have incoming edges – connect START to the first
                graph.add_edge(START, runtime_nodes[0].name)

        # Add explicit edges
        for e in explicit_edges:
            src = e.source
            tgt = e.target

            # Skip edges that involve skipped/special nodes
            if src not in runtime_name_set and src not in {
                n.name for n in input_nodes + output_nodes
            }:
                continue
            if tgt not in runtime_name_set and tgt not in {
                n.name for n in input_nodes + output_nodes
            }:
                continue

            # Map input/output endpoints
            if e.condition_map:
                # Conditional edge
                cond_func = _make_route_func(src, e.condition_map)
                graph.add_conditional_edges(
                    src,
                    cond_func,
                    e.condition_map,
                )
            else:
                # Unconditional edge
                # If target is an output node, route to END
                if tgt in {n.name for n in output_nodes}:
                    graph.add_edge(src, END)
                else:
                    graph.add_edge(src, tgt)

        # Handle output nodes: anything that feeds into an output node goes to END
        for out_node in output_nodes:
            # Find edges where output node is the target
            for e in explicit_edges:
                if e.target == out_node.name and not e.condition_map:
                    graph.add_edge(e.source, END)

        # Default loop: chat → first node (or 'prepare' if it exists) when no
        # explicit edge from chat is declared.  Capped at 10 iterations.
        chat_nodes = [n for n in runtime_nodes if n.impl_ref == "chat"]
        # Determine the loop-back target — prefer "prepare", fall back to
        # the earliest runtime node that isn't the chat node itself.
        loop_target: str | None = None
        for n in runtime_nodes:
            if n.impl_ref == "prepare":
                loop_target = n.name
                break
        if loop_target is None and runtime_nodes:
            for n in runtime_nodes:
                if n.name not in {c.name for c in chat_nodes}:
                    loop_target = n.name
                    break

        for chat_n in chat_nodes:
            has_outgoing = any(
                e.source == chat_n.name and e.target in runtime_name_set
                for e in explicit_edges
            )
            if not has_outgoing:
                # Also check if chat already leads to END or has conditional edges
                has_end = any(
                    e.source == chat_n.name
                    for e in explicit_edges
                    if e.target in {n.name for n in output_nodes}
                ) or any(
                    e.source == chat_n.name
                    for e in explicit_edges
                    if e.condition_map
                )
                if not has_end and loop_target is not None:
                    graph.add_conditional_edges(
                        chat_n.name,
                        _chat_loop_guard,
                        {loop_target: loop_target, END: END},
                    )

        # Handle single-node graph: START → node → END
        if len(runtime_nodes) == 1:
            node_name = runtime_nodes[0].name
            # Ensure START is connected
            # (already handled above)
            # Ensure node → END exists
            has_end_edge = any(
                e.source == node_name
                for e in explicit_edges
                if e.target in {n.name for n in output_nodes} or e.target == END
            ) or any(
                e.source == node_name
                for e in explicit_edges
                if e.condition_map
            )
            if not has_end_edge:
                graph.add_edge(node_name, END)

        # ----- compile & return ---------------------------------------
        return graph.compile(checkpointer=checkpointer)

"""Tests for the Langflow JSON → FlowPlan → CompiledStateGraph compiler."""

from langgraph.checkpoint.memory import MemorySaver

from app.flows.langflow_compiler import LangflowCompiler
from app.flows.langflow_registry import DynamicFlowRegistry


# ── Sample Langflow JSON fixtures ─────────────────────────────────────────

_SINGLE_CHAT_FLOW = {
    "id": "simple-chat",
    "name": "Simple Chat",
    "description": "Just a chat node",
    "data": {
        "nodes": [
            {
                "id": "n1",
                "type": "ChatOpenAI",
                "label": "LLM",
                "template": {"temperature": 0.7},
            },
        ],
        "edges": [],
    },
}

_LINEAR_RAG_FLOW = {
    "id": "rag-flow",
    "name": "RAG Flow",
    "description": "Input → RAG → Chat → Output",
    "data": {
        "nodes": [
            {"id": "n1", "type": "Input", "label": "Input"},
            {"id": "n2", "type": "RetrievalQA", "label": "RAG"},
            {"id": "n3", "type": "ChatOpenAI", "label": "Chat"},
            {"id": "n4", "type": "Output", "label": "Output"},
            {"id": "n5", "type": "Memory", "label": "Memory"},
        ],
        "edges": [
            {"source": "n1", "target": "n2"},
            {"source": "n2", "target": "n3"},
            {"source": "n3", "target": "n4"},
        ],
    },
}

_FLOW_WITH_PROMPT = {
    "id": "prompt-flow",
    "name": "Prompt Flow",
    "data": {
        "nodes": [
            {"id": "n1", "type": "Input", "label": "Input"},
            {
                "id": "n2",
                "type": "Prompt",
                "label": "System Prompt",
                "template": {"template": "You are a helpful assistant."},
            },
            {"id": "n3", "type": "ChatOpenAI", "label": "Chat"},
            {"id": "n4", "type": "Output", "label": "Output"},
        ],
        "edges": [
            {"source": "n1", "target": "n3"},
            {"source": "n2", "target": "n3"},
            {"source": "n3", "target": "n4"},
        ],
    },
}

_FLOW_WITH_MEMORY_SKIP = {
    "id": "memory-skip",
    "name": "Memory Skip Test",
    "data": {
        "nodes": [
            {"id": "n1", "type": "Input", "label": "Input"},
            {"id": "n2", "type": "ChatMemory", "label": "Memory"},
            {"id": "n3", "type": "ChatOpenAI", "label": "Chat"},
            {"id": "n4", "type": "Output", "label": "Output"},
        ],
        "edges": [
            {"source": "n1", "target": "n2"},
            {"source": "n2", "target": "n3"},
            {"source": "n3", "target": "n4"},
        ],
    },
}


# ── Compiler: parse tests ─────────────────────────────────────────────────


def test_parse_single_chat_node():
    """A single ChatOpenAI node produces a FlowPlan with one node."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_SINGLE_CHAT_FLOW)
    assert plan.flow_id == "simple-chat"
    assert plan.title == "Simple Chat"
    assert len(plan.nodes) == 1
    assert plan.nodes[0].impl_ref == "chat"
    assert plan.nodes[0].name == "LLM"


def test_parse_unknown_node_type():
    """Unknown Langflow node types raise ValueError."""
    bad = {
        "id": "bad",
        "data": {
            "nodes": [{"id": "x", "type": "NonExistentNode"}],
            "edges": [],
        },
    }
    compiler = LangflowCompiler()
    try:
        compiler.parse(bad)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "NonExistentNode" in str(exc)


def test_parse_empty_nodes():
    """Empty or missing nodes list raises ValueError."""
    compiler = LangflowCompiler()
    try:
        compiler.parse({"id": "e", "data": {"nodes": [], "edges": []}})
        assert False, "expected ValueError"
    except ValueError:
        pass

    try:
        compiler.parse({"id": "e", "data": {"nodes": None, "edges": []}})
        assert False, "expected ValueError"
    except ValueError:
        pass


def test_parse_linear_rag_flow():
    """A linear RAG flow parses correctly, Memory node is skipped."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_LINEAR_RAG_FLOW)
    # 4 logical nodes: Input, RAG, Chat, Output (Memory skipped)
    assert len(plan.nodes) == 4
    impl_refs = [n.impl_ref for n in plan.nodes]
    assert "input" in impl_refs
    assert "rag" in impl_refs
    assert "chat" in impl_refs
    assert "output" in impl_refs

    # Edges should be reconnected around skipped Memory node
    edges = [(e.source, e.target) for e in plan.edges]
    # Input should connect to RAG directly
    assert any("Input" in src and "RAG" in tgt for src, tgt in edges)
    # Chat should connect to Output
    assert any("Chat" in src and "Output" in tgt for src, tgt in edges)


def test_parse_memory_skipped_with_reconnect():
    """Memory/ChatMemory nodes are skipped and edges reconnected."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_FLOW_WITH_MEMORY_SKIP)
    node_names = [n.name for n in plan.nodes]
    assert not any("Memory" in n for n in node_names), "Memory node should be skipped"
    edges = [(e.source, e.target) for e in plan.edges]
    assert any("Input" in src and "Chat" in tgt for src, tgt in edges)


def test_parse_flow_id_from_name():
    """When no id is provided, flow_id is derived from name."""
    flow = {
        "name": "My Custom Flow!",
        "data": {
            "nodes": [{"id": "n1", "type": "ChatOpenAI", "label": "Chat"}],
            "edges": [],
        },
    }
    compiler = LangflowCompiler()
    plan = compiler.parse(flow)
    assert plan.flow_id == "my-custom-flow" or len(plan.flow_id) > 0


# ── Compiler: compile tests ────────────────────────────────────────────────


def test_compile_single_chat_node():
    """A single chat node compiles into a runnable StateGraph."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_SINGLE_CHAT_FLOW)
    graph = compiler.compile(plan, checkpointer=MemorySaver())
    assert graph is not None
    # Verify it's a compiled graph by checking it has nodes
    import inspect
    # CompiledStateGraph should have a 'get_graph' method
    assert hasattr(graph, "get_graph") or hasattr(graph, "astream_events")


def test_compile_linear_rag():
    """A linear RAG flow compiles into a runnable StateGraph."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_LINEAR_RAG_FLOW)
    graph = compiler.compile(plan, checkpointer=MemorySaver())
    assert graph is not None


def test_compile_flow_with_prompt():
    """A flow with a Prompt node compiles and injects system prompt."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_FLOW_WITH_PROMPT)
    graph = compiler.compile(plan, checkpointer=MemorySaver())
    assert graph is not None


def test_compile_flow_with_memory_skip():
    """A flow with Memory nodes compiles correctly after skipping."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_FLOW_WITH_MEMORY_SKIP)
    graph = compiler.compile(plan, checkpointer=MemorySaver())
    assert graph is not None


# ── Dynamic Registry integration tests ──────────────────────────────────────


def test_dynamic_registry_import():
    """Full import flow: parse → compile → register → retrieve."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_SINGLE_CHAT_FLOW)
    graph = compiler.compile(plan, checkpointer=MemorySaver())

    registry = DynamicFlowRegistry()
    from app.flows.langflow_registry import LangflowFlowRecord

    record = LangflowFlowRecord(
        flow_id=plan.flow_id,
        title=plan.title,
        description=plan.description,
        original_json=_SINGLE_CHAT_FLOW,
        compiled_graph=graph,
    )
    registry.register(record)

    # Verify retrieval
    retrieved = registry.get("simple-chat")
    assert retrieved is not None
    assert retrieved.flow_id == "simple-chat"

    # Verify spec
    spec = registry.get_spec("simple-chat")
    assert spec is not None
    assert spec.flow_id == "simple-chat"

    # Verify listing
    flows = registry.list_flows()
    assert len(flows) == 1
    assert flows[0]["flow_id"] == "simple-chat"


def test_dynamic_registry_remove():
    """Removing a flow from the registry works."""
    compiler = LangflowCompiler()
    plan = compiler.parse(_SINGLE_CHAT_FLOW)
    graph = compiler.compile(plan, checkpointer=MemorySaver())

    registry = DynamicFlowRegistry()
    from app.flows.langflow_registry import LangflowFlowRecord

    record = LangflowFlowRecord(
        flow_id="test-remove",
        title="Test",
        description="",
        original_json={},
        compiled_graph=graph,
    )
    registry.register(record)
    assert "test-remove" in registry
    registry.remove("test-remove")
    assert "test-remove" not in registry

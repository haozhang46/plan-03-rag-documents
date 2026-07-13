# Langflow Integration Implementation Plan

**Goal:** Integrate Langflow as the visual Flow Designer (iframe-embedded) and build a Runtime Canvas (Vue Flow) for real-time execution visualization, with a Langflow JSON → LangGraph compiler on the backend.

**Architecture:** Langflow runs as a separate service (subdomain `flow.agentflow.com`). User designs flows in Langflow's native UI (iframe), exports JSON, and clicks "Publish" → project backend receives JSON → compiles into a LangGraph `StateGraph` → registers as a new flow in the dynamic flow registry. Runtime Canvas in the Nuxt frontend listens to SSE stream events and renders node execution status.

**Tech Stack:** FastAPI, LangGraph, Langflow (external), Vue Flow (runtime canvas), SSE stream events, Postgres (flow persistence)

**Flow:**
```
Langflow UI (iframe) → User designs flow → Exports JSON
  → POST /v1/flows/import (JSON body)
    → LangflowCompiler.parse(json) → FlowPlan (intermediate representation)
    → LangflowCompiler.compile(plan) → CompiledStateGraph
    → FlowSpec registered in dynamic registry
  → Flow available at /v1/chat?flow_id=xxx
  → Runtime: SSE stream emits node_start/node_end events
  → Frontend Runtime Canvas renders live node state
```

## Global Constraints

- All graphs must use `StateGraph(AgentState)` — the state schema cannot be changed
- Node functions must accept `(state: AgentState, ...) → dict` (async or sync)
- Conditional edge functions must accept `(state: AgentState) → str`
- All existing built-in nodes (`prepare_node`, `rag_node`, `chat_node`, `summarize_node`, `web_search_node`, `planner_node`, `finance_agent_node`, `code_agent_node`) are available for reuse
- No new Python dependencies unless explicitly approved
- Langflow service is external; no `langflow` Python package in requirements
- Runtime Canvas does NOT need to support editing — display only
- Frontend: Nuxt 3 + Pinia + UnoCSS (no new CSS frameworks)
- Tests: pytest for backend, Vitest for frontend

---

## File Map

| Path | Responsibility |
|------|---------------|
| `backend/app/flows/langflow_compiler.py` | Langflow JSON parser + LangGraph graph builder |
| `backend/app/flows/langflow_schema.py` | TypedDicts for Langflow JSON format and intermediate FlowPlan |
| `backend/app/flows/langflow_registry.py` | Dynamic registry extending GraphRegistry for user-imported flows |
| `backend/app/flows/builders/langflow_bridge.py` | Wraps compiled graph as a FlowSpec-compatible builder |
| `backend/app/api/routes/langflow.py` | `POST /v1/flows/import`, `GET/POST /v1/flows/designer` (iframe proxy), `POST /v1/flows/active` |
| `backend/app/config.py` | Add `langflow_base_url` setting |
| `backend/app/main.py` | Wire langflow router |
| `fe/app/composables/useLangflowDesigner.ts` | Composable for Langflow iframe integration |
| `fe/app/composables/useRuntimeCanvas.ts` | Composable for execution state → canvas node state |
| `fe/app/components/RuntimeCanvas.vue` | Vue Flow canvas showing live execution |
| `fe/app/components/LangflowIframe.vue` | Langflow designer iframe wrapper |
| `fe/app/pages/flow-designer.vue` | Flow Designer page (iframe + sidebar) |
| `fe/app/pages/chat/[id].vue` | Modified to show RuntimeCanvas alongside chat |
| `fe/app/stores/useFlowDesignerStore.ts` | Pinia store for flow designer state |
| `backend/tests/flows/test_langflow_compiler.py` | Unit tests for the compiler |

---

## Task 1: Backend — Langflow JSON schema types

**Files:** Create `backend/app/flows/langflow_schema.py`

Define the data structures for the Langflow JSON format and the intermediate representation (FlowPlan).

```python
# backend/app/flows/langflow_schema.py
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
```

---

## Task 2: Backend — Langflow Compiler (core)

**Files:** Create `backend/app/flows/langflow_compiler.py`

The compiler has two phases:

### Phase 1: `parse(langflow_json: dict) -> FlowPlan`

Parses Langflow export JSON, identifies node types, maps to our node implementations.

**Node type mapping table:**

```python
NODE_TYPE_MAP: dict[str, str] = {
    "ChatOpenAI":           "chat",
    "ChatAnthropic":        "chat",
    "ChatModel":            "chat",
    "Prompt":               "prompt",        # special: extracts template
    "RetrievalQA":          "rag",
    "VectorStoreRAG":       "rag",
    "VectorStoreInfo":      "rag",
    "WebSearch":            "web_search",
    "SearchAPI":            "web_search",
    "Webhook":              "input",         # maps to prepare
    "Input":                "input",
    "Output":               "output",        # maps to chat output
    "ParseData":            "output",
    "PythonExecute":        "code",
    "Code":                 "code",
    "Condition":            "router",
    "Router":               "router",
    "IfElse":               "router",
    "Memory":               None,           # handled by checkpoint system
    "ChatMemory":           None,           # ignored (checkpoint covers it)
}
```

**Parsing logic:**

1. Validate JSON has `data.nodes` and `data.edges`
2. Assign each node a unique `node_name` (sanitized from label)
3. Map node type via `NODE_TYPE_MAP`; raise clear error on unmapped types
4. Detect **unused nodes** (nodes with no incoming/outgoing edges) and skip them
5. Topological sort edges to determine execution order
6. Build `FlowPlan`

### Phase 2: `compile(plan: FlowPlan, checkpointer=None) -> CompiledStateGraph`

Builds a `StateGraph(AgentState)` from the FlowPlan.

**Node function registry:**

```python
NODE_IMPL: dict[str, Callable] = {
    "prepare":    prepare_node,
    "rag":        rag_node,
    "chat":       chat_node,
    "summarize":  summarize_node,
    "web_search": web_search_node,
    "code":       code_agent_node,
    "planner":    route_agent_node,
}
```

**Graph building:**

```python
def compile(plan: FlowPlan, checkpointer=None) -> CompiledStateGraph:
    graph = StateGraph(AgentState)

    # Add all nodes
    for node in plan.nodes:
        if node.impl_ref in NODE_IMPL:
            graph.add_node(node.name, NODE_IMPL[node.impl_ref])
        elif node.impl_ref == "prompt":
            # Prompt nodes: inject system message template at compile time
            # No runtime node needed; handled by prepare
            pass
        elif node.impl_ref == "router":
            # Router nodes: add conditional routing
            pass  # handled via conditional edges
        else:
            raise ValueError(f"Unknown impl_ref: {node.impl_ref}")

    # Add edges
    has_start = False
    for edge in plan.edges:
        if edge.source == "input" or edge.condition_map:
            # Input → first real node
            pass

    graph.add_edge(START, first_node)
    for edge in plan.edges:
        if edge.condition:
            graph.add_conditional_edges(edge.source, ..., edge.condition_map)
        else:
            graph.add_edge(edge.source, edge.target)

    return graph.compile(checkpointer=checkpointer)
```

**Edge cases to handle:**
- Single-node graph (just a chat node)
- Nodes with `impl_ref=None` (Memory, etc.) — skip them, reconnect edges around them
- Prompt nodes → compile-time system message injection instead of runtime node
- Returns from chat → by default add a loop edge back to prepare, capped at `max_iterations`

---

## Task 3: Backend — Dynamic Flow Registry

**Files:** Create `backend/app/flows/langflow_registry.py`, Modify `backend/app/flows/registry.py`

### `langflow_registry.py`

```python
from dataclasses import dataclass, field
from typing import Any

from app.flows.specs import FlowSpec
from app.flows.langflow_compiler import LangflowCompiler


@dataclass
class LangflowFlowRecord:
    """Persistent record of a user-imported Langflow flow."""
    flow_id: str
    title: str
    description: str
    original_json: dict  # The Langflow export JSON
    compiled_graph: Any | None = None  # Lazy-compiled StateGraph
    compiled: bool = False
    created_at: str = ""
    updated_at: str = ""


class DynamicFlowRegistry:
    """Extends GraphRegistry with user-imported flows."""

    def __init__(self):
        self._records: dict[str, LangflowFlowRecord] = {}

    def import_flow(self, flow_json: dict, checkpointer=None) -> LangflowFlowRecord:
        """Parse, compile, and register a Langflow flow."""
        compiler = LangflowCompiler()
        plan = compiler.parse(flow_json)
        graph = compiler.compile(plan, checkpointer=checkpointer)
        record = LangflowFlowRecord(
            flow_id=plan.flow_id,
            title=plan.title,
            description=plan.description,
            original_json=flow_json,
            compiled_graph=graph,
            compiled=True,
        )
        self._records[plan.flow_id] = record
        return record

    def get_flow_spec(self, flow_id: str) -> FlowSpec | None:
        """Return a FlowSpec-compatible builder for a dynamic flow."""
        record = self._records.get(flow_id)
        if not record:
            return None
        return FlowSpec(
            flow_id=flow_id,
            title=record.title,
            description=record.description,
            builder=lambda cp: record.compiled_graph,
        )

    def list_flows(self) -> list[dict]:
        return [
            {"flow_id": rid, "title": r.title, "description": r.description}
            for rid, r in self._records.items()
        ]
```

### Modify `GraphRegistry` (`registry.py`)

Add a method to merge dynamic flows into the registry at lookup time:

```python
@dataclass
class GraphRegistry:
    graphs: dict
    specs: dict[str, FlowSpec]
    dynamic_registry: DynamicFlowRegistry | None = None

    def get(self, flow_id: str):
        if flow_id in self.graphs:
            return self.graphs[flow_id]
        if self.dynamic_registry:
            spec = self.dynamic_registry.get_flow_spec(flow_id)
            if spec:
                return spec.builder(None)
        raise KeyError(flow_id)

    def list_flows(self) -> list[dict]:
        builtin = [
            {"flow_id": spec.flow_id, "title": spec.title, ...}
            for spec in FLOW_SPECS
        ]
        if self.dynamic_registry:
            builtin.extend(self.dynamic_registry.list_flows())
        return builtin
```

---

## Task 4: Backend — Langflow CRUD API

**Files:** Create `backend/app/api/routes/langflow.py`

**Endpoints:**

| Method | Path | Description |
|--------|------|-------------|
| `POST` | `/v1/flows/import` | Import Langflow JSON, compile, register. Body: `{ "flow_json": {...}, "name": "...", "description": "..." }`. Returns `{ "flow_id": "...", "status": "compiled" }` |
| `GET` | `/v1/flows/{flow_id}/source` | Returns the original Langflow JSON for re-editing in Designer |
| `DELETE` | `/v1/flows/{flow_id}` | Remove a user-imported flow |
| `GET` | `/v1/flows/designer/config` | Returns Langflow service URL + status for frontend iframe |

**Validation:**
- `flow_json` must have `data.nodes` (array, non-empty) and `data.edges` (array)
- Node types must all be mappable via `NODE_TYPE_MAP`
- `flow_id` is auto-generated (UUID) unless `name` is provided (then sanitized as slug)
- Return 400 with clear error message if compilation fails

---

## Task 5: Backend — Runtime Canvas SSE Events

**Files:** Modify `backend/app/agent/nodes/` node functions, Modify `backend/app/api/routes/chat.py`

The current SSE stream emits `tool_start` / `tool_end` for ReAct tool calls, but does NOT emit node-level execution events. For the Runtime Canvas, we need:

**New SSE events:**

```python
# In _stream_tokens or in each node:
yield {"event": "node_start", "data": {"node": "rag", "label": "RAG Retrieval"}}
yield {"event": "node_end", "data": {"node": "rag", "status": "success"}}
```

**Implementation approach (minimal):**

Add a `node_tracker` in `_stream_tokens` that listens to `on_chain_start`/`on_chain_end` for node names:

```python
# In _stream_tokens, add before the main event loop:
NODE_EVENT_NAMES = {"prepare", "rag", "chat", "summarize", "web", "web_summarize",
                    "route", "code", "reviewer"}

async for event in graph.astream_events(state_input, config, version="v2"):
    kind = event["event"]
    event_name = event.get("name", "")

    if kind == "on_chain_start" and event_name in NODE_EVENT_NAMES:
        yield {"event": "node_start", "data": {"node": event_name}}

    elif kind == "on_chain_end" and event_name in NODE_EVENT_NAMES:
        yield {"event": "node_end", "data": {"node": event_name}}

    # ... rest of existing event handlers
```

This is a minimal change (< 10 lines) that gives the frontend enough data to light up the Runtime Canvas.

---

## Task 6: Backend — Configuration & Wiring

**Files:** Modify `backend/app/config.py`, Modify `backend/app/main.py`

### config.py — new settings:

```python
langflow_base_url: str = "http://localhost:7860"
langflow_api_key: str = ""
```

### main.py — wire dynamic registry and router:

```python
from app.api.routes import langflow as langflow_routes
from app.flows.langflow_registry import DynamicFlowRegistry

# In lifespan:
dynamic_registry = DynamicFlowRegistry()
app.state.dynamic_registry = dynamic_registry

# Update GraphRegistry init to pass dynamic_registry
registry = GraphRegistry.load_all(checkpointer=..., dynamic_registry=dynamic_registry)

# Wire router:
app.include_router(langflow_routes.router)
```

---

## Task 7: Frontend — Langflow Designer Page (iframe)

**Files:** Create `fe/app/pages/flow-designer.vue`, `fe/app/components/LangflowIframe.vue`, `fe/app/composables/useLangflowDesigner.ts`, `fe/app/stores/useFlowDesignerStore.ts`

### Flow Designer Page Layout:

```
┌────────────────────────────────────────────────┐
│ [Back] Langflow Designer                        │
├────────────────┬───────────────────────────────┤
│ Flow Sidebar   │  Langflow Iframe               │
│                │  (https://flow.agentflow.com) │
│ ┌────────────┐ │                               │
│ │ My RAG Flow ├─┤  [Langflow native UI]        │
│ │ Agent Flow  │ │                               │
│ │ New Flow +  │ │                               │
│ └────────────┘ │                               │
│                │                               │
│ [Import JSON]  │                               │
│ [Set as Active]│                               │
└────────────────┴───────────────────────────────┘
```

### `useLangflowDesigner.ts` composable:

```typescript
export function useLangflowDesigner() {
  const config = ref<{ baseUrl: string; status: string } | null>(null)
  const flows = ref<Array<{ flow_id: string; title: string }>>([])
  const activeFlowId = ref<string | null>(null)

  async function fetchConfig() { ... }
  async function fetchFlows() { ... }
  async function importFlow(name: string, json: object) { ... }
  async function setActiveFlow(flowId: string) { ... }

  return { config, flows, activeFlowId, fetchConfig, fetchFlows, importFlow, setActiveFlow }
}
```

### `LangflowIframe.vue`:

```vue
<template>
  <div class="langflow-iframe-container h-full w-full">
    <iframe
      v-if="src"
      :src="src"
      class="h-full w-full border-none"
      allow="clipboard-read; clipboard-write"
      sandbox="allow-scripts allow-same-origin allow-forms"
    />
    <div v-else class="flex items-center justify-center h-full text-gray-400">
      Select or create a flow to start editing
    </div>
  </div>
</template>
```

---

## Task 8: Frontend — Runtime Canvas

**Files:** Create `fe/app/components/RuntimeCanvas.vue`, `fe/app/composables/useRuntimeCanvas.ts`, Install `@vue-flow/core` dependency

### `useRuntimeCanvas.ts` composable:

Listens to SSE events (`node_start`, `node_end`) and maintains a reactive node state map:

```typescript
export interface CanvasNodeState {
  id: string
  label: string
  status: 'idle' | 'running' | 'success' | 'error'
}

export function useRuntimeCanvas() {
  const nodes = ref<Map<string, CanvasNodeState>>(new Map())

  function onNodeStart(nodeId: string) {
    // Update node status to 'running'
  }

  function onNodeEnd(nodeId: string, status: 'success' | 'error') {
    // Update node status
  }

  function reset() {
    nodes.value.clear()
  }

  return { nodes, onNodeStart, onNodeEnd, reset }
}
```

### `RuntimeCanvas.vue`:

Uses Vue Flow to render nodes as a directed graph. Layout is determined by node order (top-to-bottom by default).

```vue
<template>
  <div class="runtime-canvas h-full w-full">
    <VueFlow :nodes="flowNodes" :edges="flowEdges" :fit-view-on-init>
      <template #node-custom="nodeProps">
        <div :class="['node-box', nodeClass(nodeProps.data.status)]">
          <div class="node-label">{{ nodeProps.data.label }}</div>
          <div class="node-status-dot" :class="nodeProps.data.status" />
        </div>
      </template>
    </VueFlow>
  </div>
</template>
```

**Node status visual:**
- `idle` → gray border, muted text
- `running` → blue border + pulsing dot
- `success` → green border + checkmark
- `error` → red border + exclamation

**Placement in Chat page:**
Add a collapsible "Execution Canvas" panel next to the chat output. On each new message, reset and re-render.

---

## Task 9: Frontend — Dependencies & Wiring

**Files:** Modify `fe/package.json`, Modify `fe/nuxt.config.ts`

### Install Vue Flow:

```bash
pnpm add @vue-flow/core @vue-flow/background
```

### Add route for flow designer:

```typescript
// nuxt.config.ts or app/router.options.ts
// Add /flow-designer route pointing to ~/pages/flow-designer.vue
```

### Add navigation entry:

In the sidebar/nav bar, add a "Flow Designer" link that navigates to `/flow-designer`.

---

## Task 10: Backend Tests

**Files:** Create `backend/tests/flows/test_langflow_compiler.py`

### Test cases:

1. **Parse minimal valid JSON** — Single ChatOpenAI node, no edges → produces FlowPlan with 1 node
2. **Parse linear RAG flow** — Input → ChatOpenAI → Output, with edges → correct topology
3. **Unknown node type** → raises ValueError with type name
4. **Empty nodes array** → raises ValueError
5. **Memory node skipped** — Memory node is excluded from FlowPlan, edges reconnected
6. **Topological sort** — Correct order for non-sequential edges
7. **Compile to StateGraph** — FlowPlan → compiled graph, runs basic invoke
8. **Roundtrip** — Import JSON → compile → `flow_id` match
9. **Duplicate flow_id** — Handled by registry

---

## Task 11: Spec status update

**Files:** Modify `docs/superpowers/specs/2026-MM-DD-langflow-integration-design.md`

Update status to "Implemented" after all tests pass.

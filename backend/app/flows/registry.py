from app.flows.builders import (
    default,
    finance,
    general_react,
    knowledge,
    linear_rag,
    parallel,
    rag_flow,
    supervisor,
)
from app.flows.langflow_registry import DynamicFlowRegistry
from app.flows.specs import FlowSpec

FLOW_SPECS: tuple[FlowSpec, ...] = (
    FlowSpec(
        flow_id="default",
        title="Default (env)",
        description="Uses SUPERVISOR_MODE and DISPATCH_MODE from environment.",
        builder=default.build,
    ),
    FlowSpec(
        flow_id="linear-rag",
        title="Linear RAG",
        description="prepare → summarize? → rag → chat",
        builder=linear_rag.build,
    ),
    FlowSpec(
        flow_id="supervisor",
        title="Supervisor",
        description="route ⇄ rag | code → chat",
        builder=supervisor.build,
    ),
    FlowSpec(
        flow_id="parallel",
        title="Parallel Map-Reduce",
        description="Dispatch rag/code/chat workers then reduce.",
        builder=parallel.build,
    ),
    FlowSpec(
        flow_id="knowledge-rag",
        title="Knowledge / notes",
        description="RAG-focused supervisor flow for document Q&A.",
        builder=knowledge.build,
    ),
    FlowSpec(
        flow_id="rag-flow",
        title="RAG Flow (RAGFlow)",
        description="prepare → rag → chat via RAGFlow. Skips rag without dataset_ids.",
        builder=rag_flow.build,
    ),
    FlowSpec(
        flow_id="finance-agent",
        title="Personal Finance",
        description="Finance Q&A and ledger actions via personalFinancial internal APIs.",
        builder=finance.build,
        default_skill_names=["personal-finance"],
    ),
    FlowSpec(
        flow_id="general-react",
        title="General ReAct",
        description="ReAct loop with desktop git/shell tools (auto-detected).",
        builder=general_react.build,
    ),
)


class GraphRegistry:
    def __init__(self, graphs: dict, specs: dict[str, FlowSpec], dynamic_registry: DynamicFlowRegistry | None = None):
        self.graphs = graphs
        self.specs = specs
        self.dynamic_registry = dynamic_registry

    @classmethod
    def load_all(cls, checkpointer=None, dynamic_registry=None) -> "GraphRegistry":
        graphs = {}
        specs: dict[str, FlowSpec] = {}
        for spec in FLOW_SPECS:
            graphs[spec.flow_id] = spec.builder(checkpointer)
            specs[spec.flow_id] = spec
        return cls(graphs=graphs, specs=specs, dynamic_registry=dynamic_registry)

    def get(self, flow_id: str):
        if flow_id in self.graphs:
            return self.graphs[flow_id]
        if self.dynamic_registry and flow_id in self.dynamic_registry:
            spec = self.dynamic_registry.get_spec(flow_id)
            if spec:
                # Compile on demand and cache
                graph = spec.builder(None)
                self.graphs[flow_id] = graph
                return graph
        raise KeyError(flow_id)

    def get_spec(self, flow_id: str) -> FlowSpec:
        if flow_id in self.specs:
            return self.specs[flow_id]
        if self.dynamic_registry:
            spec = self.dynamic_registry.get_spec(flow_id)
            if spec:
                return spec
        raise KeyError(flow_id)

    def list_flows(self) -> list[dict]:
        result = [
            {
                "flow_id": spec.flow_id,
                "title": spec.title,
                "description": spec.description,
                "default_skill_names": list(spec.default_skill_names),
            }
            for spec in FLOW_SPECS
        ]
        if self.dynamic_registry:
            result.extend(self.dynamic_registry.list_flows())
        return result

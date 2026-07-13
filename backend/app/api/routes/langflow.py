from fastapi import APIRouter, HTTPException, Request
from langgraph.checkpoint.memory import MemorySaver
from pydantic import BaseModel, Field

from app.auth.tenant import TenantDep
from app.config import get_settings

router = APIRouter(prefix="/v1")


class LangflowImportRequest(BaseModel):
    flow_json: dict = Field(..., description="Langflow export JSON")
    name: str | None = None
    description: str | None = None


@router.post("/flows/import")
async def import_langflow_flow(req: LangflowImportRequest, request: Request, tenant_id: TenantDep):
    from app.flows.langflow_compiler import LangflowCompiler
    from app.flows.langflow_registry import LangflowFlowRecord

    compiler = LangflowCompiler()

    # Validate that flow_json.data.nodes exists and is non-empty
    data = req.flow_json.get("data")
    if not isinstance(data, dict):
        raise HTTPException(
            status_code=400,
            detail="flow_json must contain a 'data' dict",
        )
    nodes = data.get("nodes")
    if not isinstance(nodes, list) or len(nodes) == 0:
        raise HTTPException(
            status_code=400,
            detail="flow_json.data.nodes is missing or empty",
        )
    if len(nodes) > 100:
        raise HTTPException(
            status_code=400,
            detail=f"Too many nodes: {len(nodes)} (max 100)",
        )

    try:
        plan = compiler.parse(req.flow_json)
    except ValueError as exc:
        # Catch unmappable node types or other parse errors
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compilation failed: {exc}")

    # Override name/description if provided
    if req.name:
        plan.title = req.name
    if req.description:
        plan.description = req.description

    try:
        graph = compiler.compile(plan, checkpointer=MemorySaver())
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Compilation failed: {exc}")

    record = LangflowFlowRecord(
        flow_id=plan.flow_id,
        title=plan.title,
        description=plan.description,
        original_json=req.flow_json,
        compiled_graph=graph,
    )

    # Access dynamic registry from app state
    dynamic_registry = getattr(request.app.state, "dynamic_registry", None)
    if dynamic_registry is None:
        raise HTTPException(
            status_code=500, detail="Dynamic registry not available"
        )
    dynamic_registry.register(record)

    return {
        "flow_id": plan.flow_id,
        "title": plan.title,
        "status": "compiled",
        "node_count": len(plan.nodes),
    }


@router.get("/flows/{flow_id}/source")
async def get_flow_source(flow_id: str, request: Request, tenant_id: TenantDep):
    dynamic_registry = getattr(request.app.state, "dynamic_registry", None)
    if dynamic_registry is None:
        raise HTTPException(
            status_code=500, detail="Dynamic registry not available"
        )

    record = dynamic_registry.get(flow_id)
    if record is None:
        raise HTTPException(status_code=404, detail=f"Flow '{flow_id}' not found")

    return record.original_json


@router.delete("/flows/{flow_id}")
async def delete_flow(flow_id: str, request: Request, tenant_id: TenantDep):
    dynamic_registry = getattr(request.app.state, "dynamic_registry", None)
    if dynamic_registry is None:
        raise HTTPException(
            status_code=500, detail="Dynamic registry not available"
        )

    removed = dynamic_registry.remove(flow_id)
    if not removed:
        raise HTTPException(status_code=404, detail=f"Flow '{flow_id}' not found")

    return {"status": "deleted", "flow_id": flow_id}


@router.get("/flows/designer/config")
async def designer_config(tenant_id: TenantDep):
    settings = get_settings()
    base_url = getattr(settings, "langflow_base_url", None)
    if not base_url:
        return {"langflow_base_url": None, "status": "not_configured"}
    return {"langflow_base_url": base_url, "status": "available"}

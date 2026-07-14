from fastapi import APIRouter, HTTPException, Request, Query

from app.api.thread_messages import checkpoint_messages_to_ui
from app.auth.tenant import TenantDep

router = APIRouter(prefix="/v1")


def _checkpoint_thread_id(flow_id: str, client_thread_id: str) -> str:
    return f"{flow_id}:{client_thread_id}"


@router.get("/threads/{thread_id}/messages")
async def get_thread_messages(
    thread_id: str,
    request: Request,
    tenant_id: TenantDep,
    flow_id: str = Query("default", description="Flow ID to resolve graph"),
) -> list[dict]:
    registry = getattr(request.app.state, "graph_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="graph registry unavailable")
    try:
        graph = registry.get(flow_id)
    except KeyError:
        raise HTTPException(status_code=400, detail=f"unknown flow_id: {flow_id}")

    config = {"configurable": {"thread_id": _checkpoint_thread_id(flow_id, thread_id)}}

    try:
        state = await graph.aget_state(config)
    except NotImplementedError:
        raise HTTPException(
            status_code=501,
            detail="checkpointer does not support state retrieval",
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"failed to retrieve state: {exc}")

    if state is None:
        return []

    messages: list = state.values.get("messages", [])
    return checkpoint_messages_to_ui(messages)

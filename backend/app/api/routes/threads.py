import json

from fastapi import APIRouter, HTTPException, Request, Query
from langgraph.types import Command
from sse_starlette.sse import EventSourceResponse

from app.agent.clarification import clarification_service
from app.agent.models.clarification import ClarificationAnswerRequest
from app.api.routes.chat import _after_stream_clarification_events, _stream_tokens
from app.api.thread_messages import checkpoint_messages_to_ui
from app.auth.tenant import TenantDep

router = APIRouter(prefix="/v1")


def _checkpoint_thread_id(flow_id: str, client_thread_id: str) -> str:
    return f"{flow_id}:{client_thread_id}"


def _resolve_graph_for_thread(request: Request, flow_id: str):
    registry = getattr(request.app.state, "graph_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="graph registry unavailable")
    try:
        return registry.get(flow_id)
    except KeyError:
        raise HTTPException(status_code=400, detail=f"unknown flow_id: {flow_id}")


@router.get("/threads/{thread_id}/messages")
async def get_thread_messages(
    thread_id: str,
    request: Request,
    tenant_id: TenantDep,
    flow_id: str = Query("default", description="Flow ID to resolve graph"),
) -> list[dict]:
    graph = _resolve_graph_for_thread(request, flow_id)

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


@router.post("/threads/{thread_id}/clarifications/{clarification_id}")
async def answer_clarification(
    thread_id: str,
    clarification_id: str,
    body: ClarificationAnswerRequest,
    request: Request,
    tenant_id: TenantDep,
    flow_id: str = Query("default"),
) -> EventSourceResponse:
    thread_key = _checkpoint_thread_id(flow_id, thread_id)
    # Resolve graph before validate_and_answer so a failed resolve cannot
    # leave the clarification marked answered while the interrupt remains.
    graph = _resolve_graph_for_thread(request, flow_id)
    config = {"configurable": {"thread_id": thread_key}}

    try:
        payload = clarification_service.validate_and_answer(
            thread_key,
            clarification_id,
            body.selected_option_ids,
            body.free_text,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="clarification not found")
    except ValueError as exc:
        msg = str(exc)
        code = 409 if "already answered" in msg.lower() else 400
        raise HTTPException(status_code=code, detail=msg)

    async def event_stream():
        async for chunk in _stream_tokens(
            graph, Command(resume=payload), config, thread_id=thread_id
        ):
            yield {"event": chunk["event"], "data": json.dumps(chunk.get("data", {}))}
        async for ev in _after_stream_clarification_events(
            graph, config, client_thread_id=thread_id
        ):
            yield ev

    return EventSourceResponse(event_stream())

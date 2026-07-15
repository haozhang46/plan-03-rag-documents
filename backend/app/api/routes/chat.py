import json
import logging

from fastapi import APIRouter, HTTPException, Request
from langchain_core.messages import HumanMessage
from langgraph.types import Command
from pydantic import BaseModel
from sse_starlette.sse import EventSourceResponse

from app.agent.clarification import clarification_service
from app.agent.models.clarification import ClarificationOption
from app.auth.identity import get_request_identity
from app.auth.tenant import TenantDep
from app.audit.store import write_audit
from app.observability.langfuse import get_langfuse_client
from app.rag.authorize import authorize_rag_datasets
from app.rag.bindings_store import RagflowBindingsStore
from app.skills.resolve import resolve_skill_names, validate_skill_names
from app.config import get_settings

router = APIRouter(prefix="/v1")
logger = logging.getLogger(__name__)

_LOG_MAX = 8000


def _trunc(value, max_len: int = _LOG_MAX) -> str:
    if value is None:
        return ""
    s = value if isinstance(value, str) else str(value)
    if len(s) <= max_len:
        return s
    return f"{s[:max_len]}...[truncated {len(s) - max_len} chars]"


def _preview_messages(raw) -> list[dict]:
    """Best-effort serialize LangChain messages / dict inputs for logs."""
    if raw is None:
        return []
    messages = raw
    if isinstance(raw, dict):
        messages = raw.get("messages", raw)
    if not isinstance(messages, (list, tuple)):
        return [{"role": "raw", "content": _trunc(raw, 2000)}]
    out: list[dict] = []
    for m in messages:
        role = getattr(m, "type", None) or getattr(m, "role", None) or type(m).__name__
        content = getattr(m, "content", m)
        if isinstance(content, list):
            content = json.dumps(content, ensure_ascii=False, default=str)
        out.append({"role": str(role), "content": _trunc(content, 2000)})
    return out


class ChatRequest(BaseModel):
    flow_id: str = "default"
    thread_id: str
    message: str
    skill_names: list[str] | None = None
    document_ids: list[str] | None = None
    dataset_ids: list[str] | None = None
    use_web_search: bool | None = None


def _checkpoint_thread_id(flow_id: str, client_thread_id: str) -> str:
    return f"{flow_id}:{client_thread_id}"


def _bindings_store(request: Request) -> RagflowBindingsStore | None:
    return getattr(request.app.state, "ragflow_bindings_store", None)


def _build_config(
    request: Request,
    flow_id: str,
    client_thread_id: str,
    ragflow_client=None,
    access_token: str | None = None,
):
    configurable = {
        "thread_id": _checkpoint_thread_id(flow_id, client_thread_id),
    }
    if ragflow_client is not None:
        configurable["ragflow_client"] = ragflow_client
    if access_token:
        configurable["access_token"] = access_token
    return {"configurable": configurable}


def _build_input(req: ChatRequest, explicit_skill_names: list[str] | None):
    # Reset per-turn react guards so a prior finalize/fallback does not
    # short-circuit the next user message in the same thread.
    state_input: dict = {
        "messages": [HumanMessage(content=req.message)],
        "react_finalize_attempted": False,
        "react_iteration": 0,
    }
    if req.document_ids:
        state_input["document_ids"] = req.document_ids
    if req.dataset_ids:
        state_input["dataset_ids"] = req.dataset_ids
    if req.use_web_search is not None:
        state_input["use_web_search"] = req.use_web_search
    if explicit_skill_names is not None:
        state_input["explicit_skill_names"] = explicit_skill_names
    return state_input


def _resolve_graph(request: Request, flow_id: str):
    registry = request.app.state.graph_registry
    try:
        return registry.get(flow_id), registry.get_spec(flow_id)
    except KeyError:
        raise HTTPException(
            status_code=400,
            detail=f"unknown flow_id: {flow_id}",
        )


# Node names that represent graph-level execution steps (not sub-graph internals)
# For built-in flows these are the known names; Langflow-imported flows
# may use user-derived names — we emit node_start/node_end for all
# graph-level events that aren't LangGraph internals.
_NODE_SKIP_NAMES: frozenset[str] = frozenset({"LangGraph"})


async def _stream_tokens(graph, state_input, config, *, thread_id: str = ""):
    """Yield structured SSE events from LangGraph astream_events v2.

    ``state_input`` may be a normal state dict or ``Command(resume=...)``.
    """
    citations: list[str] | None = None
    total_input_tokens = 0
    total_output_tokens = 0
    model_name = ""

    async for event in graph.astream_events(state_input, config, version="v2"):
        kind = event["event"]
        event_name = event.get("name", "")

        # Emit node_start/node_end for any graph-level node execution
        # (except LangGraph internal events already handled separately)
        if kind == "on_chain_start" and event_name not in _NODE_SKIP_NAMES:
            yield {"event": "node_start", "data": {"node": event_name}}

        elif kind == "on_chain_end" and event_name not in _NODE_SKIP_NAMES:
            yield {"event": "node_end", "data": {"node": event_name}}
            # Fallback injects an AIMessage without going through the chat model,
            # so stream its content explicitly for the client.
            if event_name == "fallback":
                output = event["data"].get("output", {})
                for msg in (output.get("messages") or []) if isinstance(output, dict) else []:
                    content = getattr(msg, "content", None)
                    if (
                        content
                        and str(content).strip()
                        and getattr(msg, "type", None) == "ai"
                    ):
                        yield {"event": "message", "data": {"content": content}}

        if kind == "on_chat_model_start":
            raw_input = event["data"].get("input")
            logger.info(
                "agent.llm.input thread_id=%s model=%s messages=%s",
                thread_id,
                event_name,
                _preview_messages(raw_input),
            )

        if kind == "on_chat_model_stream":
            chunk = event["data"]["chunk"]
            reasoning = None
            if hasattr(chunk, "additional_kwargs"):
                reasoning = chunk.additional_kwargs.get("reasoning_content")
            if reasoning:
                yield {"event": "thinking", "data": {"content": reasoning}}
            if chunk.content:
                yield {"event": "message", "data": {"content": chunk.content}}

        elif kind == "on_chat_model_end":
            output = event["data"].get("output", {})
            usage = getattr(output, "usage_metadata", None) or {}
            input_tokens = usage.get("input_tokens", 0)
            output_tokens = usage.get("output_tokens", 0)
            if input_tokens or output_tokens:
                total_input_tokens += input_tokens
                total_output_tokens += output_tokens
            model_name = (
                getattr(output, "response_metadata", {}).get("model_name", "")
                or event.get("metadata", {}).get("ls_model_name", "")
            )
            content = getattr(output, "content", None)
            if content is None:
                content = _safe_serialize(output)
            reasoning = None
            if hasattr(output, "additional_kwargs"):
                reasoning = output.additional_kwargs.get("reasoning_content")
            raw_tool_calls = getattr(output, "tool_calls", None) or []
            tool_call_names = [
                tc.get("name", "") if isinstance(tc, dict) else getattr(tc, "name", "")
                for tc in raw_tool_calls
            ]
            logger.info(
                "agent.llm.output thread_id=%s model=%s content=%s "
                "reasoning=%s tool_calls=%s tool_call_names=%s "
                "input_tokens=%s output_tokens=%s",
                thread_id,
                model_name or event_name,
                _trunc(content),
                _trunc(reasoning) if reasoning else "",
                len(tool_call_names),
                tool_call_names,
                input_tokens,
                output_tokens,
            )

        elif kind == "on_tool_start":
            tool_name = event.get("name", "unknown")
            tool_input = event["data"].get("input", {})
            call_id = event.get("run_id", "")
            logger.info(
                "agent.tool.input thread_id=%s tool=%s call_id=%s input=%s",
                thread_id,
                tool_name,
                call_id,
                _trunc(_safe_serialize(tool_input)),
            )
            yield {
                "event": "tool_start",
                "data": {
                    "call_id": call_id,
                    "name": tool_name,
                    "input": _safe_serialize(tool_input),
                },
            }

        elif kind == "on_tool_end":
            tool_name = event.get("name", "unknown")
            tool_output = event["data"].get("output", "")
            call_id = event.get("run_id", "")
            logger.info(
                "agent.tool.output thread_id=%s tool=%s call_id=%s output=%s",
                thread_id,
                tool_name,
                call_id,
                _trunc(_safe_serialize(tool_output)),
            )
            yield {
                "event": "tool_end",
                "data": {
                    "call_id": call_id,
                    "name": tool_name,
                    "output": _safe_serialize(tool_output),
                },
            }

        elif kind == "on_chain_end" and event["name"] == "LangGraph":
            output = event["data"].get("output", {})
            if isinstance(output, dict):
                citations = output.get("citations")

        elif kind == "on_chain_start" and event.get("name") == "web_summarize":
            yield {
                "event": "summarize_start",
                "data": {"type": "web_search"},
            }

        elif kind == "on_chain_end" and event.get("name") == "web_summarize":
            output = event["data"].get("output", {})
            summary = ""
            if isinstance(output, dict):
                summary = output.get("web_summary", "")
            yield {
                "event": "summarize_end",
                "data": {"type": "web_search", "summary": summary},
            }

    if citations:
        yield {"event": "message", "data": {"citations": citations}}
    if total_input_tokens or total_output_tokens:
        yield {
            "event": "usage",
            "data": {
                "input_tokens": total_input_tokens,
                "output_tokens": total_output_tokens,
                "model": model_name,
            },
        }


def _safe_serialize(obj):
    """Coerce tool input/output to a JSON-safe dict or string."""
    if obj is None:
        return None
    try:
        if isinstance(obj, (dict, list)):
            return obj
        s = str(obj)
        if len(s) > 4000:
            s = s[:4000] + "...[truncated]"
        return s
    except Exception:
        return "[unserializable]"


def _clarification_interrupt_value(state) -> dict | None:
    """Return first interrupt value if it looks like a clarification payload."""
    interrupts = getattr(state, "interrupts", None) or ()
    if not interrupts:
        return None
    value = getattr(interrupts[0], "value", None)
    if not isinstance(value, dict) or "clarification_id" not in value:
        return None
    return value


def _cancelled_clarification_resume(clarification_id: str) -> dict:
    return {
        "clarification_id": clarification_id,
        "cancelled": True,
        "selected_option_ids": [],
        "selected_labels": [],
        "free_text": "",
    }


async def _drain_clarification_interrupt(graph, config, clarification_id: str) -> None:
    """Best-effort Command(resume=cancelled); never re-raise."""
    try:
        await graph.ainvoke(
            Command(resume=_cancelled_clarification_resume(clarification_id)),
            config,
        )
    except Exception:
        logger.exception(
            "clarification.drain_failed thread_key=%s clarification_id=%s",
            config.get("configurable", {}).get("thread_id"),
            clarification_id,
        )


def _sync_pending_from_interrupt(
    state,
    *,
    thread_key: str,
    expected_clarification_id: str | None = None,
) -> dict | None:
    """Ensure ClarificationService pending matches a clarification interrupt.

    Creates pending from interrupt fields when the in-memory record is missing
    (e.g. after process restart). Returns the interrupt value dict on success,
    or None when there is no usable matching interrupt / on pending mismatch.
    """
    value = _clarification_interrupt_value(state)
    if value is None:
        return None

    clarification_id = value["clarification_id"]
    if (
        expected_clarification_id is not None
        and clarification_id != expected_clarification_id
    ):
        return None

    question = value.get("question")
    options = value.get("options")
    if not isinstance(question, str) or not isinstance(options, list):
        return None

    pending = clarification_service.get_pending(thread_key)
    if pending is None:
        if clarification_service.get(thread_key, clarification_id) is not None:
            # Record exists but is not pending (answered/cancelled) — do not recreate.
            return None
        try:
            parsed_options = [ClarificationOption.model_validate(o) for o in options]
        except Exception:
            logger.exception(
                "clarification.malformed_options thread_key=%s clarification_id=%s",
                thread_key,
                clarification_id,
            )
            return None
        try:
            clarification_service.create_pending(
                thread_key,
                clarification_id,
                question,
                parsed_options,
                value.get("allow_multiple", False),
                value.get("allow_free_text", True),
            )
        except ValueError:
            logger.warning(
                "clarification.rehydrate_failed thread_key=%s clarification_id=%s",
                thread_key,
                clarification_id,
            )
            return None
    elif pending.clarification_id != clarification_id:
        logger.warning(
            "clarification.pending_mismatch thread_key=%s pending_id=%s interrupt_id=%s",
            thread_key,
            pending.clarification_id,
            clarification_id,
        )
        # Do not emit SSE keyed on interrupt id — answer API uses service pending.
        return None

    return value


def _pending_clarification_sse(
    state, *, client_thread_id: str, thread_key: str
) -> list[dict]:
    value = _sync_pending_from_interrupt(state, thread_key=thread_key)
    if value is None:
        return []

    return [
        {
            "event": "clarification",
            "data": {
                "clarification_id": value["clarification_id"],
                "thread_id": client_thread_id,
                "question": value["question"],
                "options": value["options"],
                "allow_multiple": value.get("allow_multiple", False),
                "allow_free_text": value.get("allow_free_text", True),
                "status": "pending",
            },
        }
    ]


async def _cancel_pending_clarification(graph, config) -> None:
    """Cancel any pending clarification and drain the graph interrupt.

    After process restart, in-memory pending may be gone while the checkpointer
    still holds a clarification interrupt — drain that orphan best-effort.
    """
    thread_key = config["configurable"]["thread_id"]
    pending = clarification_service.get_pending(thread_key)
    if pending is not None:
        clarification_service.cancel_pending(thread_key)
        await _drain_clarification_interrupt(graph, config, pending.clarification_id)
        return

    try:
        state = await graph.aget_state(config)
    except Exception:
        logger.exception(
            "clarification.orphan_state_failed thread_key=%s", thread_key
        )
        return
    value = _clarification_interrupt_value(state)
    if value is None:
        return
    await _drain_clarification_interrupt(graph, config, value["clarification_id"])


async def _after_stream_clarification_events(
    graph, config, *, client_thread_id: str
):
    """Yield clarification SSE (if any) then done with awaiting_clarification.

    Shared by chat and (Task 4) resume paths.
    """
    state = await graph.aget_state(config)
    thread_key = config["configurable"]["thread_id"]
    clar_events = _pending_clarification_sse(
        state, client_thread_id=client_thread_id, thread_key=thread_key
    )
    for ev in clar_events:
        yield {"event": ev["event"], "data": json.dumps(ev["data"])}
    yield {
        "event": "done",
        "data": json.dumps({"awaiting_clarification": bool(clar_events)}),
    }


def _langfuse_url(trace_id: str) -> str:
    settings = get_settings()
    host = (settings.langfuse_host or "https://cloud.langfuse.com").rstrip("/")
    return f"{host}/trace/{trace_id}"


@router.post("/chat")
async def chat(
    req: ChatRequest, request: Request, tenant_id: TenantDep
) -> EventSourceResponse:
    graph, flow_spec = _resolve_graph(request, req.flow_id)

    explicit_skill_names = resolve_skill_names(
        req.skill_names, flow_spec.default_skill_names
    )
    if explicit_skill_names is not None:
        try:
            validate_skill_names(explicit_skill_names)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    identity = get_request_identity(request)
    ragflow_client = None
    store = _bindings_store(request)
    resolved_dataset_ids: list[str] | None = None
    if store is not None:
        resolved_dataset_ids, ragflow_client = await authorize_rag_datasets(
            request,
            flow_id=req.flow_id,
            dataset_ids=req.dataset_ids,
            identity=identity,
            store=store,
        )
        if resolved_dataset_ids is not None:
            req = req.model_copy(update={"dataset_ids": resolved_dataset_ids})

    auth_header = request.headers.get("Authorization", "")
    access_token = auth_header[7:].strip() if auth_header.startswith("Bearer ") else None

    config = _build_config(
        request, req.flow_id, req.thread_id, ragflow_client=ragflow_client, access_token=access_token
    )
    state_input = _build_input(req, explicit_skill_names)

    await _cancel_pending_clarification(graph, config)

    audit_details = {
        "message_length": len(req.message),
        "flow_id": req.flow_id,
    }
    if resolved_dataset_ids:
        audit_details["dataset_ids"] = resolved_dataset_ids

    await write_audit(
        request,
        action="chat",
        resource_type="thread",
        resource_id=req.thread_id,
        details=audit_details,
    )

    logger.info(
        "chat.request thread_id=%s flow_id=%s message=%s skill_names=%s "
        "document_ids=%s dataset_ids=%s use_web_search=%s",
        req.thread_id,
        req.flow_id,
        _trunc(req.message),
        explicit_skill_names,
        req.document_ids,
        req.dataset_ids,
        req.use_web_search,
    )

    async def event_stream():
        client = get_langfuse_client()
        trace_id = ""
        if client:
            trace_id = client.create_trace_id()

        # Emit trace event first so frontend has the trace ID immediately
        if trace_id:
            yield {
                "event": "trace",
                "data": json.dumps({
                    "trace_id": trace_id,
                    "langfuse_url": _langfuse_url(trace_id),
                }),
            }

        full_content = ""
        if client:
            trace_name = f"chat:{req.flow_id}:{req.thread_id}"
            with client.start_as_current_observation(
                name=trace_name,
                trace_id=trace_id,
            ) as span:
                async for chunk in _stream_tokens(
                    graph, state_input, config, thread_id=req.thread_id
                ):
                    evt = chunk.get("event", "message")
                    data = chunk.get("data", chunk)
                    if isinstance(data, dict) and "content" in data:
                        full_content += data.get("content", "")
                    yield {"event": evt, "data": json.dumps(data)}
                span.update(output=full_content)
        else:
            async for chunk in _stream_tokens(
                graph, state_input, config, thread_id=req.thread_id
            ):
                evt = chunk.get("event", "message")
                data = chunk.get("data", chunk)
                if isinstance(data, dict) and "content" in data:
                    full_content += data.get("content", "")
                yield {"event": evt, "data": json.dumps(data)}

        logger.info(
            "chat.response thread_id=%s flow_id=%s content=%s",
            req.thread_id,
            req.flow_id,
            _trunc(full_content),
        )

        async for ev in _after_stream_clarification_events(
            graph, config, client_thread_id=req.thread_id
        ):
            yield ev

    return EventSourceResponse(event_stream())

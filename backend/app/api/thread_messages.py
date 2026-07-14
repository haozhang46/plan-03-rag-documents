"""Convert LangGraph checkpoint messages into frontend ChatMessage shapes."""

from __future__ import annotations

from typing import Any

from app.agent.graphs.react_agent import _FINALIZE_NUDGE


def _content_str(msg: Any) -> str:
    content = getattr(msg, "content", "")
    if isinstance(content, str):
        return content
    if content is None:
        return ""
    return str(content)


def _msg_type(msg: Any) -> str:
    return getattr(msg, "type", None) or ""


def _reasoning(msg: Any) -> str:
    kwargs = getattr(msg, "additional_kwargs", None) or {}
    return kwargs.get("reasoning_content") or ""


def _ensure_assistant(current: dict | None) -> dict:
    if current is None or current.get("role") != "assistant":
        return {
            "role": "assistant",
            "content": "",
            "thinking": "",
            "toolRuns": [],
        }
    return current


def _upsert_tool_start(runs: list[dict], call_id: str, name: str) -> None:
    for run in runs:
        if run.get("callId") == call_id:
            run["name"] = name or run.get("name") or "tool"
            run["status"] = "running"
            return
    runs.append(
        {
            "callId": call_id,
            "name": name or "tool",
            "status": "running",
        }
    )


def _apply_tool_end(runs: list[dict], call_id: str, name: str, output: str) -> None:
    for run in runs:
        if call_id and run.get("callId") == call_id:
            run["status"] = "done"
            run["output"] = output
            if name:
                run["name"] = name
            return
    runs.append(
        {
            "callId": call_id or name or "tool",
            "name": name or "tool",
            "status": "done",
            "output": output,
        }
    )


def _is_empty_assistant(msg: dict) -> bool:
    if msg.get("role") != "assistant":
        return False
    has_content = bool((msg.get("content") or "").strip())
    has_thinking = bool((msg.get("thinking") or "").strip())
    has_tools = bool(msg.get("toolRuns"))
    return not has_content and not has_thinking and not has_tools


def _clean(msg: dict) -> dict:
    out = {"role": msg["role"], "content": msg.get("content") or ""}
    thinking = (msg.get("thinking") or "").strip()
    if thinking:
        out["thinking"] = thinking
    tool_runs = msg.get("toolRuns") or []
    if tool_runs:
        out["toolRuns"] = tool_runs
    return out


def checkpoint_messages_to_ui(messages: list) -> list[dict]:
    """Fold checkpoint BaseMessages into user/assistant bubbles for the chat UI."""
    out: list[dict] = []
    current: dict | None = None

    def flush() -> None:
        nonlocal current
        if current is None:
            return
        if not _is_empty_assistant(current):
            out.append(_clean(current))
        current = None

    for msg in messages:
        mtype = _msg_type(msg)

        if mtype == "human":
            flush()
            content = _content_str(msg)
            if content.strip() == _FINALIZE_NUDGE.strip():
                continue
            out.append({"role": "user", "content": content})
            continue

        if mtype == "ai":
            current = _ensure_assistant(current)
            thinking = _reasoning(msg)
            content = _content_str(msg)
            if thinking:
                current["thinking"] = (current.get("thinking") or "") + thinking
            if content.strip():
                prev = current.get("content") or ""
                if prev.strip():
                    current["content"] = prev.rstrip() + "\n\n" + content.lstrip()
                else:
                    current["content"] = content
            for tc in getattr(msg, "tool_calls", None) or []:
                if isinstance(tc, dict):
                    call_id = tc.get("id") or ""
                    name = tc.get("name") or "tool"
                else:
                    call_id = getattr(tc, "id", "") or ""
                    name = getattr(tc, "name", "") or "tool"
                _upsert_tool_start(current.setdefault("toolRuns", []), call_id, name)
            continue

        if mtype == "tool":
            current = _ensure_assistant(current)
            call_id = getattr(msg, "tool_call_id", "") or ""
            name = getattr(msg, "name", "") or "tool"
            _apply_tool_end(
                current.setdefault("toolRuns", []),
                call_id,
                name,
                _content_str(msg),
            )
            continue

        # Skip system / unknown types

    flush()
    return out

import json
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.types import interrupt

from app.agent.clarification import clarification_service
from app.agent.models.clarification import ClarificationOption


@tool
def ask_question(
    question: str,
    options: list[dict],
    allow_multiple: bool = False,
    allow_free_text: bool = True,
    *,
    tool_call_id: Annotated[str, InjectedToolCallId],
    config: RunnableConfig,
) -> str:
    """Ask the user a structured clarifying question and WAIT for their answer.
    Use when the request is ambiguous or a high-stakes choice is needed
    (e.g. whether to run web_search, which entity/date/range). Prefer 2–5 clear options.
    Do not call other tools in the same turn after calling this."""
    parsed = [ClarificationOption.model_validate(o) for o in options]
    if not parsed:
        return "Error: at least one option is required."
    thread_key = config["configurable"]["thread_id"]
    try:
        clarification_service.create_pending(
            thread_key,
            tool_call_id,
            question,
            parsed,
            allow_multiple,
            allow_free_text,
        )
    except ValueError as exc:
        return f"Error: {exc}"
    payload = {
        "clarification_id": tool_call_id,
        "thread_id": thread_key,
        "question": question,
        "options": [o.model_dump() for o in parsed],
        "allow_multiple": allow_multiple,
        "allow_free_text": allow_free_text,
    }
    answer = interrupt(payload)
    return json.dumps(answer, ensure_ascii=False)

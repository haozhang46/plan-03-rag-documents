from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage

from app.agent.graphs.react_agent import _FINALIZE_NUDGE
from app.api.thread_messages import checkpoint_messages_to_ui


def test_maps_user_and_assistant_content():
    msgs = [
        HumanMessage(content="hi"),
        AIMessage(content="hello"),
    ]
    assert checkpoint_messages_to_ui(msgs) == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "hello"},
    ]


def test_maps_reasoning_to_thinking():
    msgs = [
        HumanMessage(content="天气"),
        AIMessage(
            content="晴天",
            additional_kwargs={"reasoning_content": "先搜索再回答"},
        ),
    ]
    out = checkpoint_messages_to_ui(msgs)
    assert out[1]["thinking"] == "先搜索再回答"
    assert out[1]["content"] == "晴天"


def test_folds_tool_calls_into_tool_runs():
    msgs = [
        HumanMessage(content="search"),
        AIMessage(
            content="让我查一下",
            additional_kwargs={"reasoning_content": "need search"},
            tool_calls=[
                {
                    "name": "web_search",
                    "args": {"query": "gz"},
                    "id": "call-1",
                    "type": "tool_call",
                }
            ],
        ),
        ToolMessage(content="weather: 28C", tool_call_id="call-1", name="web_search"),
        AIMessage(content="广州今天 28°C"),
    ]
    out = checkpoint_messages_to_ui(msgs)
    assert len(out) == 2
    assert out[0]["role"] == "user"
    assistant = out[1]
    assert "让我查一下" in assistant["content"]
    assert "广州今天 28°C" in assistant["content"]
    assert assistant["thinking"] == "need search"
    assert len(assistant["toolRuns"]) == 1
    assert assistant["toolRuns"][0]["callId"] == "call-1"
    assert assistant["toolRuns"][0]["name"] == "web_search"
    assert assistant["toolRuns"][0]["status"] == "done"
    assert "28C" in assistant["toolRuns"][0]["output"]


def test_skips_finalize_nudge_and_system():
    msgs = [
        SystemMessage(content="system"),
        HumanMessage(content="hi"),
        AIMessage(content=""),
        HumanMessage(content=_FINALIZE_NUDGE),
        AIMessage(content="最终答案"),
    ]
    out = checkpoint_messages_to_ui(msgs)
    assert out == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "最终答案"},
    ]


def test_skips_empty_intermediate_assistant_without_tools():
    msgs = [
        HumanMessage(content="hi"),
        AIMessage(content="", additional_kwargs={"reasoning_content": ""}),
        AIMessage(content="ok"),
    ]
    out = checkpoint_messages_to_ui(msgs)
    assert out == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "ok"},
    ]

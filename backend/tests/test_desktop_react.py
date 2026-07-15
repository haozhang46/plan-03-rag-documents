import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent.graphs.react_agent import _should_continue, build_react_graph
from app.agent.tools.desktop.executor_client import ExecutorError, call_executor


def test_call_executor_success(monkeypatch):
    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": True, "output": "hello"}

    monkeypatch.setattr(
        "app.agent.tools.desktop.executor_client.httpx.post",
        lambda *a, **k: Resp(),
    )
    assert call_executor("read_file", {"path": "a.txt"}) == "hello"


def test_call_executor_error(monkeypatch):
    class Resp:
        def raise_for_status(self):
            return None

        def json(self):
            return {"ok": False, "error": "denied"}

    monkeypatch.setattr(
        "app.agent.tools.desktop.executor_client.httpx.post",
        lambda *a, **k: Resp(),
    )
    with pytest.raises(ExecutorError, match="denied"):
        call_executor("read_file", {"path": "a.txt"})


def test_should_continue_stops_without_tool_calls():
    state = {"messages": [AIMessage(content="done")], "react_iteration": 0}
    assert _should_continue(state) == "__end__"


def test_should_continue_routes_empty_to_finalize():
    ai = AIMessage(content="")
    state = {"messages": [HumanMessage(content="hi"), ai], "react_iteration": 0}
    assert _should_continue(state) == "finalize"


def test_should_continue_routes_empty_to_fallback_after_finalize():
    ai = AIMessage(content="")
    state = {
        "messages": [ai],
        "react_iteration": 0,
        "react_finalize_attempted": True,
    }
    assert _should_continue(state) == "fallback"


def test_should_continue_routes_to_tools():
    ai = AIMessage(content="", tool_calls=[{"name": "git_status", "args": {}, "id": "1"}])
    state = {"messages": [HumanMessage(content="hi"), ai], "react_iteration": 0}
    assert _should_continue(state) == "tools"


def test_finalize_nudge_sets_flag():
    from app.agent.graphs.react_agent import _finalize_nudge

    out = _finalize_nudge({"messages": []})
    assert out["react_finalize_attempted"] is True
    assert len(out["messages"]) == 1
    assert "final answer" in out["messages"][0].content.lower()


def test_fallback_reply_message():
    from app.agent.graphs.react_agent import _FALLBACK_REPLY, _fallback_reply

    out = _fallback_reply({"messages": []})
    assert out["messages"][0].content == _FALLBACK_REPLY


def test_should_continue_respects_max_iterations(monkeypatch):
    monkeypatch.setenv("REACT_MAX_ITERATIONS", "2")
    from app.config import get_settings

    get_settings.cache_clear()
    ai = AIMessage(content="", tool_calls=[{"name": "git_status", "args": {}, "id": "1"}])
    state = {"messages": [ai], "react_iteration": 2}
    assert _should_continue(state) == "__end__"
    get_settings.cache_clear()


def test_should_continue_routes_tool_loop_to_finalize(monkeypatch):
    monkeypatch.setenv("REACT_MAX_TOOL_LOOPS", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    msgs = [
        HumanMessage(content="广州天气"),
        AIMessage(
            content="searching",
            tool_calls=[{"name": "web_search", "args": {"query": "a"}, "id": "1"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "b"}, "id": "2"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "c"}, "id": "3"}],
        ),
    ]
    state = {"messages": msgs, "react_iteration": 2}
    assert _should_continue(state) == "finalize"
    get_settings.cache_clear()


def test_tool_loop_ignores_prior_turn_and_parallel_calls(monkeypatch):
    """Parallel web_search in one AIMessage + prior-turn searches must not END the turn."""
    monkeypatch.setenv("REACT_MAX_TOOL_LOOPS", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    msgs = [
        HumanMessage(content="今天天气"),
        AIMessage(
            content="searching today",
            tool_calls=[{"name": "web_search", "args": {"query": "a"}, "id": "1"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "b"}, "id": "2"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "c"}, "id": "3"}],
        ),
        AIMessage(content="sorry no data"),
        HumanMessage(content="明后天天气"),
        AIMessage(
            content="searching tomorrow",
            tool_calls=[
                {"name": "web_search", "args": {"query": "明天"}, "id": "4"},
                {"name": "web_search", "args": {"query": "后天"}, "id": "5"},
            ],
        ),
    ]
    state = {
        "messages": msgs,
        "react_iteration": 0,
        "react_finalize_attempted": True,  # leftover from prior turn
    }
    assert _should_continue(state) == "tools"
    get_settings.cache_clear()


def test_should_continue_routes_tool_loop_to_fallback_after_finalize(monkeypatch):
    monkeypatch.setenv("REACT_MAX_TOOL_LOOPS", "3")
    from app.config import get_settings

    get_settings.cache_clear()
    msgs = [
        HumanMessage(content="广州天气"),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "a"}, "id": "1"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "b"}, "id": "2"}],
        ),
        AIMessage(
            content="",
            tool_calls=[{"name": "web_search", "args": {"query": "c"}, "id": "3"}],
        ),
    ]
    state = {
        "messages": msgs,
        "react_iteration": 2,
        "react_finalize_attempted": True,
    }
    assert _should_continue(state) == "fallback"
    get_settings.cache_clear()


def test_finalize_nudge_cancels_pending_tool_calls():
    from langchain_core.messages import ToolMessage

    from app.agent.graphs.react_agent import _finalize_nudge

    ai = AIMessage(
        content="looking up",
        tool_calls=[{"name": "web_search", "args": {"query": "gz"}, "id": "tc-1"}],
    )
    out = _finalize_nudge({"messages": [ai]})
    assert out["react_finalize_attempted"] is True
    assert isinstance(out["messages"][0], ToolMessage)
    assert out["messages"][0].tool_call_id == "tc-1"
    assert "final answer" in out["messages"][1].content.lower()


def test_build_react_graph_compiles():
    graph = build_react_graph()
    assert graph is not None


def test_message_chunk_text_string():
    from app.desktop.app import _message_chunk_text

    class Chunk:
        content = "hello"

    assert _message_chunk_text(Chunk()) == "hello"


def test_message_chunk_text_blocks():
    from app.desktop.app import _message_chunk_text

    class Chunk:
        content = [{"type": "text", "text": "hi"}]

    assert _message_chunk_text(Chunk()) == "hi"

import pytest
from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.clarification import clarification_service
from app.agent.graphs.react_agent import build_react_graph
from app.agent.tools.ask_question import ask_question


def test_ask_question_in_general_tools():
    from app.agent.tools.general import build_general_tools

    names = {t.name for t in build_general_tools()}
    assert "ask_question" in names


@pytest.mark.asyncio
async def test_interrupt_registers_pending(monkeypatch):
    clarification_service._reset_for_tests()
    thread_key = "default:test-ask"
    config = {"configurable": {"thread_id": thread_key}}
    call_count = {"n": 0}

    class FakeLLM:
        def bind_tools(self, tools):
            return self

        async def astream(self, messages):
            from langchain_core.messages import AIMessage

            call_count["n"] += 1
            if call_count["n"] == 1:
                yield AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "ask_question",
                            "id": "call_q1",
                            "args": {
                                "question": "联网吗？",
                                "options": [
                                    {"id": "yes", "label": "要"},
                                    {"id": "no", "label": "不要"},
                                ],
                                "allow_multiple": False,
                                "allow_free_text": True,
                            },
                        }
                    ],
                )
            else:
                yield AIMessage(content="已联网查询")

    monkeypatch.setattr(
        "app.agent.graphs.react_agent.get_chat_model", lambda: FakeLLM()
    )
    monkeypatch.setattr(
        "app.agent.graphs.react_agent._executor_alive", lambda: False
    )

    graph = build_react_graph(checkpointer=MemorySaver())
    await graph.ainvoke({"messages": [HumanMessage(content="查股价")]}, config)

    state = graph.get_state(config)
    interrupts = getattr(state, "interrupts", None) or ()
    assert interrupts, "expected LangGraph interrupt on state after ask_question"
    pending = clarification_service.get_pending(thread_key)
    assert pending is not None
    assert pending.clarification_id == "call_q1"

    answer = clarification_service.validate_and_answer(
        thread_key, "call_q1", ["yes"], None
    )
    out = await graph.ainvoke(Command(resume=answer), config)
    texts = [m.content for m in out["messages"] if getattr(m, "type", "") == "ai"]
    assert any("已联网" in str(t) for t in texts)

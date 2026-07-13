from langchain_core.messages import AIMessage

from app.agent.routing import route_after_chat, route_after_chat_supervisor


def test_route_after_chat_ends_when_no_question():
    state = {
        "messages": [AIMessage(content="今天广州气温34°C，晴天。")],
        "chat_loop_count": 0,
    }
    assert route_after_chat(state) == "__end__"


def test_route_after_chat_supervisor_ends_when_no_question():
    state = {
        "messages": [AIMessage(content="今天广州气温34°C，晴天。")],
        "chat_loop_count": 0,
    }
    assert route_after_chat_supervisor(state) == "__end__"


def test_route_after_chat_loops_to_prepare_on_question_mark():
    state = {
        "messages": [AIMessage(content="查到了，还需要我帮你做什么吗？")],
        "chat_loop_count": 0,
    }
    assert route_after_chat(state) == "prepare"


def test_route_after_chat_supervisor_loops_to_route_on_question_mark():
    state = {
        "messages": [AIMessage(content="查到了，还需要我帮你做什么吗？")],
        "chat_loop_count": 0,
    }
    assert route_after_chat_supervisor(state) == "route"


def test_route_after_chat_handles_latin_question_mark():
    state = {
        "messages": [AIMessage(content="Got it. Anything else?")],
        "chat_loop_count": 1,
    }
    assert route_after_chat(state) == "prepare"


def test_route_after_chat_stops_at_loop_limit():
    state = {
        "messages": [AIMessage(content="还需要我帮忙吗？")],
        "chat_loop_count": 3,
    }
    assert route_after_chat(state) == "__end__"


def test_route_after_chat_supervisor_stops_at_loop_limit():
    state = {
        "messages": [AIMessage(content="还需要我帮忙吗？")],
        "chat_loop_count": 3,
    }
    assert route_after_chat_supervisor(state) == "__end__"


def test_route_after_chat_skips_non_ai_messages():
    state = {
        "messages": [AIMessage(content="正常回答。"), AIMessage(content="还需要我帮忙吗？")],
        "chat_loop_count": 0,
    }
    # Should check the LAST AI message
    assert route_after_chat(state) == "prepare"


def test_route_after_chat_empty_ai_content_ends():
    state = {
        "messages": [AIMessage(content="")],
        "chat_loop_count": 0,
    }
    assert route_after_chat(state) == "__end__"


def test_route_after_chat_no_messages_ends():
    state = {
        "messages": [],
        "chat_loop_count": 0,
    }
    assert route_after_chat(state) == "__end__"

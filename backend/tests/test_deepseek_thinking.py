from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.llm.deepseek import ThinkingChatDeepSeek


def test_thinking_chat_deepseek_injects_reasoning_for_tool_calls():
    model = ThinkingChatDeepSeek(
        model="deepseek-v4-flash",
        api_key="test-key",
        api_base="https://api.deepseek.com/v1",
    )
    messages = [
        HumanMessage(content="weather?"),
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "get_weather",
                    "args": {"location": "Hangzhou"},
                    "id": "call_1",
                    "type": "tool_call",
                }
            ],
            additional_kwargs={"reasoning_content": "need weather tool"},
        ),
        ToolMessage(content="Cloudy", tool_call_id="call_1"),
    ]

    payload = model._get_request_payload(messages)
    assistant = next(m for m in payload["messages"] if m.get("role") == "assistant")
    assert assistant["reasoning_content"] == "need weather tool"
    assert assistant.get("tool_calls")

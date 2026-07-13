from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, SystemMessage

from app.agent.nodes.summarize import SUMMARY_PREFIX, summary_already_in_messages
from app.agent.state import AgentState
from app.llm.factory import get_chat_model

_CHAT_PROMPT = """You are a helpful AI assistant. Answer the user's question based on the available context.

When you see <web_summary> in the conversation, use that pre-summarized web search information directly — it has already been distilled from raw results. When you see <web_results> instead (raw search data), summarize those results into a clear, natural answer. Do NOT repeat raw URLs — synthesize the information into normal sentences. If the results include weather, news, or facts, present them in a readable format."""

_WEB_SUMMARY_PREFIX = "<web_summary>"


async def chat_node(state: AgentState, llm: BaseChatModel | None = None) -> AgentState:
    model = llm or get_chat_model()
    messages = list(state["messages"])
    web_summary = state.get("web_summary")
    # Prepend a brief instruction when web results/summary are present
    if web_summary:
        messages = [
            SystemMessage(content=_CHAT_PROMPT),
            SystemMessage(content=f"{_WEB_SUMMARY_PREFIX}\n{web_summary}\n</web_summary>"),
            *messages,
        ]
    else:
        has_web_results = any(
            isinstance(m, SystemMessage) and "<web_results>" in (m.content or "")
            for m in messages
        )
        if has_web_results:
            messages = [SystemMessage(content=_CHAT_PROMPT), *messages]
    summary = state.get("summary")
    if summary and not summary_already_in_messages(messages):
        messages = [
            SystemMessage(content=f"{SUMMARY_PREFIX}\n{summary}"),
            *messages,
        ]
    full: AIMessage | None = None
    async for chunk in model.astream(messages):
        full = chunk if full is None else full + chunk
    result: dict = {"messages": [full]} if full else {}
    # Increment loop counter so route_after_chat can prevent infinite loops
    result["chat_loop_count"] = state.get("chat_loop_count", 0) + 1
    # Reset web search flags after each turn so the next message gets fresh
    # intent classification instead of re-triggering the web search path.
    if state.get("use_web_search") is not None:
        result["use_web_search"] = False
    if state.get("rag_completed") is not None:
        result["rag_completed"] = False
    return result

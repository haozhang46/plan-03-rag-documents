from langgraph.graph import END

from langchain_core.messages import AIMessage, HumanMessage

from app.agent.models.router import NextAgent
from app.agent.nodes.summarize import needs_summarize
from app.agent.state import AgentState
from app.config import get_settings

_CODE_KEYWORDS = (
    "python",
    "run code",
    "calculate",
    "计算",
    "代码",
)


_DOC_KEYWORDS = (
    "document",
    "file",
    "upload",
    "pdf",
    "attachment",
    "cite",
    "source",
    "according to",
    "文档",
    "文件",
    "上传",
    "引用",
)


def _last_human_content(state: AgentState) -> str:
    for msg in reversed(state["messages"]):
        if isinstance(msg, HumanMessage):
            return msg.content
    return ""


def heuristic_next_agent(state: AgentState) -> NextAgent:
    if state.get("rag_completed") or state.get("citations"):
        return "chat"
    if state.get("code_completed"):
        return "chat"
    text = _last_human_content(state).lower()
    if any(k in text for k in _CODE_KEYWORDS):
        return "code"
    # Route to rag when web search is needed, so rag → web path triggers
    if get_settings().web_search_enabled and state.get("use_web_search"):
        return "rag"
    ids = state.get("document_ids") or []
    dataset_ids = state.get("dataset_ids") or []
    if not ids and not dataset_ids:
        return "chat"
    if any(k in text for k in _DOC_KEYWORDS):
        return "rag"
    return "chat"


def route_after_prepare(state: AgentState) -> str:
    if needs_summarize(state):
        return "summarize"
    if get_settings().supervisor_mode == "llm":
        return "route"
    return "rag"


def route_after_rag(state: AgentState) -> str:
    if get_settings().web_search_enabled and state.get("use_web_search"):
        return "web"
    return "chat"


def route_after_rag_supervisor(state: AgentState) -> str:
    """Like route_after_rag but returns 'route' instead of 'chat' for supervisor graph."""
    if get_settings().web_search_enabled and state.get("use_web_search"):
        return "web"
    return "route"


def route_after_planner(state: AgentState) -> NextAgent:
    explicit = state.get("next_agent")
    if explicit in ("rag", "chat", "code"):
        # When web search is needed but not yet done, force rag → web path
        # instead of going directly to chat.
        if (
            explicit == "chat"
            and get_settings().web_search_enabled
            and state.get("use_web_search")
            and not state.get("rag_completed")
        ):
            return "rag"
        return explicit
    return heuristic_next_agent(state)


def route_after_chat(state: AgentState) -> str:
    """After chat, check if the LLM asked a follow-up question.

    Returns "prepare" (linear mode) when the AI response ends with "?" or "？"
    and the loop limit hasn't been reached. Returns "END" otherwise.
    """
    loop_count = state.get("chat_loop_count", 0)
    if loop_count >= 3:
        return END
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, AIMessage) and msg.content:
            text = msg.content.strip()
            if text.endswith(("?", "？")):
                return "prepare"
            break
    return END


def route_after_chat_supervisor(state: AgentState) -> str:
    """After chat in supervisor mode — routes to "route" node for re-planning.

    Returns "route" when the AI response ends with "?" or "？" and the
    loop limit hasn't been reached. Returns "END" otherwise.
    """
    loop_count = state.get("chat_loop_count", 0)
    if loop_count >= 3:
        return END
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, AIMessage) and msg.content:
            text = msg.content.strip()
            if text.endswith(("?", "？")):
                return "route"
            break
    return END

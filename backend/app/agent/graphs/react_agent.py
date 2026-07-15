import socket
from typing import Literal

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.agent.state import AgentState
from app.agent.tools.desktop.tools import build_desktop_tools
from app.agent.tools.general import build_general_tools
from app.config import get_settings
from app.llm.factory import get_chat_model

_FINALIZE_NUDGE = (
    "Please provide your final answer to the user now based on the tool "
    "results already available. If the information is insufficient, clearly "
    "say that you could not find reliable results. Do not call any tools."
)
_FALLBACK_REPLY = "根据检索结果未能得到有效信息，请换个问法或稍后再试。"


def _executor_alive() -> bool:
    """Probe the executor port to check if it's running before registering tools."""
    settings = get_settings()
    url = settings.desktop_executor_url
    # Parse host:port from URL like http://127.0.0.1:17351
    hostport = url.rsplit("://", 1)[-1].rsplit("/", 1)[0]
    if ":" not in hostport:
        return False
    host, port_str = hostport.rsplit(":", 1)
    try:
        port = int(port_str)
        with socket.create_connection((host, port), timeout=2):
            return True
    except (OSError, ValueError):
        return False


def _current_turn_messages(messages: list) -> list:
    """Messages after the latest real user turn (excludes finalize nudges)."""
    start = 0
    for i, msg in enumerate(messages):
        if isinstance(msg, HumanMessage) and msg.content != _FINALIZE_NUDGE:
            start = i + 1
    return messages[start:]


def _detect_tool_loop(state: AgentState) -> bool:
    """Detect consecutive same-tool *rounds* within the current user turn.

    Counts each AIMessage with tool_calls as one round (parallel calls in the
    same message count once). Prior turns are ignored so follow-ups can search.
    """
    messages = _current_turn_messages(state["messages"])
    max_loops = get_settings().react_max_tool_loops

    recent_tools: list[str] = []
    for msg in reversed(messages):
        if isinstance(msg, AIMessage) and msg.tool_calls:
            names = [
                tc.get("name", "") if isinstance(tc, dict) else getattr(tc, "name", "")
                for tc in msg.tool_calls
            ]
            # One AIMessage = one round; mixed tools break the same-tool streak.
            recent_tools.append(names[0] if len(set(names)) == 1 else "__mixed__")
            if len(recent_tools) >= max_loops:
                break

    if len(recent_tools) < max_loops:
        return False
    first = recent_tools[0]
    return bool(first) and first != "__mixed__" and all(
        t == first for t in recent_tools[:max_loops]
    )


def _empty_ai_content(msg: AIMessage) -> bool:
    content = msg.content
    if content is None:
        return True
    if isinstance(content, str):
        return not content.strip()
    if isinstance(content, list):
        return len(content) == 0
    return not str(content).strip()


def _should_continue(
    state: AgentState,
) -> Literal["tools", "finalize", "fallback", "__end__"]:
    settings = get_settings()
    max_iter = settings.react_max_iterations
    iteration = state.get("react_iteration") or 0
    if iteration >= max_iter:
        return END

    messages = state["messages"]
    if not messages:
        return END
    last = messages[-1]
    if isinstance(last, AIMessage) and last.tool_calls:
        # Stop re-searching; force a user-facing answer instead of silent END.
        if _detect_tool_loop(state):
            if state.get("react_finalize_attempted"):
                return "fallback"
            return "finalize"
        return "tools"
    # Empty AI with no tool_calls: nudge once, then hard fallback
    if isinstance(last, AIMessage) and _empty_ai_content(last):
        if state.get("react_finalize_attempted"):
            return "fallback"
        return "finalize"
    return END


def _finalize_nudge(state: AgentState) -> dict:
    messages: list = []
    last = state["messages"][-1] if state.get("messages") else None
    # Pending tool_calls without ToolMessage break the next LLM turn.
    if isinstance(last, AIMessage) and last.tool_calls:
        for tc in last.tool_calls:
            call_id = tc.get("id", "") if isinstance(tc, dict) else getattr(tc, "id", "")
            messages.append(
                ToolMessage(
                    content=(
                        "Tool call skipped: repeated same-tool loop detected. "
                        "Synthesize an answer from existing tool results."
                    ),
                    tool_call_id=call_id,
                )
            )
    messages.append(HumanMessage(content=_FINALIZE_NUDGE))
    return {
        "messages": messages,
        "react_finalize_attempted": True,
    }


def _fallback_reply(state: AgentState) -> dict:
    messages: list = []
    last = state["messages"][-1] if state.get("messages") else None
    if isinstance(last, AIMessage) and last.tool_calls:
        for tc in last.tool_calls:
            call_id = tc.get("id", "") if isinstance(tc, dict) else getattr(tc, "id", "")
            messages.append(
                ToolMessage(
                    content="Tool call skipped: agent stopped after repeated tool loop.",
                    tool_call_id=call_id,
                )
            )
    messages.append(AIMessage(content=_FALLBACK_REPLY))
    return {"messages": messages}


def _increment_iteration(state: AgentState) -> dict:
    return {"react_iteration": (state.get("react_iteration") or 0) + 1}


def _all_tools() -> list:
    tools = build_general_tools()
    if _executor_alive():
        tools += build_desktop_tools()
    return tools


def _build_system_prompt(has_desktop: bool) -> str:
    lines = [
        "You are a helpful AI assistant with access to tools.",
        "",
        "IMPORTANT: Always think step by step before calling a tool. Show your reasoning:",
        "- What the user is asking",
        "- What information you need",
        "- Which tool to use and why",
        "- What the results mean",
        "",
        "You have the following capabilities:",
        "• web_search(query) - search the internet for current information",
        "• bilibili_search(keyword) - search Bilibili for videos",
        "• run_python(code) - execute Python code for calculations or data analysis",
        "• create_plan(steps) - break down complex tasks into steps",
        "• ask_question(...) - ask the user a structured clarifying question and wait",
    ]
    if has_desktop:
        lines.append("• read_file, list_dir, git_status, git_diff, run_shell - workspace tools")
    lines.extend([
        "• find_skill, create_skill, find_skill_online, install_skill - skill management",
        "",
        "When you get results from a tool, analyze them and provide a clear answer to the user.",
        "",
        "CRITICAL: Do NOT call the same tool repeatedly with the same intent.",
        "Once you have relevant results from a search, synthesize them into your final answer.",
        "Re-searching when you already have the information wastes time and confuses the user.",
    ])
    return "\n".join(lines)


async def _call_model(state: AgentState) -> dict:
    tools = _all_tools()
    model = get_chat_model().bind_tools(tools)
    # Build system prompt dynamically based on available tools
    has_desktop = any(t.name in ("read_file", "run_shell") for t in tools)
    system_prompt = _build_system_prompt(has_desktop)
    messages = [SystemMessage(content=system_prompt)] + state["messages"]
    full: AIMessage | None = None
    async for chunk in model.astream(messages):
        full = chunk if full is None else full + chunk
    if full is None:
        return {"messages": [AIMessage(content="")]}
    return {"messages": [full]}


def build_react_graph(checkpointer=None):
    tools = _all_tools()
    tool_node = ToolNode(tools)

    graph = StateGraph(AgentState)
    graph.add_node("agent", _call_model)
    graph.add_node("tools", tool_node)
    graph.add_node("increment", _increment_iteration)
    graph.add_node("finalize", _finalize_nudge)
    graph.add_node("fallback", _fallback_reply)
    graph.add_edge(START, "agent")
    graph.add_conditional_edges(
        "agent",
        _should_continue,
        {
            "tools": "tools",
            "finalize": "finalize",
            "fallback": "fallback",
            END: END,
        },
    )
    graph.add_edge("tools", "increment")
    graph.add_edge("increment", "agent")
    graph.add_edge("finalize", "agent")
    graph.add_edge("fallback", END)
    return graph.compile(checkpointer=checkpointer)

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage

from app.agent.state import AgentState
from app.llm.factory import get_chat_model


_SUMMARIZE_PROMPT = """You are a precise search-result summarizer. Given the raw web search results below, produce a concise, well-structured summary in Chinese or English (matching the user's language).

Rules:
- Group related information into logical sections with brief headings if multiple topics.
- Extract key facts, data points, and actionable information.
- Omit duplicate or irrelevant entries.
- Do NOT include raw URLs in the summary body — keep it readable and self-contained.
- If sources provide conflicting information, note the discrepancy.
- Keep the summary under 300 words unless the topic genuinely requires more depth."""


async def web_summarize_node(
    state: AgentState, llm: BaseChatModel | None = None
) -> dict:
    raw = state.get("web_raw_content")
    if not raw:
        return {}

    model = llm or get_chat_model()
    result = model.invoke(
        [
            SystemMessage(content=_SUMMARIZE_PROMPT),
            HumanMessage(content=f"Raw web search results:\n\n{raw}"),
        ]
    )
    content = result.content if hasattr(result, "content") else str(result)
    return {"web_summary": content}

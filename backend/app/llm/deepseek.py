"""DeepSeek chat wrapper that preserves reasoning_content across tool-call turns."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage
from langchain_deepseek import ChatDeepSeek


class ThinkingChatDeepSeek(ChatDeepSeek):
    """Ensure assistant ``reasoning_content`` is sent back for tool-call loops."""

    def _get_request_payload(
        self,
        input_: Any,
        *,
        stop: list[str] | None = None,
        **kwargs: Any,
    ) -> dict:
        payload = super()._get_request_payload(input_, stop=stop, **kwargs)
        try:
            lc_messages = self._convert_input(input_).to_messages()
        except Exception:
            return payload

        reasoning_queue = [
            m.additional_kwargs.get("reasoning_content")
            for m in lc_messages
            if isinstance(m, AIMessage)
        ]
        idx = 0
        for api_msg in payload.get("messages") or []:
            if api_msg.get("role") != "assistant":
                continue
            if idx < len(reasoning_queue):
                rc = reasoning_queue[idx]
                # Tool-call turns must send reasoning_content back (may be "").
                if api_msg.get("tool_calls") is not None:
                    api_msg["reasoning_content"] = rc if rc is not None else ""
                elif rc:
                    api_msg["reasoning_content"] = rc
            idx += 1
        return payload

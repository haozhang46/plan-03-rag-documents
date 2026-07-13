from collections.abc import Generator
from contextlib import contextmanager
from typing import Any

from langfuse import Langfuse as _Langfuse

from app.config import get_settings


class _SpanWrapper:
    """Minimal span wrapper compatible with SDK v3's span.update() API."""

    def __init__(self, trace) -> None:
        self._trace = trace

    def update(self, **kwargs: Any) -> None:
        # Langfuse v2 traces don't support .update() directly.
        # We use .log() as a best-effort equivalent for observations.
        trace_id = getattr(self._trace, "id", None)
        if trace_id and ("output" in kwargs or "input" in kwargs):
            try:
                self._trace.observation(
                    trace_id=trace_id,
                    name=kwargs.get("name", "span"),
                    input=kwargs.get("input"),
                    output=kwargs.get("output"),
                )
            except Exception:
                pass

    def __enter__(self):
        return self

    def __exit__(self, *exc: Any) -> None:
        self._trace.flush()


class _LangfuseWrapper:
    """Wraps Langfuse SDK v2 to expose a v3-compatible API."""

    def __init__(self, public_key: str, secret_key: str, host: str) -> None:
        self._client = _Langfuse(
            public_key=public_key,
            secret_key=secret_key,
            host=host,
        )

    def create_trace_id(self) -> str:
        return self._client.get_trace_id()

    @contextmanager
    def start_as_current_observation(
        self,
        name: str,
        trace_id: str | None = None,
        **kwargs: Any,
    ) -> Generator[_SpanWrapper, None, None]:
        trace = self._client.trace(name=name, id=trace_id or None, **kwargs)
        yield _SpanWrapper(trace)

    # Delegate remaining methods to the underlying client
    def __getattr__(self, name: str) -> Any:
        return getattr(self._client, name)


def get_langfuse_client() -> _LangfuseWrapper | None:
    s = get_settings()
    if not s.langfuse_enabled:
        return None
    return _LangfuseWrapper(
        public_key=s.langfuse_public_key,
        secret_key=s.langfuse_secret_key,
        host=s.langfuse_host,
    )

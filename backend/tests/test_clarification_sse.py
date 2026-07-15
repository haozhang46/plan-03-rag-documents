import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.agent.clarification import clarification_service
from app.agent.models.clarification import ClarificationOption
from app.main import app


@pytest.fixture(autouse=True)
def _reset_clarification_service():
    clarification_service._reset_for_tests()
    yield
    clarification_service._reset_for_tests()


@pytest.fixture
def client():
    return TestClient(app)


class FakeChunk:
    def __init__(self, content: str):
        self.content = content
        self.additional_kwargs = {}


async def _fake_astream_message_only(*args, **kwargs):
    yield {
        "event": "on_chat_model_stream",
        "data": {"chunk": FakeChunk("hello")},
    }
    yield {
        "event": "on_chain_end",
        "name": "LangGraph",
        "data": {"output": {}},
    }


def _parse_sse_events(body: str) -> list[tuple[str, str]]:
    events = []
    current_event = "message"
    for line in body.split("\n"):
        if line.startswith("event: "):
            current_event = line[7:].strip()
        elif line.startswith("data: "):
            events.append((current_event, line[6:].strip()))
    return events


def _empty_state():
    state = MagicMock()
    state.interrupts = ()
    return state


def test_pending_clarification_sse_emits_event():
    from app.api.routes.chat import _pending_clarification_sse

    class FakeInterrupt:
        value = {
            "clarification_id": "call_1",
            "question": "联网吗？",
            "options": [{"id": "yes", "label": "要"}, {"id": "no", "label": "不要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class FakeState:
        interrupts = (FakeInterrupt(),)

    events = list(
        _pending_clarification_sse(
            FakeState(), client_thread_id="t1", thread_key="default:t1"
        )
    )
    assert events[0]["event"] == "clarification"
    assert events[0]["data"]["clarification_id"] == "call_1"
    assert events[0]["data"]["thread_id"] == "t1"
    assert events[0]["data"]["question"] == "联网吗？"
    assert events[0]["data"]["status"] == "pending"
    pending = clarification_service.get_pending("default:t1")
    assert pending is not None
    assert pending.clarification_id == "call_1"


def test_pending_clarification_sse_idempotent_when_already_pending():
    from app.api.routes.chat import _pending_clarification_sse

    opts = [
        ClarificationOption(id="yes", label="要"),
        ClarificationOption(id="no", label="不要"),
    ]
    clarification_service.create_pending(
        "default:t1", "call_1", "联网吗？", opts, False, True
    )

    class FakeInterrupt:
        value = {
            "clarification_id": "call_1",
            "question": "联网吗？",
            "options": [{"id": "yes", "label": "要"}, {"id": "no", "label": "不要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class FakeState:
        interrupts = (FakeInterrupt(),)

    events = list(
        _pending_clarification_sse(
            FakeState(), client_thread_id="t1", thread_key="default:t1"
        )
    )
    assert len(events) == 1
    assert events[0]["data"]["clarification_id"] == "call_1"
    assert clarification_service.get_pending("default:t1").clarification_id == "call_1"


def test_pending_clarification_sse_empty_without_interrupt():
    from app.api.routes.chat import _pending_clarification_sse

    class FakeState:
        interrupts = ()

    assert (
        _pending_clarification_sse(
            FakeState(), client_thread_id="t1", thread_key="default:t1"
        )
        == []
    )


def test_pending_clarification_sse_mismatch_skips_emit():
    from app.api.routes.chat import _pending_clarification_sse

    opts = [ClarificationOption(id="yes", label="要")]
    clarification_service.create_pending(
        "default:t1", "call_old", "旧问题？", opts, False, True
    )

    class FakeInterrupt:
        value = {
            "clarification_id": "call_new",
            "question": "新问题？",
            "options": [{"id": "a", "label": "A"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class FakeState:
        interrupts = (FakeInterrupt(),)

    events = list(
        _pending_clarification_sse(
            FakeState(), client_thread_id="t1", thread_key="default:t1"
        )
    )
    assert events == []
    assert clarification_service.get_pending("default:t1").clarification_id == "call_old"


def test_pending_clarification_sse_malformed_returns_empty():
    from app.api.routes.chat import _pending_clarification_sse

    class FakeInterrupt:
        value = {
            "clarification_id": "call_1",
            # missing question / options
        }

    class FakeState:
        interrupts = (FakeInterrupt(),)

    assert (
        _pending_clarification_sse(
            FakeState(), client_thread_id="t1", thread_key="default:t1"
        )
        == []
    )


@pytest.mark.asyncio
async def test_cancel_drains_orphan_checkpoint_interrupt():
    from app.api.routes.chat import _cancel_pending_clarification
    from langgraph.types import Command

    class FakeInterrupt:
        value = {
            "clarification_id": "call_orphan",
            "question": "旧问题？",
            "options": [{"id": "yes", "label": "要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class InterruptedState:
        interrupts = (FakeInterrupt(),)

    mock_graph = MagicMock()
    mock_graph.aget_state = AsyncMock(return_value=InterruptedState())
    mock_graph.ainvoke = AsyncMock(return_value={})
    config = {"configurable": {"thread_id": "default:t1"}}

    assert clarification_service.get_pending("default:t1") is None
    await _cancel_pending_clarification(mock_graph, config)

    mock_graph.ainvoke.assert_awaited()
    resume_arg = mock_graph.ainvoke.await_args.args[0]
    assert isinstance(resume_arg, Command)
    assert resume_arg.resume["cancelled"] is True
    assert resume_arg.resume["clarification_id"] == "call_orphan"
    assert resume_arg.resume["selected_option_ids"] == []
    assert resume_arg.resume["selected_labels"] == []
    assert resume_arg.resume["free_text"] == ""


def test_chat_drains_orphan_checkpoint_without_service_pending():
    """New chat with empty service but checkpoint interrupt still drains."""
    from langgraph.types import Command

    class FakeInterrupt:
        value = {
            "clarification_id": "call_orphan",
            "question": "旧问题？",
            "options": [{"id": "yes", "label": "要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class InterruptedState:
        interrupts = (FakeInterrupt(),)

    mock_graph = MagicMock()
    mock_graph.astream_events = _fake_astream_message_only
    mock_graph.aget_state = AsyncMock(
        side_effect=[InterruptedState(), _empty_state()]
    )
    mock_graph.ainvoke = AsyncMock(return_value={})
    mock_spec = type("Spec", (), {"default_skill_names": []})()

    assert clarification_service.get_pending("default:t1") is None

    with patch(
        "app.api.routes.chat._resolve_graph", return_value=(mock_graph, mock_spec)
    ):
        with patch("app.api.routes.chat.get_langfuse_client", return_value=None):
            client = TestClient(app)
            response = client.post(
                "/v1/chat",
                json={"thread_id": "t1", "message": "new question"},
                headers={"Authorization": "Bearer test"},
            )

    assert response.status_code == 200
    mock_graph.ainvoke.assert_awaited()
    resume_arg = mock_graph.ainvoke.await_args.args[0]
    assert isinstance(resume_arg, Command)
    assert resume_arg.resume["cancelled"] is True
    assert resume_arg.resume["clarification_id"] == "call_orphan"


def test_chat_sse_emits_clarification_and_awaiting_done():
    class FakeInterrupt:
        value = {
            "clarification_id": "call_1",
            "question": "联网吗？",
            "options": [{"id": "yes", "label": "要"}, {"id": "no", "label": "不要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    class FakeState:
        interrupts = (FakeInterrupt(),)

    mock_graph = MagicMock()
    mock_graph.astream_events = _fake_astream_message_only
    mock_graph.aget_state = AsyncMock(return_value=FakeState())
    mock_graph.ainvoke = AsyncMock()
    mock_spec = type("Spec", (), {"default_skill_names": []})()

    with patch(
        "app.api.routes.chat._resolve_graph", return_value=(mock_graph, mock_spec)
    ):
        with patch("app.api.routes.chat.get_langfuse_client", return_value=None):
            client = TestClient(app)
            response = client.post(
                "/v1/chat",
                json={"thread_id": "t1", "message": "hi"},
                headers={"Authorization": "Bearer test"},
            )

    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    event_types = [evt for evt, _ in events]
    assert "clarification" in event_types
    assert event_types[-1] == "done"

    clar = next(json.loads(data) for evt, data in events if evt == "clarification")
    assert clar["clarification_id"] == "call_1"
    assert clar["thread_id"] == "t1"

    done = json.loads(events[-1][1])
    assert done == {"awaiting_clarification": True}


def test_chat_sse_done_awaiting_false_without_interrupt():
    mock_graph = MagicMock()
    mock_graph.astream_events = _fake_astream_message_only
    mock_graph.aget_state = AsyncMock(return_value=_empty_state())
    mock_graph.ainvoke = AsyncMock()
    mock_spec = type("Spec", (), {"default_skill_names": []})()

    with patch(
        "app.api.routes.chat._resolve_graph", return_value=(mock_graph, mock_spec)
    ):
        with patch("app.api.routes.chat.get_langfuse_client", return_value=None):
            client = TestClient(app)
            response = client.post(
                "/v1/chat",
                json={"thread_id": "t1", "message": "hi"},
                headers={"Authorization": "Bearer test"},
            )

    assert response.status_code == 200
    events = _parse_sse_events(response.text)
    done = json.loads(next(data for evt, data in events if evt == "done"))
    assert done == {"awaiting_clarification": False}
    assert "clarification" not in [evt for evt, _ in events]


def test_chat_cancels_pending_before_new_message():
    opts = [ClarificationOption(id="yes", label="要")]
    clarification_service.create_pending(
        "default:t1", "call_old", "旧问题？", opts, False, True
    )
    assert clarification_service.get_pending("default:t1") is not None

    mock_graph = MagicMock()
    mock_graph.astream_events = _fake_astream_message_only
    mock_graph.aget_state = AsyncMock(return_value=_empty_state())
    mock_graph.ainvoke = AsyncMock(return_value={})
    mock_spec = type("Spec", (), {"default_skill_names": []})()

    with patch(
        "app.api.routes.chat._resolve_graph", return_value=(mock_graph, mock_spec)
    ):
        with patch("app.api.routes.chat.get_langfuse_client", return_value=None):
            client = TestClient(app)
            response = client.post(
                "/v1/chat",
                json={"thread_id": "t1", "message": "new question"},
                headers={"Authorization": "Bearer test"},
            )

    assert response.status_code == 200
    assert clarification_service.get_pending("default:t1") is None
    cancelled = clarification_service.get("default:t1", "call_old")
    assert cancelled is not None
    assert cancelled.status == "cancelled"

    mock_graph.ainvoke.assert_awaited()
    resume_arg = mock_graph.ainvoke.await_args.args[0]
    from langgraph.types import Command

    assert isinstance(resume_arg, Command)
    assert resume_arg.resume["cancelled"] is True
    assert resume_arg.resume["clarification_id"] == "call_old"

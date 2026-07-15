import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from langgraph.types import Command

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
    with TestClient(app) as test_client:
        yield test_client


class FakeChunk:
    def __init__(self, content: str):
        self.content = content
        self.additional_kwargs = {}


def _parse_sse_events(body: str) -> list[tuple[str, str]]:
    events = []
    current_event = "message"
    for line in body.split("\n"):
        if line.startswith("event: "):
            current_event = line[7:].strip()
        elif line.startswith("data: "):
            events.append((current_event, line[6:].strip()))
    return events


def test_answer_unknown_returns_404(client):
    r = client.post(
        "/v1/threads/t1/clarifications/missing?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    )
    assert r.status_code == 404


def test_answer_validation_400(client):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )
    r = client.post(
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["bad"]},
    )
    assert r.status_code == 400


def test_answer_already_answered_returns_409(client):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )
    clarification_service.validate_and_answer("default:t1", "c1", ["yes"], None)
    r = client.post(
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    )
    assert r.status_code == 409


def test_answer_already_cancelled_returns_409(client):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )
    clarification_service.cancel_pending("default:t1")
    r = client.post(
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    )
    assert r.status_code == 409
    assert "cancelled" in r.json()["detail"].lower()


def test_answer_resume_failure_keeps_pending_for_retry(client, monkeypatch):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )

    calls = {"n": 0}

    async def flaky_astream(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("resume boom")
            yield  # pragma: no cover — makes this an async generator
        yield {
            "event": "on_chat_model_stream",
            "data": {"chunk": FakeChunk("ok")},
        }
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "data": {"output": {}},
        }

    mock_graph = MagicMock()
    mock_graph.astream_events = flaky_astream
    mock_graph.aget_state = AsyncMock(return_value=MagicMock(interrupts=()))
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )

    try:
        with client.stream(
            "POST",
            "/v1/threads/t1/clarifications/c1?flow_id=default",
            json={"selected_option_ids": ["yes"]},
        ) as resp:
            assert resp.status_code == 200
            "".join(resp.iter_text())
        pytest.fail("expected resume stream to fail")
    except BaseException as exc:
        # sse-starlette may raise RuntimeError or wrap it in ExceptionGroup
        flat = (
            list(exc.exceptions)
            if isinstance(exc, BaseExceptionGroup)
            else [exc]
        )
        assert any(
            isinstance(e, RuntimeError) and "resume boom" in str(e) for e in flat
        )

    assert clarification_service.get("default:t1", "c1").status == "pending"
    assert clarification_service.get_pending("default:t1") is not None

    with client.stream(
        "POST",
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: message" in body
    assert clarification_service.get("default:t1", "c1").status == "answered"


def test_answer_rehydrates_from_interrupt_when_missing(client, monkeypatch):
    interrupt_value = {
        "clarification_id": "c1",
        "question": "Q?",
        "options": [{"id": "yes", "label": "Yes"}],
        "allow_multiple": False,
        "allow_free_text": True,
    }
    interrupt = MagicMock()
    interrupt.value = interrupt_value

    async def fake_astream(*args, **kwargs):
        yield {
            "event": "on_chat_model_stream",
            "data": {"chunk": FakeChunk("ok")},
        }
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "data": {"output": {}},
        }

    mock_graph = MagicMock()
    mock_graph.astream_events = fake_astream
    mock_graph.aget_state = AsyncMock(
        side_effect=[
            MagicMock(interrupts=(interrupt,)),
            MagicMock(interrupts=()),
        ]
    )
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )

    assert clarification_service.get("default:t1", "c1") is None

    with client.stream(
        "POST",
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: message" in body
    assert clarification_service.get("default:t1", "c1").status == "answered"


def test_answer_streams_after_resume(client, monkeypatch):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )

    astream_calls: list[tuple] = []

    async def fake_astream(*args, **kwargs):
        astream_calls.append((args, kwargs))
        yield {
            "event": "on_chat_model_stream",
            "data": {"chunk": FakeChunk("ok")},
        }
        yield {
            "event": "on_chain_end",
            "name": "LangGraph",
            "data": {"output": {}},
        }

    mock_graph = MagicMock()
    mock_graph.astream_events = fake_astream
    mock_graph.aget_state = AsyncMock(return_value=MagicMock(interrupts=()))
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )

    with client.stream(
        "POST",
        "/v1/threads/t1/clarifications/c1?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    ) as resp:
        assert resp.status_code == 200
        body = "".join(resp.iter_text())
    assert "event: message" in body
    done_payloads = [
        json.loads(data)
        for evt, data in _parse_sse_events(body)
        if evt == "done"
    ]
    assert len(done_payloads) == 1
    assert done_payloads[0]["awaiting_clarification"] is False
    assert len(astream_calls) == 1
    resume_input = astream_calls[0][0][0]
    assert isinstance(resume_input, Command)
    assert resume_input.resume == {
        "clarification_id": "c1",
        "question": "Q?",
        "selected_option_ids": ["yes"],
        "selected_labels": ["Yes"],
        "free_text": "",
        "cancelled": False,
    }


def test_get_messages_attaches_pending_clarification(client, monkeypatch):
    from langchain_core.messages import AIMessage, HumanMessage

    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )

    state = MagicMock()
    state.values = {
        "messages": [
            HumanMessage(content="hi"),
            AIMessage(content="thinking…"),
        ]
    }
    state.interrupts = ()
    mock_graph = MagicMock()
    mock_graph.aget_state = AsyncMock(return_value=state)
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )

    r = client.get("/v1/threads/t1/messages?flow_id=default")
    assert r.status_code == 200
    data = r.json()
    assert data[-1]["role"] == "assistant"
    assert data[-1]["clarification"] == {
        "clarificationId": "c1",
        "threadId": "t1",
        "question": "Q?",
        "options": [{"id": "yes", "label": "Yes"}],
        "allowMultiple": False,
        "allowFreeText": True,
        "status": "pending",
    }


def test_get_messages_rehydrates_pending_from_interrupt(client, monkeypatch):
    from langchain_core.messages import HumanMessage

    class FakeInterrupt:
        value = {
            "clarification_id": "call_1",
            "question": "联网吗？",
            "options": [{"id": "yes", "label": "要"}, {"id": "no", "label": "不要"}],
            "allow_multiple": False,
            "allow_free_text": True,
        }

    state = MagicMock()
    state.values = {"messages": [HumanMessage(content="查股价")]}
    state.interrupts = (FakeInterrupt(),)
    mock_graph = MagicMock()
    mock_graph.aget_state = AsyncMock(return_value=state)
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )

    r = client.get("/v1/threads/t1/messages?flow_id=default")
    assert r.status_code == 200
    data = r.json()
    assert clarification_service.get_pending("default:t1") is not None
    assert data[-1]["clarification"]["clarificationId"] == "call_1"
    assert data[-1]["clarification"]["status"] == "pending"
    assert data[-1]["role"] == "assistant"

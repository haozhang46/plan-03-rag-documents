from unittest.mock import AsyncMock, MagicMock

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
    with TestClient(app) as test_client:
        yield test_client


class FakeChunk:
    def __init__(self, content: str):
        self.content = content
        self.additional_kwargs = {}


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


def test_answer_streams_after_resume(client, monkeypatch):
    clarification_service.create_pending(
        "default:t1",
        "c1",
        "Q?",
        [ClarificationOption(id="yes", label="Yes")],
        False,
        True,
    )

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
    assert "event: done" in body
    assert '"awaiting_clarification": true' not in body

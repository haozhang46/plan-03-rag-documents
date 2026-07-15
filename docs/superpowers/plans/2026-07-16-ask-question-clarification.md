# AskQuestion Clarification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a hard-blocking `ask_question` tool with SSE + ClarificationCard UI so the agent can pause ReAct until the user answers a structured multiple-choice question, then resume.

**Architecture:** `ask_question` uses LangGraph `interrupt()` inside the tool (InjectedToolCallId). `ClarificationService` tracks pending/answered/cancelled per thread. Chat SSE emits `clarification` then `done` with `awaiting_clarification: true`. Answer API validates, resumes via `Command(resume=...)`, and streams continued tokens. Frontend `ClarificationCard` in `packages/shared-ui` wires submit → resume SSE.

**Tech Stack:** FastAPI, LangGraph interrupt/Command, LangChain tools, pytest, Vue 3, TypeScript, Vitest, UnoCSS, existing SSE (`parseSseStream`)

**Spec:** `docs/superpowers/specs/2026-07-16-ask-question-clarification-design.md`

## Global Constraints

- Hard-block: no other tools / final answer until resume (rely on interrupt pausing ToolNode).
- One pending clarification per thread (V1).
- Keep `classify_web_search_intent` unchanged (silent default).
- Mount tool via `build_general_tools()` only.
- Frontend UI ships in the same delivery.
- New user message while pending → cancel (resume cancelled) then start new turn.
- Exact API: `POST /v1/threads/{thread_id}/clarifications/{clarification_id}` with `flow_id` query (default `default`).
- No new DB tables; use checkpointer + in-memory ClarificationService keyed by checkpoint thread id.

## File map

| File | Responsibility |
|------|----------------|
| `backend/app/agent/models/clarification.py` | Pydantic: option, tool args, answer body, SSE payload |
| `backend/app/agent/clarification.py` | ClarificationService (pending store + validation) |
| `backend/app/agent/tools/ask_question.py` | `ask_question` tool + `interrupt()` |
| `backend/app/agent/tools/general.py` | Register tool in `build_general_tools` |
| `backend/app/agent/graphs/react_agent.py` | System prompt mentions ask_question |
| `backend/app/api/routes/chat.py` | Detect interrupt → SSE; cancel-before-new-message; resume helper |
| `backend/app/api/routes/threads.py` | Answer endpoint (validate + resume SSE) |
| `backend/tests/test_clarification_service.py` | Service unit tests |
| `backend/tests/test_ask_question_tool.py` | Tool / interrupt unit tests |
| `backend/tests/test_clarification_api.py` | Answer API + cancel + SSE contract |
| `packages/shared-ui/src/types/chat.ts` | Clarification types on ChatMessage |
| `packages/shared-ui/src/parseSseStream.ts` | Parse `clarification` + `done` payload |
| `packages/shared-ui/src/components/ClarificationCard.vue` | Interactive card |
| `packages/shared-ui/src/components/ChatMessage.vue` | Render card |
| `packages/shared-ui/src/index.ts` | Exports |
| `packages/shared-ui/tests/...` | Card + SSE tests |
| `fe/types/index.ts` | Mirror ChatStreamEvent |
| `fe/composables/useChat.ts` | Yield clarification/done flags; `answerClarification` resume stream |
| `fe/composables/useMessages.ts` | Attach/cancel clarification on messages |
| `fe/pages/index.vue` | Wire events + card submit (primary surface) |

---

### Task 1: Clarification models + ClarificationService

**Files:**
- Create: `backend/app/agent/models/clarification.py`
- Create: `backend/app/agent/clarification.py`
- Create: `backend/tests/test_clarification_service.py`

**Interfaces:**
- Produces:
  - `ClarificationOption(id: str, label: str)`
  - `AskQuestionArgs(question, options, allow_multiple=False, allow_free_text=True)`
  - `ClarificationAnswerRequest(selected_option_ids: list[str], free_text: str | None = None)`
  - `ClarificationRecord` with `status: Literal["pending","answered","cancelled"]`
  - `ClarificationService.create_pending(thread_key, clarification_id, question, options, allow_multiple, allow_free_text) -> ClarificationRecord`
  - `ClarificationService.get(thread_key, clarification_id) -> ClarificationRecord | None`
  - `ClarificationService.get_pending(thread_key) -> ClarificationRecord | None`
  - `ClarificationService.validate_and_answer(thread_key, clarification_id, selected_option_ids, free_text) -> dict` (raises ValueError / KeyError mapped by API)
  - `ClarificationService.cancel_pending(thread_key) -> ClarificationRecord | None`
  - `clarification_service: ClarificationService` module singleton

- [ ] **Step 1: Write failing tests**

Create `backend/tests/test_clarification_service.py`:

```python
import pytest

from app.agent.clarification import ClarificationService
from app.agent.models.clarification import ClarificationOption


def test_create_and_get_pending():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes"), ClarificationOption(id="no", label="No")]
    rec = svc.create_pending(
        "default:t1", "call_1", "Need search?", opts, allow_multiple=False, allow_free_text=True
    )
    assert rec.status == "pending"
    assert svc.get_pending("default:t1").clarification_id == "call_1"


def test_second_pending_rejected():
    svc = ClarificationService()
    opts = [ClarificationOption(id="a", label="A")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    with pytest.raises(ValueError, match="already pending"):
        svc.create_pending("default:t1", "c2", "Q2?", opts, False, True)


def test_validate_and_answer_ok():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes"), ClarificationOption(id="no", label="No")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    payload = svc.validate_and_answer("default:t1", "c1", ["yes"], "today only")
    assert payload["selected_option_ids"] == ["yes"]
    assert payload["free_text"] == "today only"
    assert svc.get("default:t1", "c1").status == "answered"


def test_invalid_option_raises():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    with pytest.raises(ValueError, match="invalid"):
        svc.validate_and_answer("default:t1", "c1", ["nope"], None)


def test_duplicate_answer_raises():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    svc.validate_and_answer("default:t1", "c1", ["yes"], None)
    with pytest.raises(ValueError, match="already answered"):
        svc.validate_and_answer("default:t1", "c1", ["yes"], None)


def test_cancel_pending():
    svc = ClarificationService()
    opts = [ClarificationOption(id="yes", label="Yes")]
    svc.create_pending("default:t1", "c1", "Q?", opts, False, True)
    cancelled = svc.cancel_pending("default:t1")
    assert cancelled.status == "cancelled"
    assert svc.get_pending("default:t1") is None
```

- [ ] **Step 2: Run tests — expect FAIL**

Run: `cd backend && pytest tests/test_clarification_service.py -v`  
Expected: FAIL (import / module missing)

- [ ] **Step 3: Implement models + service**

`backend/app/agent/models/clarification.py`:

```python
from typing import Literal

from pydantic import BaseModel, Field


class ClarificationOption(BaseModel):
    id: str
    label: str


class AskQuestionArgs(BaseModel):
    question: str
    options: list[ClarificationOption] = Field(min_length=1)
    allow_multiple: bool = False
    allow_free_text: bool = True


class ClarificationAnswerRequest(BaseModel):
    selected_option_ids: list[str] = Field(default_factory=list)
    free_text: str | None = None


class ClarificationRecord(BaseModel):
    thread_key: str
    clarification_id: str
    question: str
    options: list[ClarificationOption]
    allow_multiple: bool
    allow_free_text: bool
    status: Literal["pending", "answered", "cancelled"] = "pending"
    answer: dict | None = None
```

`backend/app/agent/clarification.py`: in-memory dict `{(thread_key, clarification_id): ClarificationRecord}` plus `_pending_by_thread: dict[str, str]`. Implement methods to match tests. `validate_and_answer` returns:

```python
{
    "clarification_id": clarification_id,
    "question": rec.question,
    "selected_option_ids": selected_option_ids,
    "selected_labels": [...],
    "free_text": free_text or "",
    "cancelled": False,
}
```

Rules: require ≥1 selected id unless `allow_free_text` and free_text non-empty; single-select ⇒ len(ids)==1; all ids must exist; answered/cancelled ⇒ raise ValueError.

- [ ] **Step 4: Run tests — expect PASS**

Run: `cd backend && pytest tests/test_clarification_service.py -v`

- [ ] **Step 5: Commit**

```bash
git add backend/app/agent/models/clarification.py backend/app/agent/clarification.py backend/tests/test_clarification_service.py
git commit -m "feat: add ClarificationService and models"
```

---

### Task 2: `ask_question` tool with LangGraph interrupt

**Files:**
- Create: `backend/app/agent/tools/ask_question.py`
- Modify: `backend/app/agent/tools/general.py` (`build_general_tools`)
- Modify: `backend/app/agent/graphs/react_agent.py` (system prompt bullets)
- Create: `backend/tests/test_ask_question_tool.py`

**Interfaces:**
- Consumes: `ClarificationService.create_pending`, `ClarificationOption`
- Produces: LangChain tool named `ask_question`; on call registers pending then `interrupt(payload)`; resume value is returned as tool string/JSON

- [ ] **Step 1: Write failing test for tool registration + interrupt payload shape**

```python
import json
from unittest.mock import patch

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.types import Command

from app.agent.clarification import clarification_service
from app.agent.graphs.react_agent import build_react_graph
from app.agent.tools.ask_question import ask_question


def test_ask_question_in_general_tools():
    from app.agent.tools.general import build_general_tools
    names = {t.name for t in build_general_tools()}
    assert "ask_question" in names


def test_interrupt_registers_pending(monkeypatch):
    clarification_service._reset_for_tests()
    thread_key = "default:test-ask"
    config = {"configurable": {"thread_id": thread_key}}
    call_count = {"n": 0}

    class FakeLLM:
        def bind_tools(self, tools):
            return self

        async def astream(self, messages):
            from langchain_core.messages import AIMessage
            call_count["n"] += 1
            if call_count["n"] == 1:
                yield AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "ask_question",
                        "id": "call_q1",
                        "args": {
                            "question": "联网吗？",
                            "options": [
                                {"id": "yes", "label": "要"},
                                {"id": "no", "label": "不要"},
                            ],
                            "allow_multiple": False,
                            "allow_free_text": True,
                        },
                    }],
                )
            else:
                yield AIMessage(content="已联网查询")

    monkeypatch.setattr("app.agent.graphs.react_agent.get_chat_model", lambda: FakeLLM())
    monkeypatch.setattr("app.agent.graphs.react_agent._executor_alive", lambda: False)

    graph = build_react_graph(checkpointer=MemorySaver())
    graph.invoke({"messages": [HumanMessage(content="查股价")]}, config)

    state = graph.get_state(config)
    interrupts = getattr(state, "interrupts", None) or ()
    assert interrupts, "expected LangGraph interrupt on state after ask_question"
    pending = clarification_service.get_pending(thread_key)
    assert pending is not None
    assert pending.clarification_id == "call_q1"

    answer = clarification_service.validate_and_answer(thread_key, "call_q1", ["yes"], None)
    out = graph.invoke(Command(resume=answer), config)
    texts = [m.content for m in out["messages"] if getattr(m, "type", "") == "ai"]
    assert any("已联网" in str(t) for t in texts)
```

Add `ClarificationService._reset_for_tests(self) -> None` that clears both internal maps.

- [ ] **Step 2: Run test — expect FAIL**

Run: `cd backend && pytest tests/test_ask_question_tool.py -v`

- [ ] **Step 3: Implement tool**

`backend/app/agent/tools/ask_question.py` (canonical path — register pending inside the tool using `RunnableConfig`):

```python
import json
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import InjectedToolCallId, tool
from langgraph.types import interrupt

from app.agent.clarification import clarification_service
from app.agent.models.clarification import ClarificationOption


@tool
def ask_question(
    question: str,
    options: list[dict],
    allow_multiple: bool = False,
    allow_free_text: bool = True,
    *,
    tool_call_id: Annotated[str, InjectedToolCallId],
    config: RunnableConfig,
) -> str:
    """Ask the user a structured clarifying question and WAIT for their answer.
    Use when the request is ambiguous or a high-stakes choice is needed
    (e.g. whether to run web_search, which entity/date/range). Prefer 2–5 clear options.
    Do not call other tools in the same turn after calling this."""
    parsed = [ClarificationOption.model_validate(o) for o in options]
    if not parsed:
        return "Error: at least one option is required."
    thread_key = config["configurable"]["thread_id"]
    try:
        clarification_service.create_pending(
            thread_key,
            tool_call_id,
            question,
            parsed,
            allow_multiple,
            allow_free_text,
        )
    except ValueError as exc:
        return f"Error: {exc}"
    payload = {
        "clarification_id": tool_call_id,
        "thread_id": thread_key,
        "question": question,
        "options": [o.model_dump() for o in parsed],
        "allow_multiple": allow_multiple,
        "allow_free_text": allow_free_text,
    }
    answer = interrupt(payload)
    return json.dumps(answer, ensure_ascii=False)
```

Add `ask_question` to `build_general_tools()` return list. Update `_build_system_prompt` with:
`• ask_question(...) - ask the user a structured clarifying question and wait`

Task 3 `_pending_clarification_sse` must be **idempotent**: if pending already exists for this `clarification_id`, skip `create_pending`; otherwise create from interrupt value (covers races / restarts).

- [ ] **Step 4: Make resume test pass**

If `RunnableConfig` / `InjectedToolCallId` injection fails under ToolNode, fix by matching LangChain's expected annotated parameter style for this repo's installed versions (check other tools or LangChain docs — do not silently skip registration).

- [ ] **Step 5: Run tests — PASS**

Run: `cd backend && pytest tests/test_ask_question_tool.py tests/test_clarification_service.py -v`

- [ ] **Step 6: Commit**

```bash
git add backend/app/agent/tools/ask_question.py backend/app/agent/tools/general.py backend/app/agent/graphs/react_agent.py backend/app/agent/clarification.py backend/tests/test_ask_question_tool.py
git commit -m "feat: add ask_question tool with LangGraph interrupt"
```

---

### Task 3: Chat SSE — emit `clarification` + `awaiting_clarification`

**Files:**
- Modify: `backend/app/api/routes/chat.py`
- Modify: `backend/tests/test_chat_sse_events.py` (or create `backend/tests/test_clarification_sse.py`)

**Interfaces:**
- Consumes: `graph.astream_events`, `graph.aget_state`, `clarification_service`
- Produces: SSE events `clarification` and `done` data `{"awaiting_clarification": true}`

- [ ] **Step 1: Write failing SSE test**

```python
def test_chat_done_awaiting_clarification(client, monkeypatch):
    # Patch _stream_tokens OR resolve_graph so after stream, aget_state has interrupts
    # Simpler: unit-test helper _clarification_event_from_state(state, thread_id, client_thread_id)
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

    events = list(_pending_clarification_sse(FakeState(), client_thread_id="t1", thread_key="default:t1"))
    assert events[0]["event"] == "clarification"
    assert events[0]["data"]["clarification_id"] == "call_1"
    assert events[0]["data"]["thread_id"] == "t1"
```

Also extend `event_stream` test: when helper returns events, final `done` data includes awaiting flag.

- [ ] **Step 2: Run — FAIL**

- [ ] **Step 3: Implement helpers + wire `event_stream`**

In `chat.py`:

```python
def _pending_clarification_sse(state, *, client_thread_id: str, thread_key: str) -> list[dict]:
    interrupts = getattr(state, "interrupts", None) or ()
    if not interrupts:
        return []
    value = interrupts[0].value
    if not isinstance(value, dict) or "clarification_id" not in value:
        return []
    # Ensure service pending exists (idempotent create or upsert)
    from app.agent.models.clarification import ClarificationOption
    from app.agent.clarification import clarification_service
    if clarification_service.get_pending(thread_key) is None:
        clarification_service.create_pending(
            thread_key,
            value["clarification_id"],
            value["question"],
            [ClarificationOption.model_validate(o) for o in value["options"]],
            value.get("allow_multiple", False),
            value.get("allow_free_text", True),
        )
    return [{
        "event": "clarification",
        "data": {
            "clarification_id": value["clarification_id"],
            "thread_id": client_thread_id,
            "question": value["question"],
            "options": value["options"],
            "allow_multiple": value.get("allow_multiple", False),
            "allow_free_text": value.get("allow_free_text", True),
            "status": "pending",
        },
    }]
```

After `_stream_tokens` loop in `event_stream`:

```python
state = await graph.aget_state(config)
thread_key = config["configurable"]["thread_id"]
clar_events = _pending_clarification_sse(
    state, client_thread_id=req.thread_id, thread_key=thread_key
)
for ev in clar_events:
    yield {"event": ev["event"], "data": json.dumps(ev["data"])}
done_payload = {"awaiting_clarification": True} if clar_events else {}
yield {"event": "done", "data": json.dumps(done_payload)}
```

Extract shared `_stream_tokens` usage so resume path (Task 4) can reuse the same post-stream clarification check (resume should normally clear interrupts).

- [ ] **Step 4: Cancel pending before new chat message**

At start of `chat()` before streaming:

```python
thread_key = f"{req.flow_id}:{req.thread_id}"
# config uses same key via _build_config — reuse that
pending = clarification_service.get_pending(config["configurable"]["thread_id"])
if pending is not None:
    clarification_service.cancel_pending(config["configurable"]["thread_id"])
    # Drain interrupt so graph is not stuck
    try:
        await graph.ainvoke(
            Command(resume={
                "clarification_id": pending.clarification_id,
                "cancelled": True,
                "selected_option_ids": [],
                "selected_labels": [],
                "free_text": "",
            }),
            config,
        )
    except Exception:
        pass  # best-effort; still proceed with new message
```

After cancel resume, assert `clarification_service.get_pending(thread_key) is None`. Ignore any model text produced during the drain invoke in V1.

- [ ] **Step 5: Tests PASS + commit**

```bash
git add backend/app/api/routes/chat.py backend/tests/test_clarification_sse.py backend/tests/test_chat_sse_events.py
git commit -m "feat: emit clarification SSE and awaiting_clarification done"
```

---

### Task 4: Answer API + resume SSE

**Files:**
- Modify: `backend/app/api/routes/threads.py`
- Create: `backend/tests/test_clarification_api.py`
- Possibly extract `_iter_chat_sse(graph, state_input_or_command, config, ...)` shared with `chat.py`

**Interfaces:**
- `POST /v1/threads/{thread_id}/clarifications/{clarification_id}?flow_id=default`
- Body: `ClarificationAnswerRequest`
- Success: `EventSourceResponse` continuing graph via `Command(resume=answer_payload)`
- Errors: 400 / 404 / 409 / 500 as spec

- [ ] **Step 1: Failing API tests with TestClient**

```python
def test_answer_unknown_returns_404(client):
    r = client.post(
        "/v1/threads/t1/clarifications/missing?flow_id=default",
        json={"selected_option_ids": ["yes"]},
    )
    assert r.status_code == 404


def test_answer_validation_400(client):
    from app.agent.clarification import clarification_service
    from app.agent.models.clarification import ClarificationOption
    clarification_service._reset_for_tests()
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


def test_answer_streams_after_resume(client, monkeypatch):
    from app.agent.clarification import clarification_service
    from app.agent.models.clarification import ClarificationOption
    clarification_service._reset_for_tests()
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
    mock_graph.aget_state = MagicMock(return_value=MagicMock(interrupts=()))
    monkeypatch.setattr(
        "app.api.routes.threads._resolve_graph_for_thread",
        lambda request, flow_id: mock_graph,
    )
    # If helper name differs, patch the same resolve path chat.py uses.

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
```

Use a small local `_resolve_graph_for_thread` helper in `threads.py` (or import chat's `_resolve_graph`) so tests can monkeypatch one symbol.

Map exceptions:
- missing → 404
- invalid option → 400
- already answered → 409

- [ ] **Step 2: Implement route**

```python
@router.post("/threads/{thread_id}/clarifications/{clarification_id}")
async def answer_clarification(
    thread_id: str,
    clarification_id: str,
    body: ClarificationAnswerRequest,
    request: Request,
    tenant_id: TenantDep,
    flow_id: str = Query("default"),
) -> EventSourceResponse:
    registry = getattr(request.app.state, "graph_registry", None)
    if registry is None:
        raise HTTPException(status_code=503, detail="graph registry unavailable")
    try:
        graph = registry.get(flow_id)
    except KeyError:
        raise HTTPException(status_code=400, detail=f"unknown flow_id: {flow_id}")
    thread_key = _checkpoint_thread_id(flow_id, thread_id)
    config = {"configurable": {"thread_id": thread_key}}
    try:
        payload = clarification_service.validate_and_answer(
            thread_key,
            clarification_id,
            body.selected_option_ids,
            body.free_text,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="clarification not found")
    except ValueError as exc:
        msg = str(exc)
        code = 409 if "already answered" in msg else 400
        raise HTTPException(status_code=code, detail=msg)

    async def event_stream():
        async for chunk in _stream_tokens(
            graph, Command(resume=payload), config, thread_id=thread_id
        ):
            yield {"event": chunk["event"], "data": json.dumps(chunk.get("data", {}))}
        yield {
            "event": "done",
            "data": json.dumps({"awaiting_clarification": False}),
        }

    return EventSourceResponse(event_stream())
```

Reuse `_stream_tokens` from `chat.py` (import or move to a shared module such as `app/api/chat_sse.py` if import cycle appears). Note: `_stream_tokens` today takes `state_input` as the invoke input — it must accept either a dict **or** `Command`.

Flow summary:
1. Resolve graph + `thread_key = f"{flow_id}:{thread_id}"` (same as `_checkpoint_thread_id`).
2. `try: payload = clarification_service.validate_and_answer(...)` except KeyError→404, ValueError→400/409 by message.
3. `async def event_stream():` stream `astream_events(Command(resume=payload), config)` via shared token iterator; final `done` `{}`.

- [ ] **Step 3: PASS + commit**

```bash
git add backend/app/api/routes/threads.py backend/app/api/routes/chat.py backend/tests/test_clarification_api.py
git commit -m "feat: clarification answer API resumes graph over SSE"
```

---

### Task 5: shared-ui types, SSE parse, ClarificationCard

**Files:**
- Modify: `packages/shared-ui/src/types/chat.ts`
- Modify: `packages/shared-ui/src/parseSseStream.ts`
- Create: `packages/shared-ui/src/components/ClarificationCard.vue`
- Modify: `packages/shared-ui/src/components/ChatMessage.vue`
- Modify: `packages/shared-ui/src/index.ts`
- Create: `packages/shared-ui/tests/parseSseClarification.test.ts`
- Create: `packages/shared-ui/tests/ClarificationCard.test.ts`

**Interfaces:**
- `ClarificationOption { id: string; label: string }`
- `ClarificationState { clarificationId; threadId; question; options; allowMultiple; allowFreeText; status: "pending"|"submitting"|"answered"|"cancelled"; selectedOptionIds?: string[]; freeText?: string }`
- `ChatMessage.clarification?: ClarificationState`
- `SseEvent` adds `{ type: "clarification"; event: ClarificationPayload }` and `done` becomes `{ type: "done"; awaiting_clarification?: boolean }`

- [ ] **Step 1: Failing parse + card tests**

```ts
// parseSseClarification.test.ts
it("parses clarification event", async () => {
  const body = enc(`event: clarification\ndata: ${JSON.stringify({
    clarification_id: "c1", thread_id: "t1", question: "Q?",
    options: [{ id: "a", label: "A" }], allow_multiple: false,
    allow_free_text: true, status: "pending"
  })}\n\nevent: done\ndata: {"awaiting_clarification":true}\n\n`);
  const events = [];
  for await (const e of parseSseStream(body)) events.push(e);
  expect(events[0]?.type).toBe("clarification");
  expect(events[1]).toEqual({ type: "done", awaiting_clarification: true });
});
```

ClarificationCard test: mount with pending props, select option, click submit, emit `submit` with `{ selectedOptionIds, freeText }`.

- [ ] **Step 2: Implement types + parseSseStream updates**

When `done`, parse JSON: `yield { type: "done", awaiting_clarification: Boolean(data.awaiting_clarification) }`.

- [ ] **Step 3: Implement ClarificationCard.vue**

UnoCSS utilities; radio if `!allowMultiple` else checkbox; optional textarea if `allowFreeText`; submit disabled until ≥1 option or (free text allowed and non-empty). Emit `submit`. Read-only summary when `status === "answered"`. Dimmed when `cancelled`.

- [ ] **Step 4: ChatMessage.vue**

Show assistant row if `msg.clarification` present even without content. Render `<ClarificationCard>` under tool activity / above or below markdown. Emit `clarify` upward with payload + clarificationId.

Fix show condition:

```vue
<div v-else-if="streaming || msg.content || msg.thinking || msg.clarification" ...>
```

- [ ] **Step 5: Export + tests PASS**

Run: `cd packages/shared-ui && pnpm test` (or `npx vitest run`)

- [ ] **Step 6: Commit**

```bash
git add packages/shared-ui
git commit -m "feat: ClarificationCard and clarification SSE parsing"
```

---

### Task 6: FE wire-up (`useChat`, `useMessages`, `index.vue`)

**Files:**
- Modify: `fe/types/index.ts`
- Modify: `fe/composables/useChat.ts`
- Modify: `fe/composables/useMessages.ts`
- Modify: `fe/pages/index.vue`

**Interfaces:**
- `useChat().streamChat` yields `{ type: "clarification"; event }` and `{ type: "done"; awaiting_clarification?: boolean }`
- `useChat().answerClarification(threadId, clarificationId, body, { flowId })` → same AsyncGenerator as streamChat (resume SSE)
- `useMessages().attachClarification(payload)` / `markClarificationAnswered` / `cancelClarification`

- [ ] **Step 1: Extend types + useChat parsing**

Map clarification + done flag through `parseSseStream`.

`answerClarification`:

```ts
async function* answerClarification(
  threadId: string,
  clarificationId: string,
  body: { selected_option_ids: string[]; free_text?: string },
  options?: { flowId?: string },
): AsyncGenerator<ChatStreamEvent> {
  const flowId = options?.flowId ?? "default";
  const res = await apiFetch(
    `${config.public.apiBase}/v1/threads/${threadId}/clarifications/${clarificationId}?flow_id=${flowId}`,
    { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
  );
  // parse SSE same as streamChat
}
```

- [ ] **Step 2: useMessages helpers**

Attach clarification onto trailing assistant message (create empty assistant if needed). On new `addUserMessage`, if last assistant has `clarification.status === "pending"`, set `cancelled`.

- [ ] **Step 3: index.vue send loop**

On `clarification` event: `attachClarification`. On `done` with awaiting: keep `loading` false but **do not** pop empty assistant that only has clarification.

Card `@clarify` / `@submit` handler:
1. mark submitting
2. `for await (event of answerClarification(...))` handle message/tool/done like send
3. mark answered with selected ids

- [ ] **Step 4: Manual smoke checklist in commit message notes**

- [ ] **Step 5: Run FE tests**

Run: `cd fe && pnpm test`  
Run: `cd packages/shared-ui && pnpm test` (or vitest)

- [ ] **Step 6: Commit**

```bash
git add fe/types/index.ts fe/composables/useChat.ts fe/composables/useMessages.ts fe/pages/index.vue
git commit -m "feat: wire ClarificationCard into chat stream and resume"
```

---

### Task 7: End-to-end backend regression + docs touch

**Files:**
- Modify if needed: any flow that broke from tool list / SSE done payload
- Run full backend suite

- [ ] **Step 1: Run full backend tests**

Run: `cd backend && pytest -v`  
Fix failures (especially tests asserting `done` data `"{}"` exactly — update to accept `{}` or `{"awaiting_clarification": false}`).

- [ ] **Step 2: Fix `test_chat_sse_events` done assertions**

Clients that JSON.parse done data should tolerate empty object; update assertions:

```python
done = ...  # last done event
assert json.loads(done) in ({}, {"awaiting_clarification": False}) or "awaiting_clarification" in json.loads(done)
```

Prefer always emitting `done` with explicit boolean:

```python
yield {"event": "done", "data": json.dumps({"awaiting_clarification": bool(clar_events)})}
```

Update FE to treat missing as false.

- [ ] **Step 3: Commit**

```bash
git add backend/tests
git commit -m "test: align chat SSE done payload with clarification flag"
```

---

## Spec coverage checklist

| Spec requirement | Task |
|------------------|------|
| General `ask_question` tool | 2 |
| Hard-block via interrupt | 2, 3 |
| ClarificationService pending store | 1 |
| SSE `clarification` + `done.awaiting_clarification` | 3 |
| Answer API + resume SSE | 4 |
| One pending / reject second | 1 |
| Cancel on new message | 3 |
| Keep web_search intent | (untouched) |
| ClarificationCard UI | 5 |
| FE wire-up | 6 |
| Backend + FE tests | 1–7 |

## Placeholder / consistency notes

- `clarification_id` === LangChain `tool_call_id` everywhere.
- Checkpoint `thread_id` format remains `{flow_id}:{client_thread_id}` via existing helpers.
- `Command(resume=...)` payload must be JSON-serializable dict matching what `ask_question` expects after interrupt.
- Pending registration: tool creates pending; Task 3 SSE helper is idempotent backup if interrupted state is observed without a service row (e.g. process restart with checkpointer-only interrupt).

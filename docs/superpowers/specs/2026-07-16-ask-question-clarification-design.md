# AskQuestion Clarification Design

**Date:** 2026-07-16  
**Status:** Approved (pending file review)

## Problem

Current `intent` (`classify_web_search_intent`) only returns a silent boolean for web search. When unsure it prefers `false` and never asks the user. Tool docstrings suggest "ask clarifying questions," but there is no graph mechanism, SSE event, or frontend UI for structured clarification. Ambiguous or high-stakes choices (e.g. whether to web-search, which entity/parameter) can proceed incorrectly or stall without a clear resume path.

## Goal

Add a Cursor-style **AskQuestion** capability:

- Agent calls an `ask_question` tool with a structured multiple-choice question.
- Execution **hard-blocks** until the user answers (no dependent tools / final answer while pending).
- Frontend renders an interactive **ClarificationCard** in the chat stream.
- After submit, the graph resumes with the answer as a `ToolMessage`, then continues ReAct.

Web-search preference is one use case of this general tool, not a separate intent gate.

## Non-Goals (V1)

- Non-blocking clarification (Cursor 2.4 "continue while waiting") — deferred.
- Multiple concurrent pending clarifications in one turn.
- Replacing `classify_web_search_intent` (keep as silent default).
- Forcing AskQuestion onto linear no-tool workflows.
- Confidence-threshold classifiers or a mandatory pre-message clarification node.
- Dedicated DB tables beyond checkpointer / thread-scoped store.
- Evaluating whether the LLM asks "at the right time" (prompt/eval later).

## Decisions

| Topic | Choice |
|-------|--------|
| Scope | General AskQuestion tool; web-search is one usage |
| Control flow | Hard block via LangGraph interrupt / stop ReAct tool loop |
| UX | Structured single/multi-select card + optional free text |
| Intent binary | Keep `classify_web_search_intent`; silent default only |
| Mount | `build_general_tools()` and workflows that use those tools |
| FE | Same iteration as backend (ClarificationCard + SSE + submit API) |
| Pending + new user message | Cancel old pending clarification; start new turn |

## Architecture

```text
User message → prepare (existing web_search intent) → ReAct
                │
                ├─ normal tools → execute → continue loop
                │
                └─ ask_question
                        │
                        ▼
              ClarificationService creates pending
              SSE: clarification (question + options)
              graph interrupt — STOP further tools / final answer
                        │
                        │  FE ClarificationCard
                        ▼
              POST /v1/threads/{thread_id}/clarifications/{id}
                        │
                        ▼
              resume → ToolMessage(answer, tool_call_id=id)
              ReAct continues (search / compute / reply)
```

**Execution guarantee:** After `ask_question`, the current turn must not schedule other tools or emit a final user-facing answer until resume. Unanswered clarification means dependent steps do not run.

## Components

### Backend

| Unit | Responsibility |
|------|----------------|
| `ask_question` tool | Register pending + trigger interrupt; schema below |
| `ClarificationService` | CRUD pending/answered/cancelled keyed by `thread_id` + `clarification_id` (`tool_call_id`) |
| Chat SSE | Emit `clarification`, then `done` with `{ "awaiting_clarification": true }` so FE keeps the card interactive and does not treat the turn as a finished assistant reply |
| Resume path | Validate answer → LangGraph `interrupt` resume (`Command(resume=...)`) → inject `ToolMessage`; open a follow-up SSE stream (same `thread_id`) for continued tokens |

### Tool input schema

```json
{
  "question": "需要联网查询最新股价吗？",
  "options": [
    {"id": "yes", "label": "需要联网"},
    {"id": "no", "label": "不用，按已有知识答"}
  ],
  "allow_multiple": false,
  "allow_free_text": true
}
```

V1 requires at least one option.

### SSE `clarification`

```json
{
  "clarification_id": "call_xxx",
  "thread_id": "...",
  "question": "...",
  "options": [{"id": "yes", "label": "..."}],
  "allow_multiple": false,
  "allow_free_text": true,
  "status": "pending"
}
```

### Answer API

`POST /v1/threads/{thread_id}/clarifications/{clarification_id}`

```json
{
  "selected_option_ids": ["yes"],
  "free_text": "只要今天的收盘价"
}
```

| Response | When |
|----------|------|
| 200 | Accepted; graph resumed |
| 400 | Invalid option ids / multi-select violation |
| 404 | Unknown id or wrong thread |
| 409 | Already answered |

### Storage (V1)

Thread-scoped pending state in checkpointer / in-process store aligned with existing MemorySaver or Postgres checkpointer. No new business table unless resume payloads cannot fit.

### Frontend (required in V1)

| Piece | Responsibility |
|-------|----------------|
| `ChatStreamEvent` | Add `clarification`; extend `done` with optional `awaiting_clarification` |
| `useChat` / `useMessages` | Apply SSE; hold pending card; on submit call answer API then subscribe to resume SSE |
| `ClarificationCard` | Question, radio/checkbox options, optional free-text, Submit |
| Chat surfaces | Same Agent chat surfaces that already render tool activity (`shared-ui` + desktop Agent chat / WorkflowRun step chat as applicable) |

**Card states:** `pending` → `submitting` → `answered` (read-only summary) | `cancelled`.

**Visual:** UnoCSS; one interactive card embedded in the message stream (not a dashboard). Match existing bubble rhythm and tool-activity patterns where helpful.

**New user message while pending:** Cancel and dismiss unanswered card (matches backend cancel rule).

## Data flow

1. `POST /v1/chat` starts ReAct.
2. Model calls `ask_question` → pending + SSE `clarification` → interrupt → `done` (`awaiting_clarification: true`).
3. User submits ClarificationCard → answer API (200) → FE opens resume SSE on the same `thread_id`.
4. Resume injects `ToolMessage` with serialized answer (`selected_option_ids`, labels, `free_text`).
5. Model continues; may call web search / other tools; streams `message` → normal `done` (no awaiting flag).

**One pending clarification per turn (V1):** If the model emits multiple `ask_question` calls, accept the first; others return a tool error ("clarification already pending").

## Error handling

| Case | Behavior |
|------|----------|
| Invalid options / single-select overflow | 400; no resume |
| Missing clarification / wrong thread | 404 |
| Duplicate submit | 409 |
| New chat message while pending | Cancel old pending; new turn proceeds |
| Resume / checkpoint failure | 500 with clear error; FE shows retry / rephrase |
| `web_search_enabled=false` | Silent intent stays false; AskQuestion still available for other questions |
| LLM never asks | No hard gate; rely on tool description (same philosophy as today's tool docstrings, but now a real tool) |

## Testing

### Backend (`pytest`)

- Service: create pending, validate answer, 409 on duplicate.
- Graph: after `ask_question`, no further tools until resume; resume yields `ToolMessage` and can continue.
- SSE: `clarification` event emitted; after answer, same thread streams further `message`.
- New message cancels pending.

### Frontend (`pnpm test`)

- ClarificationCard state transitions and submit payload.
- SSE handler attaches pending card; cancel on new send.
- Light component test for selection + optional free text.

Do not unit-test live LLM timing of when to ask (mock `tool_calls`).

## Relationship to existing intent

`prepare` → `classify_web_search_intent` remains the silent default path for `use_web_search`. When the agent needs an explicit user choice about search (or any other parameter), it calls `ask_question` and hard-blocks. V1 does not add a third `uncertain` enum to the intent classifier.

## Out of scope follow-ups

- Non-blocking Q&A with background work while waiting.
- Parallel multi-question batches in one turn.
- Extending AskQuestion to every flow_id including no-tool graphs.
- Product analytics / Langfuse eval for clarification rate.

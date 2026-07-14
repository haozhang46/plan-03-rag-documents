# Desktop JS Agent — Design Spec

**Status:** Approved — 2026-06-16

## 1. Purpose

Replace Python `app.desktop` sidecar with **LangGraph.js ReAct** running in **Electron main**. Desktop no longer requires Python/venv. Cloud `backend/` remains Python.

## 2. Architecture

```text
Renderer → POST :8765/v1/chat (SSE)
Electron Main
  agent/server.ts      HTTP + SSE
  agent/agentService.ts createReactAgent + MemorySaver
  agent/tools.ts       @langchain/core tools
  executor/tools.ts    git/shell/read (direct call, no :17351)
```

## 3. Decisions

| Topic | Choice |
|-------|--------|
| Runtime | Electron main (not renderer) |
| LLM | DeepSeek via `@langchain/openai` + baseURL |
| Graph | `@langchain/langgraph/prebuilt` `createReactAgent` |
| Checkpoint | `MemorySaver`, thread_id `general-react:{id}` |
| max iterations | `recursionLimit: 25` |
| Python sidecar | Removed from desktop |

## 4. API (unchanged for renderer)

- `POST /v1/chat` — SSE message / tool_start / tool_end / done
- `GET /health`
- `GET /v1/health/deepseek`

## 5. Out of scope

- Sharing graphs with Python backend
- Skill registry loading (V1 fixed system prompt)

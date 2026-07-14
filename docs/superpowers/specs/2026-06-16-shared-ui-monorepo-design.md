# Shared UI Monorepo Extraction — Design Spec

**Status:** Approved — 2026-06-16

## 1. Purpose

Expand `@agent-flow/shared-ui` with portable chat hooks and SSE streaming factory. `fe/` and `desktop/` keep their own pages and app-specific composables (threads, auth, IPC).

## 2. Decisions

| Topic | Choice |
|-------|--------|
| Package | Expand `@agent-flow/shared-ui` only (no rename) |
| Shared scope | C: `useMessages`, `parseSseStream`, `createChatStream`, `useChatSend` |
| Not shared | `useThreads`, auth, RAG, Electron IPC, Nuxt config |
| Desktop | Own `pages/` layout; not reuse `fe/pages` |

## 3. API

### createChatStream

App injects `postChat(req) => Response`. Factory yields `ChatResponseChunk` from SSE message events; optional `onEvent` for tool_start/end.

### useChatSend

Wires `useMessages` + stream loop + loading. Optional `afterSend` hook (fe uses for title update).

## 4. App boundaries

- **fe:** thin `useChat` wrapping `createChatStream` + `useApiFetch`
- **desktop:** thin `useLocalChat`, `useDesktopThreads`, `pages/Chat.vue`, `pages/Settings.vue`

## 5. Out of scope

- `ToolStatusBadge` UI (optional follow-up)
- Shared `useThreads`

# Auto Thread Title — Design Spec

**Status:** Approved — 2026-06-21

**Goal:** Desktop chat list items get LLM-generated titles after the first conversation turn, with manual rename support and no overwrite once the user edits.

## 1. Problem

| Surface | Today | Issue |
|---------|-------|-------|
| Chat page | First user message text (60 chars) as title | Long or command-heavy messages produce unreadable sidebar labels |
| WorkflowRun Step/Free | Stays `"New Chat"` | No title update at all on send |

Users need concise, meaningful thread names like ChatGPT without manual effort.

## 2. Decisions

| Topic | Choice |
|-------|--------|
| Scope | Desktop all: Chat page + WorkflowRun Step + Free chat |
| Trigger | After first assistant stream completes (1 user + 1 assistant message) |
| Generation | Sidecar LLM call (DeepSeek, non-streaming) via dedicated API |
| Manual rename | Double-click sidebar item → inline edit; sets `titleSource: "user"` |
| Auto overwrite | Never when `titleSource === "user"` |
| Failure | Keep preview title; no UI error |

## 3. Data model

Extend `ChatThreadMeta` (`desktop/electron/chatMemory/types.ts`):

```typescript
export type TitleSource = "default" | "preview" | "auto" | "user";

export interface ChatThreadMeta {
  // ...existing fields
  titleSource?: TitleSource;
}
```

| `titleSource` | Meaning |
|---------------|---------|
| `default` | New thread (`"New Chat"`) |
| `preview` | Temporary first-message truncation |
| `auto` | LLM-generated |
| `user` | User renamed — skip auto generation |

**Migration:** Missing field → infer `preview` if `title !== "New Chat"`, else `default`.

## 4. Flow

```text
createThread     → title="New Chat", titleSource="default"
first user send  → title=truncate(userText, 60), titleSource="preview"
stream completes → if exactly 1 user + 1 assistant AND titleSource ∈ {default, preview}
                 → POST /v1/chat-memory/threads/:id/generate-title
                 → title=LLM summary, titleSource="auto"
user renames     → PATCH { title, titleSource: "user" }
```

## 5. API

### POST `/v1/chat-memory/threads/:id/generate-title?scope=...`

- Loads thread messages from disk
- Requires ≥ 1 user message; uses first user + first assistant content
- Calls `generateThreadTitle(messages, apiKey)` in main process
- Writes `{ title, titleSource: "auto" }` to `meta.json`
- Returns updated `ChatThreadMeta`
- **409** if `titleSource === "user"`
- **404** if thread not found

### PATCH `/v1/chat-memory/threads/:id` (extend)

- Accept optional `titleSource` in body alongside `title`
- When client sends manual rename: `{ title, titleSource: "user" }`

## 6. LLM module

`desktop/electron/chatMemory/generateTitle.ts`:

- Prompt: generate 3–8 word title summarizing the conversation opener; no quotes or trailing punctuation; match user message language
- Model: existing DeepSeek via `ChatOpenAI` non-streaming, `temperature: 0.3`
- Output: trim, slice to 60 chars max
- Throws on empty LLM response (caller keeps preview title)

## 7. Frontend

### `useAutoThreadTitle(memory)`

- `setPreviewTitle(threadId, userText)` — on first message send
- `maybeGenerateTitle(threadId)` — after stream; checks message count + `titleSource`; calls generate-title API; updates local `threads` ref

### Integration points

- `desktop/src/pages/Chat.vue` — replace raw `updateTitle(threadId, text)` with preview + maybeGenerate
- `desktop/src/pages/WorkflowRun.vue` — add preview + maybeGenerate to `onStepSend` / `onFreeSend`

### `ChatThreadSidebar.vue`

- Double-click thread item → inline `<input>`; Enter saves via `rename` emit; Esc cancels
- Parent calls `updateTitle(id, title, { titleSource: "user" })`

## 8. Error handling

- LLM / network failure during generate-title: silent; sidebar keeps preview title
- Missing API key: generate-title returns 503; keep preview title
- Only first turn triggers generation; subsequent messages never re-title

## 9. Testing

| Area | Tests |
|------|-------|
| `generateTitle.ts` | Mock LLM; truncates; handles empty |
| `service.ts` | `titleSource` patch; migration inference |
| `server.ts` | generate-title route; 409 for user source |
| `useAutoThreadTitle` | Skips when user/auto; calls API on first turn |
| `ChatThreadSidebar` | Double-click edit emits rename |

Run: `cd desktop && pnpm test`

## 10. Out of scope

- Web frontend (`fe/` sessions)
- Re-titling on later turns
- Title generation during plan-approval flows before assistant message exists

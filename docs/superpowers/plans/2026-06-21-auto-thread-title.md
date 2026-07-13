# Auto Thread Title Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** LLM-generate concise chat thread titles on Desktop after the first conversation turn, with preview titles on send and manual rename in the sidebar.

**Architecture:** Extend `ChatThreadMeta` with `titleSource`; add `generateTitle.ts` + sidecar `POST .../generate-title`; centralize client logic in `useAutoThreadTitle`; wire Chat.vue and WorkflowRun.vue; add inline rename to `ChatThreadSidebar`.

**Spec:** `docs/superpowers/specs/2026-06-21-auto-thread-title-design.md`

**Tech Stack:** Electron sidecar, LangChain ChatOpenAI (DeepSeek), Vue 3 composables, Vitest

---

### Task 1: titleSource data model + service

**Files:**
- Modify: `desktop/electron/chatMemory/types.ts`
- Modify: `desktop/electron/chatMemory/service.ts`
- Modify: `desktop/tests/chatMemory/service.test.ts`

- [ ] **Step 1: Write failing tests for titleSource**

Add to `service.test.ts`:

```typescript
it("sets titleSource on create and patch", async () => {
  const t = await createThread(tmp, { scope: "app", title: "New Chat" });
  expect(t.titleSource).toBe("default");

  const updated = await updateThreadMeta(
    tmp,
    { scope: "app", threadId: t.id },
    { title: "Hello world", titleSource: "preview" },
  );
  expect(updated.titleSource).toBe("preview");
  expect(updated.title).toBe("Hello world");
});

it("infers titleSource when missing from disk", async () => {
  const t = await createThread(tmp, { scope: "app", title: "Old title" });
  const metaPath = /* read meta file, delete titleSource field, write back */;
  const loaded = await loadThread(tmp, { scope: "app", threadId: t.id });
  expect(loaded.meta.titleSource).toBe("preview");
});
```

- [ ] **Step 2: Run test — expect FAIL**

Run: `cd desktop && pnpm test tests/chatMemory/service.test.ts`

- [ ] **Step 3: Implement**

In `types.ts` add `TitleSource` and optional `titleSource` on `ChatThreadMeta`.

In `service.ts`:
- `createThread`: set `titleSource: input.title && input.title !== "New Chat" ? "preview" : "default"`
- `updateThreadMeta`: accept `titleSource` in patch
- `readMeta`: if `titleSource` missing, infer `preview` when `title !== "New Chat"` else `default`

- [ ] **Step 4: Run tests — expect PASS**

---

### Task 2: generateThreadTitle LLM module

**Files:**
- Create: `desktop/electron/chatMemory/generateTitle.ts`
- Create: `desktop/tests/chatMemory/generateTitle.test.ts`

- [ ] **Step 1: Write failing test**

```typescript
import { describe, expect, it, vi } from "vitest";
import { generateThreadTitle } from "../../electron/chatMemory/generateTitle";

describe("generateThreadTitle", () => {
  it("returns trimmed title from LLM", async () => {
    const mockInvoke = vi.fn().mockResolvedValue({ content: "  Fix login bug  " });
    const title = await generateThreadTitle(
      [
        { role: "user", content: "My app login fails" },
        { role: "assistant", content: "Let me check the auth flow." },
      ],
      "fake-key",
      { invoke: mockInvoke },
    );
    expect(title).toBe("Fix login bug");
  });

  it("truncates to 60 chars", async () => {
    const long = "A".repeat(80);
    const mockInvoke = vi.fn().mockResolvedValue({ content: long });
    const title = await generateThreadTitle(
      [{ role: "user", content: "hi" }],
      "fake-key",
      { invoke: mockInvoke },
    );
    expect(title.length).toBeLessThanOrEqual(60);
  });
});
```

- [ ] **Step 2: Run test — expect FAIL**

- [ ] **Step 3: Implement `generateTitle.ts`**

Export `generateThreadTitle(messages, apiKey, deps?)` with injectable `invoke` for tests. Build prompt from first user + first assistant messages. Use ChatOpenAI non-streaming pattern from `agentService.ts`.

- [ ] **Step 4: Run tests — expect PASS**

---

### Task 3: Sidecar generate-title route + PATCH titleSource

**Files:**
- Modify: `desktop/electron/agent/server.ts`
- Create: `desktop/tests/agent/chatMemoryGenerateTitle.test.ts` (or extend existing server test)

- [ ] **Step 1: Write failing route test**

Test POST `/v1/chat-memory/threads/:id/generate-title`:
- 200 with mocked generateThreadTitle
- 409 when titleSource is user
- 503 when no API key

- [ ] **Step 2: Run test — expect FAIL**

- [ ] **Step 3: Implement route**

Add regex match before existing thread handler:

`POST /v1/chat-memory/threads/:id/generate-title`

- parse scope query
- load thread; check titleSource !== "user"
- get API key from settings; 503 if missing
- call generateThreadTitle; updateThreadMeta with title + titleSource auto
- Extend PATCH handler to accept `titleSource` string enum

- [ ] **Step 4: Run tests — expect PASS**

---

### Task 4: useAutoThreadTitle composable + useChatMemory

**Files:**
- Create: `desktop/src/composables/useAutoThreadTitle.ts`
- Modify: `desktop/src/composables/useChatMemory.ts`
- Create: `desktop/tests/composables/useAutoThreadTitle.test.ts`

- [ ] **Step 1: Write failing composable tests**

Test `shouldGenerateTitle(messages, meta)` and `truncatePreview(text)`.

- [ ] **Step 2: Run test — expect FAIL**

- [ ] **Step 3: Implement**

`useAutoThreadTitle(memory)` returns:
- `setPreviewTitle(threadId, userText)` → PATCH title + titleSource preview (only if titleSource is default/preview/undefined)
- `maybeGenerateTitle(threadId)` → if messages.length === 2 (user+assistant) and titleSource not user/auto → POST generate-title → update threads ref

Extend `useChatMemory.updateTitle` to accept optional `{ titleSource?: TitleSource }`.

- [ ] **Step 4: Run tests — expect PASS**

---

### Task 5: Wire Chat.vue + WorkflowRun.vue

**Files:**
- Modify: `desktop/src/pages/Chat.vue`
- Modify: `desktop/src/pages/WorkflowRun.vue`

- [ ] **Step 1: Update Chat.vue onSend**

Replace `await updateTitle(threadId, text)` with:
```typescript
await autoTitle.setPreviewTitle(threadId, text);
// after send() completes:
await autoTitle.maybeGenerateTitle(threadId);
```

- [ ] **Step 2: Update WorkflowRun onStepSend / onFreeSend**

After `addUserMessage`, call `setPreviewTitle`.
After `consumeChatStream`, call `maybeGenerateTitle`.

- [ ] **Step 3: Manual smoke — no automated test required**

Run: `cd desktop && pnpm test` — all existing tests pass

---

### Task 6: ChatThreadSidebar inline rename

**Files:**
- Modify: `desktop/src/components/chat/ChatThreadSidebar.vue`
- Modify: `desktop/src/pages/Chat.vue` (handle rename emit)
- Modify: `desktop/src/pages/WorkflowRun.vue` (handle rename emit)
- Modify: `desktop/tests/components/ChatThreadSidebar.test.ts`

- [ ] **Step 1: Write failing test**

Double-click item → input visible → Enter emits `rename` with id + title.

- [ ] **Step 2: Run test — expect FAIL**

- [ ] **Step 3: Implement inline edit UI**

State: `editingId: string | null`. Double-click sets editing. Enter emits `rename`. Esc cancels.

Parents: `@rename="(id, title) => updateTitle(id, title, { titleSource: 'user' })"`

- [ ] **Step 4: Run tests — expect PASS**

Run: `cd desktop && pnpm test`

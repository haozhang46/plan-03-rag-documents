import { describe, it, expect, vi, beforeEach } from "vitest";
import { useChat } from "../composables/useChat";

function sseBody(chunks: string[]): ReadableStream<Uint8Array> {
  const enc = new TextEncoder();
  let i = 0;
  return new ReadableStream({
    pull(controller) {
      if (i < chunks.length) {
        controller.enqueue(enc.encode(chunks[i++]));
      } else {
        controller.close();
      }
    },
  });
}

describe("useChat clarification", () => {
  beforeEach(() => {
    vi.stubGlobal("useRuntimeConfig", () => ({
      public: { apiBase: "http://localhost:8000" },
    }));
  });

  it("streamChat yields clarification and done.awaiting_clarification", async () => {
    const clarPayload = {
      clarification_id: "c1",
      thread_id: "t1",
      question: "Q?",
      options: [{ id: "a", label: "A" }],
      allow_multiple: false,
      allow_free_text: false,
      status: "pending",
    };
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      body: sseBody([
        `event: clarification\ndata: ${JSON.stringify(clarPayload)}\n\n`,
        `event: done\ndata: ${JSON.stringify({ awaiting_clarification: true })}\n\n`,
      ]),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { streamChat } = useChat();
    const events = [];
    for await (const e of streamChat("t1", "hello")) {
      events.push(e);
    }

    expect(events[0]).toEqual({ type: "clarification", event: clarPayload });
    expect(events[1]).toEqual({ type: "done", awaiting_clarification: true });
  });

  it("answerClarification POSTs resume and parses SSE", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      body: sseBody([
        `event: message\ndata: ${JSON.stringify({ content: "ok" })}\n\n`,
        `event: done\ndata: ${JSON.stringify({ awaiting_clarification: false })}\n\n`,
      ]),
    });
    vi.stubGlobal("fetch", fetchMock);

    const { answerClarification } = useChat();
    const events = [];
    for await (const e of answerClarification(
      "t1",
      "c1",
      { selected_option_ids: ["yes"], free_text: "note" },
      { flowId: "default" },
    )) {
      events.push(e);
    }

    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/v1/threads/t1/clarifications/c1?flow_id=default",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          selected_option_ids: ["yes"],
          free_text: "note",
        }),
      }),
    );
    expect(events[0]).toEqual({ type: "message", content: "ok", citations: undefined });
    expect(events[1]).toEqual({ type: "done", awaiting_clarification: false });
  });
});

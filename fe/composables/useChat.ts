import { parseSseStream } from "@agent-flow/shared-ui";
import type { ChatStreamEvent } from "~/types";
import { useApiFetch } from "~/composables/useApiFetch";

export function useChat() {
  const config = useRuntimeConfig();
  const { apiFetch } = useApiFetch();

  async function* mapSseToChatEvents(
    body: ReadableStream<Uint8Array>,
  ): AsyncGenerator<ChatStreamEvent> {
    for await (const event of parseSseStream(body)) {
      switch (event.type) {
        case "message":
          yield {
            type: "message",
            content: event.chunk.content ?? "",
            citations: event.chunk.citations,
          };
          break;
        case "thinking":
          yield {
            type: "thinking",
            content: event.chunk.content ?? "",
          };
          break;
        case "trace":
          yield { type: "trace", event: event.event };
          break;
        case "usage":
          yield { type: "usage", event: event.event };
          break;
        case "tool_start":
          yield {
            type: "tool_start",
            event: {
              call_id: event.event.call_id ?? "",
              name: event.event.name ?? "unknown",
              input: event.event.input,
            },
          };
          break;
        case "tool_end":
          yield {
            type: "tool_end",
            event: {
              call_id: event.event.call_id ?? "",
              name: event.event.name ?? "unknown",
              output: event.event.output,
            },
          };
          break;
        case "clarification":
          yield { type: "clarification", event: event.event };
          break;
        case "done":
          yield {
            type: "done",
            awaiting_clarification: event.awaiting_clarification,
          };
          break;
      }
    }
  }

  async function* streamChat(
    threadId: string,
    message: string,
    options?: {
      flowId?: string;
      skillNames?: string[];
      documentIds?: string[];
      datasetIds?: string[];
    },
  ): AsyncGenerator<ChatStreamEvent> {
    const body: Record<string, unknown> = {
      flow_id: options?.flowId ?? "default",
      thread_id: threadId,
      message,
    };
    if (options?.skillNames?.length) body.skill_names = options.skillNames;
    if (options?.documentIds?.length) body.document_ids = options.documentIds;
    if (options?.datasetIds?.length) body.dataset_ids = options.datasetIds;

    const res = await apiFetch(`${config.public.apiBase}/v1/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (!res.ok || !res.body) {
      throw new Error(`Chat request failed: ${res.status}`);
    }

    yield* mapSseToChatEvents(res.body);
  }

  async function* answerClarification(
    threadId: string,
    clarificationId: string,
    body: { selected_option_ids: string[]; free_text?: string },
    options?: { flowId?: string },
  ): AsyncGenerator<ChatStreamEvent> {
    const flowId = options?.flowId ?? "default";
    const res = await apiFetch(
      `${config.public.apiBase}/v1/threads/${threadId}/clarifications/${clarificationId}?flow_id=${flowId}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    );

    if (!res.ok || !res.body) {
      throw new Error(`Clarification resume failed: ${res.status}`);
    }

    yield* mapSseToChatEvents(res.body);
  }

  return { streamChat, answerClarification };
}

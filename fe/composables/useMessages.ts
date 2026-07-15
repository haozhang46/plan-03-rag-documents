import { computed, ref, watch, type Ref } from "vue";
import { useApiFetch } from "~/composables/useApiFetch";
import type {
  ChatMessage,
  ClarificationPayload,
  ToolEvent,
} from "@agent-flow/shared-ui";
import {
  upsertToolStart,
  applyToolEnd as mergeToolEnd,
} from "@agent-flow/shared-ui";

function payloadToClarificationState(payload: ClarificationPayload) {
  return {
    clarificationId: payload.clarification_id,
    threadId: payload.thread_id,
    question: payload.question,
    options: payload.options,
    allowMultiple: payload.allow_multiple,
    allowFreeText: payload.allow_free_text,
    status: payload.status,
  };
}

export function useMessages(threadId: Ref<string | null>) {
  const config = useRuntimeConfig();
  const { apiFetch } = useApiFetch();
  const messages = ref<ChatMessage[]>([]);
  const loading = ref(false);

  const storageKey = computed(() => `messages:${threadId.value}`);

  function load() {
    if (!threadId.value) return;
    try {
      const raw = localStorage.getItem(storageKey.value);
      if (raw) messages.value = JSON.parse(raw);
      else messages.value = [];
    } catch {
      messages.value = [];
    }
  }

  function save() {
    if (!threadId.value) return;
    localStorage.setItem(storageKey.value, JSON.stringify(messages.value));
  }

  watch(threadId, () => load(), { immediate: true });

  function cancelPendingOnLastAssistant() {
    const last = messages.value[messages.value.length - 1];
    const status = last?.clarification?.status;
    if (
      last?.role === "assistant" &&
      (status === "pending" || status === "submitting")
    ) {
      last.clarification = { ...last.clarification!, status: "cancelled" };
    }
  }

  function addUserMessage(content: string, attachments?: string[]) {
    cancelPendingOnLastAssistant();
    messages.value.push({ role: "user", content, attachments });
    save();
  }

  function ensureAssistantShell() {
    const last = messages.value[messages.value.length - 1];
    if (last?.role !== "assistant") {
      messages.value.push({ role: "assistant", content: "", toolRuns: [] });
    } else if (!last.toolRuns) {
      last.toolRuns = [];
    }
  }

  function attachClarification(payload: ClarificationPayload) {
    ensureAssistantShell();
    const last = messages.value[messages.value.length - 1]!;
    last.clarification = payloadToClarificationState(payload);
    save();
  }

  function findClarification(clarificationId: string) {
    for (let i = messages.value.length - 1; i >= 0; i--) {
      const msg = messages.value[i]!;
      if (msg.clarification?.clarificationId === clarificationId) {
        return msg;
      }
    }
    return undefined;
  }

  function markClarificationSubmitting(clarificationId: string) {
    const msg = findClarification(clarificationId);
    if (!msg?.clarification) return;
    // Sticky cancel: do not revive a cancelled card.
    if (msg.clarification.status === "cancelled") return;
    msg.clarification = { ...msg.clarification, status: "submitting" };
    save();
  }

  function markClarificationPending(clarificationId: string) {
    const msg = findClarification(clarificationId);
    if (!msg?.clarification) return;
    // Only from submitting/pending; ignore cancelled/answered (race after cancel).
    if (
      msg.clarification.status !== "submitting" &&
      msg.clarification.status !== "pending"
    ) {
      return;
    }
    msg.clarification = { ...msg.clarification, status: "pending" };
    save();
  }

  function markClarificationAnswered(
    clarificationId: string,
    selectedOptionIds: string[],
    freeText?: string,
  ) {
    const msg = findClarification(clarificationId);
    if (!msg?.clarification) return;
    // Sticky cancel: late resume success must not overwrite cancel.
    if (msg.clarification.status === "cancelled") return;
    msg.clarification = {
      ...msg.clarification,
      status: "answered",
      selectedOptionIds,
      ...(freeText !== undefined ? { freeText } : {}),
    };
    save();
  }

  function cancelClarification() {
    cancelPendingOnLastAssistant();
    save();
  }

  function applyToolStart(event: ToolEvent) {
    if (!event || typeof event !== "object") return;
    ensureAssistantShell();
    const last = messages.value[messages.value.length - 1]!;
    last.toolRuns = upsertToolStart(last.toolRuns ?? [], event);
    save();
  }

  function applyToolEnd(event: ToolEvent) {
    if (!event || typeof event !== "object") return;
    ensureAssistantShell();
    const last = messages.value[messages.value.length - 1]!;
    last.toolRuns = mergeToolEnd(last.toolRuns ?? [], event);
    save();
  }

  function addAssistantChunk(content: string, citations?: string[]) {
    ensureAssistantShell();
    const idx = messages.value.length - 1;
    const last = messages.value[idx]!;
    messages.value[idx] = {
      ...last,
      content: last.content + content,
      ...(citations ? { citations } : {}),
    };
    save();
  }

  function addThinkingChunk(content: string) {
    ensureAssistantShell();
    const idx = messages.value.length - 1;
    const last = messages.value[idx]!;
    messages.value[idx] = {
      ...last,
      thinking: (last.thinking || "") + content,
    };
    save();
  }

  async function loadFromApi(flowId: string = "default") {
    const tid = threadId.value;
    if (!tid) return false;
    try {
      const url = `${config.public.apiBase}/v1/threads/${encodeURIComponent(tid)}/messages?flow_id=${encodeURIComponent(flowId)}`;
      const res = await apiFetch(url);
      if (!res.ok) return false;
      const data: Array<{
        role: string;
        content: string;
        thinking?: string;
        toolRuns?: ChatMessage["toolRuns"];
        citations?: string[];
        clarification?: ChatMessage["clarification"];
      }> = await res.json();
      // Checkpoint is source of truth when it has messages; keep local on empty
      // (MemorySaver / no history) so refresh does not wipe UI cache.
      if (data.length > 0) {
        messages.value = data.map((m) => ({
          role: m.role as "user" | "assistant",
          content: m.content,
          ...(m.thinking ? { thinking: m.thinking } : {}),
          ...(m.toolRuns?.length ? { toolRuns: m.toolRuns } : {}),
          ...(m.citations?.length ? { citations: m.citations } : {}),
          ...(m.clarification ? { clarification: m.clarification } : {}),
        }));
        save();
        return true;
      }
      return false;
    } catch {
      return false;
    }
  }

  return {
    messages,
    loading,
    load,
    addUserMessage,
    addAssistantChunk,
    addThinkingChunk,
    applyToolStart,
    applyToolEnd,
    attachClarification,
    markClarificationSubmitting,
    markClarificationPending,
    markClarificationAnswered,
    cancelClarification,
    loadFromApi,
  };
}

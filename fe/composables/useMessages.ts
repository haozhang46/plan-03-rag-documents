import { computed, ref, watch, type Ref } from "vue";
import { useApiFetch } from "~/composables/useApiFetch";
import type { ChatMessage, ToolEvent } from "@agent-flow/shared-ui";
import {
  upsertToolStart,
  applyToolEnd as mergeToolEnd,
} from "@agent-flow/shared-ui";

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

  function addUserMessage(content: string, attachments?: string[]) {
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
    if (!tid) return;
    try {
      const url = `${config.public.apiBase}/v1/threads/${encodeURIComponent(tid)}/messages?flow_id=${encodeURIComponent(flowId)}`;
      const res = await apiFetch(url);
      if (!res.ok) return;
      const data: Array<{ role: string; content: string }> = await res.json();
      if (data.length > 0) {
        // Merge: prefer API data if it has more messages
        if (data.length >= messages.value.length) {
          messages.value = data.map((m) => ({
            role: m.role as "user" | "assistant",
            content: m.content,
          }));
        }
      }
    } catch {
      // API unavailable, keep localStorage data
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
    loadFromApi,
  };
}

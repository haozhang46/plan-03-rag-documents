<template>
  <div class="flex flex-1 min-h-0">
    <!-- sidebar -->
    <aside class="w-64 bg-white dark:bg-gray-800 border-r border-gray-200 dark:border-gray-700 flex flex-col flex-shrink-0">
      <DebugToolbar
        :flows="flows"
        :flow-id="flowId"
        :skills="skills"
        :selected-names="selectedSkillNames"
        :error="flowsError || skillsError"
        @flow-change="saveFlowId"
        @toggle-skill="toggleSkill"
      />
      <div class="p-4 border-b border-gray-200 dark:border-gray-700">
        <button class="btn-primary w-full" @click="newChat">+ New Chat</button>
      </div>
      <div class="flex-1 overflow-y-auto min-h-0">
        <div
          v-for="t in threads"
          :key="t.id"
          class="px-3 py-1 flex items-center gap-1 group"
        >
          <button
            class="flex-shrink-0 w-6 h-6 text-sm"
            :class="t.starred ? 'text-yellow-500' : 'text-gray-300 hover:text-yellow-400'"
            :title="t.starred ? 'Unstar' : 'Star'"
            @click.stop="toggleStar(t.id)"
          >
            ★
          </button>
          <button
            class="flex-1 min-w-0 text-left px-2 py-2 rounded-lg text-sm truncate"
            :class="activeThreadId === t.id ? 'bg-blue-100 dark:bg-blue-900' : 'hover:bg-gray-100 dark:hover:bg-gray-700'"
            @click="selectThread(t.id)"
          >
            {{ t.title }}
          </button>
          <button
            class="flex-shrink-0 w-6 h-6 text-gray-400 hover:text-red-500 opacity-0 group-hover:opacity-100 text-sm"
            title="Delete"
            @click.stop="deleteThread(t.id)"
          >
            ×
          </button>
        </div>
      </div>

      <RagDatasetPanel
        :datasets="datasets"
        :selected-ids="selectedDatasetIds"
        :loading="datasetsLoading"
        :error="datasetsError"
        @refresh="refreshDatasets"
        @toggle-selected="toggleDataset"
        @select-all="selectAllDatasets"
        @clear-selection="clearDatasetSelection"
      />
    </aside>

    <!-- chat area -->
    <main class="flex-1 flex flex-col min-w-0">
      <div class="flex-1 overflow-y-auto p-6">
        <ChatMessage
          v-for="(msg, i) in messages"
          :key="i"
          :msg="msg"
          :streaming="loading && i === messages.length - 1"
          @pick="onPick"
          @clarify="onClarify"
        />
        <div v-if="loading" class="text-gray-400 text-sm">Thinking...</div>
        <!-- Trace link -->
        <div v-if="traceUrl" class="px-6 py-1 text-xs text-blue-500">
          <a :href="traceUrl" target="_blank" rel="noopener">Open trace in Langfuse →</a>
        </div>

        <!-- Token usage -->
        <div v-if="tokenUsage" class="px-6 py-1 text-xs text-gray-400">
          {{ tokenUsage.input }} in / {{ tokenUsage.output }} out · {{ tokenUsage.model }}
        </div>
      </div>
      <div
        class="px-4 py-1.5 text-xs text-green-700 dark:text-green-300 bg-green-50 dark:bg-green-950 border-t border-green-200 dark:border-green-800 flex items-center gap-2"
      >
        <span v-if="activeThreadId" class="font-mono" title="Click to copy thread ID" style="cursor:pointer" @click="copyThreadId">{{ threadIdShort }}</span>
        <span v-if="flowId">flow: {{ flowId }}</span>
        <span v-if="selectedDatasetIds.length"> · RAG {{ selectedDatasetIds.length }} 库</span>
        <span v-if="selectedSkillNames.length"> · skills {{ selectedSkillNames.length }}</span>
        <span class="flex-1" />
        <button
          class="text-xs px-2 py-0.5 rounded border transition-colors"
          :class="showCanvas ? 'border-blue-400 bg-blue-50 text-blue-600' : 'border-gray-300 text-gray-500 hover:border-gray-400'"
          @click="showCanvas = !showCanvas"
        >
          {{ showCanvas ? 'Hide Canvas' : 'Show Canvas' }}
        </button>
      </div>
      <ChatInput :loading="loading" @send="onSend" />
    </main>

    <!-- Runtime Canvas panel -->
    <aside
      v-if="showCanvas"
      class="w-80 border-l border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 flex flex-col flex-shrink-0 overflow-hidden"
    >
      <RuntimeCanvas
        :flow-nodes="flowNodes"
        :flow-edges="flowEdges"
        @close="showCanvas = false"
      />
    </aside>
  </div>
</template>

<script setup lang="ts">
import type { ChatStreamEvent } from "~/types";

const { threads, activeThreadId, create, updateTitle, remove, toggleStar, load } =
  useThreads();
const {
  messages,
  loading,
  addUserMessage,
  addAssistantChunk,
  addThinkingChunk,
  applyToolStart,
  applyToolEnd,
  attachClarification,
  markClarificationSubmitting,
  markClarificationPending,
  markClarificationAnswered,
  loadFromApi,
} = useMessages(activeThreadId);
const { streamChat, answerClarification } = useChat();
const {
  flows,
  flowId,
  error: flowsError,
  refresh: refreshFlows,
  saveFlowId,
} = useFlows();
const {
  skills,
  selectedNames: selectedSkillNames,
  error: skillsError,
  refresh: refreshSkills,
  toggle: toggleSkill,
} = useSkillsPicker();
const {
  datasets,
  selectedIds: selectedDatasetIds,
  loading: datasetsLoading,
  error: datasetsError,
  refresh: refreshDatasets,
  toggleSelected: toggleDataset,
  selectAll: selectAllDatasets,
  clearSelection: clearDatasetSelection,
} = useRagDatasets(activeThreadId);

const traceUrl = ref<string>("");
const tokenUsage = ref<{ input: number; output: number; model: string } | null>(null);

const { flowNodes, flowEdges, onNodeStart, onNodeEnd, reset: resetCanvas } = useRuntimeCanvas();
const showCanvas = ref(false);

const threadIdShort = computed(() => {
  if (!activeThreadId.value) return "";
  return activeThreadId.value.length > 16
    ? `# ${activeThreadId.value.slice(0, 8)}…${activeThreadId.value.slice(-4)}`
    : `# ${activeThreadId.value}`;
});

function copyThreadId() {
  if (!activeThreadId.value) return;
  navigator.clipboard.writeText(activeThreadId.value);
}

onMounted(async () => {
  await load();
  await Promise.all([refreshFlows(), refreshSkills(), refreshDatasets()]);
  if (activeThreadId.value) {
    await loadFromApi(flowId.value);
  }
});

async function newChat() {
  await create();
  resetCanvas();
  showCanvas.value = false;
}

async function selectThread(id: string) {
  activeThreadId.value = id;
  await loadFromApi(flowId.value);
}

async function deleteThread(id: string) {
  await remove(id);
}

async function handleStreamEvent(event: ChatStreamEvent) {
  switch (event.type) {
    case "thinking":
      addThinkingChunk(event.content);
      break;
    case "message":
      addAssistantChunk(event.content, event.citations);
      break;
    case "trace":
      traceUrl.value = event.event.langfuse_url;
      break;
    case "tool_start":
      applyToolStart({
        call_id: event.event.call_id,
        name: event.event.name,
      });
      onNodeStart(event.event.name);
      break;
    case "tool_end": {
      applyToolEnd({
        call_id: event.event.call_id,
        name: event.event.name,
        output: typeof event.event.output === "string"
          ? event.event.output
          : JSON.stringify(event.event.output),
        ok: true,
      });
      onNodeEnd(event.event.name, "success");
      break;
    }
    case "usage":
      tokenUsage.value = {
        input: event.event.input_tokens,
        output: event.event.output_tokens,
        model: event.event.model,
      };
      break;
    case "clarification":
      attachClarification(event.event);
      break;
    case "done": {
      const doneLastMsg = messages.value[messages.value.length - 1];
      const keepClarificationShell =
        !!event.awaiting_clarification ||
        (doneLastMsg?.role === "assistant" &&
          !!doneLastMsg.clarification &&
          !doneLastMsg.content &&
          !doneLastMsg.thinking);
      if (
        doneLastMsg?.role === "assistant" &&
        !doneLastMsg.content &&
        !doneLastMsg.thinking &&
        !keepClarificationShell
      ) {
        messages.value.pop();
      }
      break;
    }
  }
}

async function onSend({ text }: { text: string }) {
  if (!activeThreadId.value) await newChat();
  const threadId = activeThreadId.value!;
  addUserMessage(text);
  loading.value = true;
  traceUrl.value = "";
  tokenUsage.value = null;
  resetCanvas();

  try {
    const gen = streamChat(threadId, text, {
      flowId: flowId.value,
      skillNames: selectedSkillNames.value.length
        ? selectedSkillNames.value
        : undefined,
      datasetIds: selectedDatasetIds.value.length
        ? selectedDatasetIds.value
        : undefined,
    });
    for await (const event of gen) {
      await handleStreamEvent(event);
    }
    const lastMsg = messages.value[messages.value.length - 1];
    if (lastMsg?.role === "user") {
      updateTitle(threadId, text);
    }
  } catch (e) {
    addAssistantChunk(`Error: ${(e as Error).message}`);
  } finally {
    loading.value = false;
  }
}

async function onClarify(payload: {
  clarificationId: string;
  selectedOptionIds: string[];
  freeText?: string;
}) {
  const threadId = activeThreadId.value;
  if (!threadId) return;

  // Synchronous before await — prevents double-submit
  markClarificationSubmitting(payload.clarificationId);
  loading.value = true;

  try {
    const body: { selected_option_ids: string[]; free_text?: string } = {
      selected_option_ids: payload.selectedOptionIds,
    };
    if (payload.freeText !== undefined) body.free_text = payload.freeText;

    const gen = answerClarification(threadId, payload.clarificationId, body, {
      flowId: flowId.value,
    });
    for await (const event of gen) {
      await handleStreamEvent(event);
    }
    markClarificationAnswered(
      payload.clarificationId,
      payload.selectedOptionIds,
      payload.freeText,
    );
  } catch (e) {
    markClarificationPending(payload.clarificationId);
    addAssistantChunk(`Error: ${(e as Error).message}`);
  } finally {
    loading.value = false;
  }
}

function onPick(value: string) {
  onSend({ text: value });
}
</script>

<template>
  <div class="mb-4 min-w-0">
    <div v-if="msg.role === 'user'" class="flex justify-end min-w-0">
      <div class="max-w-[95%] min-w-0 bg-blue-600 text-white rounded-2xl rounded-br-md px-4 py-3 break-words">
        <div v-if="msg.attachments?.length" class="mb-2 flex flex-wrap gap-1">
          <span
            v-for="path in msg.attachments"
            :key="path"
            data-testid="message-attachment-chip"
            class="text-xs bg-blue-500 text-white px-2 py-0.5 rounded-full"
          >
            {{ path.split("/").pop() }}
          </span>
        </div>
        <p class="whitespace-pre-wrap break-words">{{ msg.content }}</p>
      </div>
    </div>
    <div v-else-if="streaming || msg.content || msg.thinking" class="flex gap-3 min-w-0">
      <div class="w-8 h-8 rounded-full bg-gray-300 dark:bg-gray-600 flex-shrink-0 flex items-center justify-center text-sm">
        AI
      </div>
      <div class="max-w-[95%] min-w-0">
        <div
          class="chat-message-content bg-gray-100 dark:bg-gray-700 rounded-2xl rounded-bl-md px-4 py-3 prose dark:prose-invert max-w-none break-words"
        >
          <ToolActivityList v-if="msg.toolRuns?.length" :runs="msg.toolRuns" />
          <div v-html="renderMarkdown(cleanContent)" />
          <span
            v-if="streaming"
            data-testid="streaming-cursor"
            class="inline-block w-0.5 h-4 ml-0.5 align-text-bottom bg-gray-500 animate-pulse"
            aria-hidden="true"
          />
        </div>
        <!-- Interactive elements -->
        <div v-if="elements.length" class="mt-2 px-1">
          <template v-for="el in elements" :key="el.type">
            <ChatOptions v-if="el.type === 'select'" :options="el.options" @pick="onPick" />
            <div v-else-if="el.type === 'input'" class="flex gap-2 my-2">
              <input
                :placeholder="el.placeholder"
                class="flex-1 px-3 py-2 text-sm border border-gray-300 dark:border-gray-600 rounded-lg bg-white dark:bg-gray-800 outline-none focus:border-blue-400"
                @keydown.enter="onInputSend($event)"
              />
              <button class="px-3 py-2 text-sm bg-blue-600 text-white rounded-lg hover:bg-blue-700" @click="onInputSendFromBtn">
                发送
              </button>
            </div>
          </template>
        </div>
        <div v-if="msg.citations && msg.citations.length" class="mt-2 flex flex-wrap gap-1">
          <span
            v-for="cite in msg.citations"
            :key="cite"
            class="text-xs bg-gray-200 dark:bg-gray-600 text-gray-600 dark:text-gray-300 px-2 py-0.5 rounded-full"
          >
            {{ cite }}
          </span>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, computed } from "vue";
import { marked } from "marked";
import type { ChatMessage } from "../types/chat";
import { parseInteractiveElements } from "../parseInteractive";
import ToolActivityList from "./ToolActivityList.vue";
import ChatOptions from "./ChatOptions.vue";

const props = defineProps<{ msg: ChatMessage; streaming?: boolean }>();
const emit = defineEmits<{ pick: [value: string] }>();

const inputVal = ref("");

const { elements, cleanText: cleanContent } = computed(() => {
  if (!props.msg) return { elements: [], cleanText: "" };
  return parseInteractiveElements(props.msg.content);
});

function renderMarkdown(text: string): string {
  if (!text) return "";
  return marked.parse(text) as string;
}

function onPick(value: string) {
  emit("pick", value);
}

function onInputSend(e: Event) {
  const val = (e.target as HTMLInputElement).value.trim();
  if (val) emit("pick", val);
  (e.target as HTMLInputElement).value = "";
}

function onInputSendFromBtn() {
  const input = document.activeElement as HTMLInputElement;
  if (input && input.value.trim()) {
    emit("pick", input.value.trim());
    input.value = "";
  }
}
</script>

<style scoped>
.chat-message-content :deep(p),
.chat-message-content :deep(li),
.chat-message-content :deep(a),
.chat-message-content :deep(pre),
.chat-message-content :deep(code) {
  overflow-wrap: anywhere;
  word-break: break-word;
}

.chat-message-content :deep(pre),
.chat-message-content :deep(code) {
  white-space: pre-wrap;
}

.chat-message-content :deep(pre) {
  max-width: 100%;
}
</style>

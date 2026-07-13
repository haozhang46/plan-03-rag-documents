<template>
  <div v-if="runs.length" class="mb-2 space-y-2" data-testid="tool-activity-list">
    <div
      v-for="run in runs"
      :key="run.callId"
      class="text-xs border border-gray-200 dark:border-gray-600 rounded-lg overflow-hidden"
    >
      <!-- Header: status + tool name -->
      <button
        type="button"
        class="flex items-center gap-2 w-full text-left px-3 py-2"
        :class="headerClass(run.status)"
        @click="toggle(run.callId)"
      >
        <span class="w-4 flex-shrink-0 text-center">{{ statusIcon(run.status) }}</span>
        <span class="font-medium">{{ run.name }}</span>
        <span v-if="run.status === 'running'" class="text-gray-400 animate-pulse">…</span>
        <span class="ml-auto text-gray-400">{{ run.status === 'done' ? '已完成' : run.status === 'running' ? '进行中' : '' }}</span>
      </button>

      <!-- Expanded: thinking + output -->
      <div v-if="expanded[run.callId]" class="border-t border-gray-200 dark:border-gray-600">
        <div v-if="run.thinking" class="px-3 py-2 bg-gray-50 dark:bg-gray-800 text-gray-500 dark:text-gray-400 whitespace-pre-wrap leading-relaxed">
          {{ run.thinking }}
        </div>
        <pre
          v-if="run.output"
          class="px-3 py-2 text-[10px] overflow-auto max-h-[120px] whitespace-pre-wrap bg-gray-900/5 dark:bg-black/20"
          data-testid="tool-output"
        >{{ run.output }}</pre>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, watch } from "vue";
import type { ToolRun } from "../types/chat";

const props = defineProps<{ runs: ToolRun[] }>();
const expanded = reactive<Record<string, boolean>>({});

watch(
  () => props.runs,
  (runs) => {
    for (const run of runs) {
      if (run.status === "error" || run.status === "done") expanded[run.callId] = true;
    }
  },
  { deep: true, immediate: true },
);

function toggle(callId: string) {
  expanded[callId] = !expanded[callId];
}

function statusIcon(status: ToolRun["status"]) {
  if (status === "running") return "●";
  if (status === "error") return "✗";
  return "✓";
}

function headerClass(status: ToolRun["status"]) {
  if (status === "error") return "text-red-600 dark:text-red-400 bg-red-50 dark:bg-red-950/30";
  if (status === "running") return "text-gray-500";
  return "text-gray-600 dark:text-gray-300 hover:bg-gray-100 dark:hover:bg-gray-700/50";
}
</script>

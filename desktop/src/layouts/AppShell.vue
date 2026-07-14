<script setup lang="ts">
import { onMounted, ref } from "vue";
import ChatPage from "../pages/Chat.vue";
import SettingsPage from "../pages/Settings.vue";

const view = ref<"chat" | "settings">("chat");
const workspace = ref("");

onMounted(async () => {
  workspace.value = await window.desktop.getWorkspace();
});

async function pickWorkspace() {
  workspace.value = await window.desktop.pickWorkspace();
}
</script>

<template>
  <div class="flex flex-col h-full">
    <header class="flex items-center gap-3 px-4 py-2 border-b border-gray-200 bg-white">
      <strong>Agent Flow Desktop</strong>
      <nav class="flex gap-2 ml-4">
        <button
          class="text-sm px-2 py-1 rounded"
          :class="view === 'chat' ? 'bg-blue-100 text-blue-700' : 'text-gray-600'"
          @click="view = 'chat'"
        >
          Chat
        </button>
        <button
          class="text-sm px-2 py-1 rounded"
          :class="view === 'settings' ? 'bg-blue-100 text-blue-700' : 'text-gray-600'"
          @click="view = 'settings'"
        >
          Settings
        </button>
      </nav>
      <span class="text-xs text-gray-500 truncate flex-1">{{ workspace }}</span>
      <button class="btn-primary text-sm" @click="pickWorkspace">Workspace</button>
    </header>

    <ChatPage v-if="view === 'chat'" v-model:workspace="workspace" />
    <SettingsPage v-else @back="view = 'chat'" />
  </div>
</template>

<template>
  <div class="langflow-iframe-container h-full w-full flex flex-col">
    <div v-if="!src" class="flex-1 flex items-center justify-center text-gray-400 text-sm">
      Select or create a flow to start editing
    </div>
    <iframe
      v-else
      :src="src"
      class="h-full w-full border-none"
      allow="clipboard-read; clipboard-write"
      sandbox="allow-scripts allow-same-origin allow-forms"
      :title="title"
    />
  </div>
</template>

<script setup lang="ts">
defineProps<{
  src: string | null
  title?: string
}>()
</script>

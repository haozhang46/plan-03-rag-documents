<template>
  <div class="flex h-screen overflow-hidden">
    <!-- Left sidebar -->
    <aside class="w-72 border-r border-gray-200 bg-gray-50 flex flex-col">
      <div class="p-4 border-b border-gray-200">
        <h2 class="text-lg font-semibold text-gray-800">Flow Designer</h2>
      </div>

      <!-- Toolbar -->
      <div class="p-3 border-b border-gray-200 flex gap-2">
        <button
          class="btn btn-sm btn-outline"
          :disabled="loading"
          @click="refreshFlows"
        >
          Refresh
        </button>
        <button
          class="btn btn-sm btn-primary"
          @click="triggerImport"
        >
          Import JSON
        </button>
        <input
          ref="fileInput"
          type="file"
          accept=".json"
          class="hidden"
          @change="handleFileImport"
        />
      </div>

      <!-- Status indicator -->
      <div v-if="designerConfig" class="px-3 py-2 text-xs flex items-center gap-2 border-b border-gray-200">
        <span
          class="inline-block w-2 h-2 rounded-full"
          :class="designerConfig.status === 'available' ? 'bg-green-500' : 'bg-yellow-500'"
        />
        {{ designerConfig.status === 'available' ? designerConfig.langflow_base_url : 'Not configured' }}
      </div>

      <!-- Flow list -->
      <div class="flex-1 overflow-y-auto p-2">
        <div v-if="loading && flows.length === 0" class="text-center text-gray-400 text-sm py-8">
          Loading...
        </div>
        <div v-else-if="flows.length === 0" class="text-center text-gray-400 text-sm py-8">
          No flows imported yet.<br />
          Import a Langflow JSON to get started.
        </div>
        <div
          v-for="flow in flows"
          :key="flow.flow_id"
          class="px-3 py-2 rounded cursor-pointer mb-1 text-sm hover:bg-gray-200 transition-colors"
          :class="{ 'bg-blue-100 text-blue-700 font-medium': selectedFlowId === flow.flow_id }"
          @click="selectFlow(flow.flow_id)"
        >
          <div class="truncate">{{ flow.title }}</div>
          <div v-if="flow.flow_id === selectedFlowId" class="text-xs text-blue-500 mt-1">
            Select for editing
          </div>
        </div>
      </div>
    </aside>

    <!-- Main content -->
    <main class="flex-1 flex flex-col">
      <!-- Error banner -->
      <div
        v-if="error"
        class="bg-red-50 border-b border-red-200 px-4 py-2 text-sm text-red-700 flex justify-between items-center"
      >
        <span>{{ error }}</span>
        <button class="text-red-500 hover:text-red-700 font-bold" @click="dismissError">&times;</button>
      </div>

      <!-- Iframe area -->
      <div class="flex-1">
        <LangflowIframe
          :src="iframeSrc"
          :title="selectedFlowTitle"
        />
      </div>
    </main>
  </div>
</template>

<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { useLangflowDesigner } from '~/composables/useLangflowDesigner'

const { config: designerConfig, flows, loading, error, fetchConfig, fetchFlows, importFlow } = useLangflowDesigner()

const selectedFlowId = ref<string | null>(null)
const fileInput = ref<HTMLInputElement | null>(null)

const selectedFlowTitle = computed(() => {
  const flow = flows.value.find(f => f.flow_id === selectedFlowId.value)
  return flow?.title || ''
})

const iframeSrc = computed(() => {
  if (!selectedFlowId.value || !designerConfig.value?.langflow_base_url) return null
  return `${designerConfig.value.langflow_base_url}/flow/${selectedFlowId.value}`
})

function selectFlow(flowId: string) {
  selectedFlowId.value = flowId
}

function triggerImport() {
  fileInput.value?.click()
}

async function handleFileImport(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return

  try {
    const text = await file.text()
    const json = JSON.parse(text)
    const name = file.name.replace(/\.json$/, '') || json.name || 'Imported Flow'
    await importFlow(name, json)
  } catch (e: any) {
    error.value = e?.message || 'Failed to import flow JSON'
  }

  // Reset file input
  input.value = ''
}

function refreshFlows() {
  fetchFlows()
}

function dismissError() {
  error.value = null
}

onMounted(() => {
  fetchConfig()
  fetchFlows()
})
</script>

<style scoped>
.btn {
  @apply px-3 py-1.5 rounded text-sm font-medium transition-colors cursor-pointer;
}
.btn-sm { @apply text-xs px-2 py-1; }
.btn-outline { @apply border border-gray-300 text-gray-700 hover:bg-gray-100; }
.btn-primary { @apply bg-blue-600 text-white hover:bg-blue-700; }
</style>

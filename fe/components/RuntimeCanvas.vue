<template>
  <div class="runtime-canvas h-full w-full relative">
    <!-- Header -->
    <div class="absolute top-0 left-0 right-0 z-10 px-3 py-2 bg-white/80 backdrop-blur-sm border-b border-gray-200 flex items-center justify-between">
      <span class="text-xs font-medium text-gray-600">Execution Canvas</span>
      <button
        class="text-xs text-gray-400 hover:text-gray-600 transition-colors"
        @click="$emit('close')"
      >
        ✕
      </button>
    </div>

    <!-- Empty state -->
    <div
      v-if="flowNodes.length === 0"
      class="h-full flex items-center justify-center text-gray-400 text-sm"
    >
      Waiting for execution...
    </div>

    <!-- Vue Flow -->
    <div v-else class="h-full pt-8">
      <VueFlow
        :nodes="flowNodes"
        :edges="flowEdges"
        :fit-view-on-init="true"
        :nodes-draggable="false"
        :nodes-connectable="false"
        :elements-selectable="false"
        :min-zoom="0.3"
        :max-zoom="2"
        class="runtime-flow"
      >
        <template #node-custom="nodeProps">
          <div
            class="runtime-node px-3 py-2 rounded-lg border-2 text-xs font-medium min-w-[120px] text-center transition-colors duration-300"
            :class="statusClass(nodeProps.data.status)"
          >
            <div class="node-label truncate">{{ nodeProps.data.label }}</div>
            <div class="mt-1 flex justify-center">
              <span
                v-if="nodeProps.data.status === 'running'"
                class="inline-block w-2 h-2 rounded-full bg-blue-500 animate-pulse"
              />
              <span
                v-else-if="nodeProps.data.status === 'success'"
                class="inline-block w-2 h-2 rounded-full bg-green-500"
              />
              <span
                v-else-if="nodeProps.data.status === 'error'"
                class="inline-block w-2 h-2 rounded-full bg-red-500"
              />
              <span
                v-else
                class="inline-block w-2 h-2 rounded-full bg-gray-300"
              />
            </div>
          </div>
        </template>

        <template #default>
          <Background :gap="20" :size="1" color="#e5e7eb" />
        </template>
      </VueFlow>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { VueFlow } from '@vue-flow/core'
import { Background } from '@vue-flow/background'
import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'

const props = defineProps<{
  flowNodes: Array<{
    id: string
    position: { x: number; y: number }
    data: { label: string; status: string }
  }>
  flowEdges: Array<{
    id: string
    source: string
    target: string
    type: string
    animated: boolean
  }>
}>()

defineEmits<{
  close: []
}>()

function statusClass(status: string) {
  switch (status) {
    case 'running': return 'border-blue-400 bg-blue-50 text-blue-700'
    case 'success': return 'border-green-400 bg-green-50 text-green-700'
    case 'error': return 'border-red-400 bg-red-50 text-red-700'
    default: return 'border-gray-200 bg-white text-gray-500'
  }
}
</script>

<style scoped>
.runtime-flow {
  @apply w-full h-full;
}
/* Override Vue Flow default node style */
.runtime-flow .vue-flow__node {
  cursor: default !important;
}
</style>

import { ref, computed } from 'vue'

export interface CanvasNodeState {
  id: string
  label: string
  status: 'idle' | 'running' | 'success' | 'error'
}

export function useRuntimeCanvas() {
  const nodeStates = ref<Map<string, CanvasNodeState>>(new Map())
  const executionOrder = ref<string[]>([])  // ordered list of node IDs

  function onNodeStart(nodeId: string) {
    const existing = nodeStates.value.get(nodeId)
    if (existing) {
      existing.status = 'running'
    } else {
      nodeStates.value.set(nodeId, {
        id: nodeId,
        label: nodeId,
        status: 'running',
      })
    }
    // Add to execution order if not already there
    if (!executionOrder.value.includes(nodeId)) {
      executionOrder.value.push(nodeId)
    }
    // Trigger reactivity by replacing the map
    nodeStates.value = new Map(nodeStates.value)
  }

  function onNodeEnd(nodeId: string, status: 'success' | 'error' = 'success') {
    const state = nodeStates.value.get(nodeId)
    if (state) {
      state.status = status
    }
    nodeStates.value = new Map(nodeStates.value)
  }

  function reset() {
    nodeStates.value = new Map()
    executionOrder.value = []
  }

  // Generate Vue Flow compatible nodes and edges from execution order
  const flowNodes = computed(() => {
    return executionOrder.value.map((id, index) => {
      const state = nodeStates.value.get(id)
      return {
        id,
        type: 'custom',
        position: { x: 250, y: index * 100 + 20 },
        data: {
          label: state?.label || id,
          status: state?.status || 'idle',
        },
      }
    })
  })

  const flowEdges = computed(() => {
    const edges: Array<{ id: string; source: string; target: string; type: string; animated: boolean }> = []
    for (let i = 0; i < executionOrder.value.length - 1; i++) {
      edges.push({
        id: `e-${executionOrder.value[i]}-${executionOrder.value[i + 1]}`,
        source: executionOrder.value[i],
        target: executionOrder.value[i + 1],
        type: 'smoothstep',
        animated: false,
      })
    }
    return edges
  })

  return { nodeStates, executionOrder, flowNodes, flowEdges, onNodeStart, onNodeEnd, reset }
}

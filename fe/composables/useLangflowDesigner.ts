export interface DesignerConfig {
  langflow_base_url: string | null
  status: string
}

export interface FlowSummary {
  flow_id: string
  title: string
  description: string
}

export function useLangflowDesigner() {
  const config = ref<DesignerConfig | null>(null)
  const flows = ref<FlowSummary[]>([])
  const activeFlowId = ref<string | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)

  async function fetchConfig() {
    try {
      const res = await $fetch<DesignerConfig>('/v1/flows/designer/config')
      config.value = res
    } catch (e: any) {
      error.value = e?.message || 'Failed to fetch designer config'
    }
  }

  async function fetchFlows() {
    loading.value = true
    error.value = null
    try {
      const res = await $fetch<{ flows: FlowSummary[] }>('/v1/flows')
      flows.value = res.flows
    } catch (e: any) {
      error.value = e?.message || 'Failed to fetch flows'
    } finally {
      loading.value = false
    }
  }

  async function importFlow(name: string, flowJson: object) {
    loading.value = true
    error.value = null
    try {
      const res = await $fetch('/v1/flows/import', {
        method: 'POST',
        body: { name, flow_json: flowJson },
      })
      await fetchFlows()
      return res
    } catch (e: any) {
      error.value = e?.message || 'Failed to import flow'
      throw e
    } finally {
      loading.value = false
    }
  }

  async function deleteFlow(flowId: string) {
    loading.value = true
    error.value = null
    try {
      await $fetch(`/v1/flows/${flowId}`, { method: 'DELETE' })
      await fetchFlows()
    } catch (e: any) {
      error.value = e?.message || 'Failed to delete flow'
    } finally {
      loading.value = false
    }
  }

  return { config, flows, activeFlowId, loading, error, fetchConfig, fetchFlows, importFlow, deleteFlow }
}

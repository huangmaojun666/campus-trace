import { ref, shallowRef } from 'vue'
import { errorText } from '@/api/request'
export function useAsync<T>(fetcher: () => Promise<T>) {
  const data = shallowRef<T | null>(null)
  const loading = ref(false)
  const error = ref('')
  let runId = 0
  async function run() {
    const current = ++runId
    loading.value = true; error.value = ''; data.value = null
    try { const value = await fetcher(); if (current === runId) data.value = value }
    catch (reason) { if (current === runId) error.value = errorText(reason) }
    finally { if (current === runId) loading.value = false }
  }
  return { data, loading, error, run }
}

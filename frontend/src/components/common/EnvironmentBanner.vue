<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { environmentLabel } from '@/config'
import { useAuthStore } from '@/stores/auth'
import { getRuntime, runtimeSummary, type RuntimeInfo } from '@/api/runtime'
import { errorText } from '@/api/request'
const auth = useAuthStore()
const runtime = ref<RuntimeInfo | null>(null), error = ref(''), loading = ref(false)
let controller: AbortController | null = null
async function load() {
  controller?.abort()
  runtime.value = null; error.value = ''; loading.value = false
  if (!auth.user) return
  const current = new AbortController(); controller = current; loading.value = true
  try { const value = await getRuntime(current.signal); if (!current.signal.aborted) runtime.value = value }
  catch (reason) { if (!current.signal.aborted) error.value = errorText(reason) }
  finally { if (controller === current) loading.value = false }
}
watch(() => auth.user?.id, load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>
<template>
  <div class="environment-bar">
    <span><i class="status-dot" />{{ environmentLabel }}<span v-if="runtime" class="environment-note" data-testid="runtime-summary"> · {{ runtimeSummary(runtime) }}</span><span v-else-if="loading" class="environment-note"> · 正在读取运行配置</span><span v-else-if="error" class="environment-note" role="status"> · 运行配置暂不可读：{{ error }}</span></span>
    <button v-if="auth.user" class="text-link small" :disabled="loading" title="配置不代表服务健康，实际核验与回答以本次接口结果为准" aria-label="刷新运行配置" @click="load">{{ error ? '重试' : '刷新配置' }}</button>
  </div>
</template>

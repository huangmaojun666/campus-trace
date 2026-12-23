<script setup lang="ts">
import { ref, watch, onBeforeUnmount } from 'vue'
import { isMock, isLegacy, environmentLabel } from '@/config'
import { useAuthStore } from '@/stores/auth'
import { getRuntime, runtimeSummary, type RuntimeInfo } from '@/api/runtime'
import { errorText } from '@/api/request'
const auth = useAuthStore()
const runtime = ref<RuntimeInfo | null>(null), error = ref(''), loading = ref(false)
let controller: AbortController | null = null
async function load() {
  controller?.abort()
  runtime.value = null; error.value = ''; loading.value = false
  if (!auth.user || isMock || isLegacy) return
  const current = new AbortController(); controller = current; loading.value = true
  try { const value = await getRuntime(current.signal); if (!current.signal.aborted) runtime.value = value }
  catch (reason) { if (!current.signal.aborted) error.value = errorText(reason) }
  finally { if (controller === current) loading.value = false }
}
watch(() => auth.user?.id, load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
const scenario = sessionStorage.getItem('zhiyuan.mock.scenario') || 'normal'
function change(event: Event) { sessionStorage.setItem('zhiyuan.mock.scenario', (event.target as HTMLSelectElement).value); window.location.reload() }
</script>
<template>
  <div class="environment-bar" :class="{ mock: isMock }">
    <span><i class="status-dot" />{{ environmentLabel }}<span v-if="isMock" class="environment-note"> · 本地模拟不代表真实联盟链</span><span v-else-if="isLegacy" class="environment-note"> · 仅供旧后端兼容，请核对来源实际状态</span><span v-else-if="runtime" class="environment-note" data-testid="runtime-summary"> · {{ runtimeSummary(runtime) }}</span><span v-else-if="loading" class="environment-note"> · 正在读取运行配置</span><span v-else-if="error" class="environment-note" role="status"> · 运行配置暂不可读：{{ error }}</span></span>
    <button v-if="!isMock && !isLegacy && auth.user" class="text-link small" :disabled="loading" title="配置不代表服务健康，实际核验与回答以本次接口结果为准" aria-label="刷新运行配置" @click="load">{{ error ? '重试' : '刷新配置' }}</button>
    <label v-if="isMock" class="scenario-switch">演示场景
      <select aria-label="演示场景" :value="scenario" @change="change">
        <option value="normal">正常 · V1 生效</option><option value="revised">换版 · V2 生效</option><option value="refused">无依据 · 拒答</option><option value="unavailable">断链 · 暂不可核验</option><option value="empty">空数据</option><option value="error">服务失败</option><option value="processing">待确认</option><option value="stream-error">流式生成失败</option>
      </select>
    </label>
  </div>
</template>

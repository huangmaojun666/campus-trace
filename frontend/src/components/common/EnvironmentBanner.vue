<script setup lang="ts">
import { useRoute } from 'vue-router'
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { useLiveRefresh } from '@/composables/useLiveRefresh'
import { environmentLabel } from '@/config'
import { useAuthStore } from '@/stores/auth'
import { getRuntime, runtimeSummary, type RuntimeInfo } from '@/api/runtime'
import { errorText } from '@/api/request'
import ActivityDrawer from './ActivityDrawer.vue'
import ModelSettings from './ModelSettings.vue'
const auth = useAuthStore()
const route = useRoute()
const showSettings = computed(() => auth.user?.role === 'admin' && route.matched.some(record => record.path === '/admin'))
const runtime = ref<RuntimeInfo | null>(null), error = ref(''), loading = ref(false)
let controller: AbortController | null = null
async function load() {
  controller?.abort()
  runtime.value = null; error.value = ''; loading.value = false
  if (!showSettings.value) return
  const current = new AbortController(); controller = current; loading.value = true
  try { const value = await getRuntime(current.signal); if (!current.signal.aborted) runtime.value = value }
  catch (reason) { if (!current.signal.aborted) error.value = errorText(reason) }
  finally { if (controller === current) loading.value = false }
}
useLiveRefresh(() => { if (!loading.value) void load() }, 0)
watch([showSettings, () => auth.user?.id], load, { immediate: true })
onBeforeUnmount(() => controller?.abort())
</script>
<template>
  <div class="environment-bar">
    <span v-if="showSettings || !auth.user">
      <i class="status-dot" />{{ environmentLabel }}
      <span v-if="runtime" class="environment-note" data-testid="runtime-summary"> · {{ runtime.personal ? '管理员配置' : '服务器默认' }} · {{ runtimeSummary(runtime) }}</span>
      <span v-else-if="loading" class="environment-note"> · 正在读取运行配置</span>
      <span v-else-if="error" class="environment-note" role="status"> · 运行配置暂不可读：{{ error }}</span>
    </span>
    <div v-if="auth.user" class="runtime-tools">
      <ActivityDrawer :key="'activity-'+auth.user.id" :role="auth.user.role"/>
      <template v-if="showSettings">
        <ModelSettings :key="auth.user.id" @changed="load" />
        <button class="text-link small" :disabled="loading" title="配置不代表服务健康，实际核验与回答以本次接口结果为准" aria-label="刷新运行配置" @click="load">{{ error ? '重试' : '刷新配置' }}</button>
      </template>
    </div>
  </div>
</template>
<style scoped>
.runtime-tools { display:flex; gap:12px; align-items:center; flex-shrink:0; margin-left:auto }
.environment-bar > span { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; flex:1 }
</style>

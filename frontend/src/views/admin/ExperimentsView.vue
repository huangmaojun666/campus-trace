<script setup lang="ts">
import { computed, onUnmounted, ref, shallowRef } from 'vue'
import { Download, Plus, RefreshCw } from 'lucide-vue-next'
import { ElCheckboxGroup, ElInputNumber } from 'element-plus'
import { defaults, experiments, methods, scenes, statuses, type Run, type Result } from '@/api/admin/experiments'
import { errorText } from '@/api/request'
import type { Page } from '@/types/api'
import { formatTime } from '@/utils/format'
import ExperimentResults from '@/components/admin/ExperimentResults.vue'
import AsyncState from '@/components/common/AsyncState.vue'

import FormalArchive from '@/components/admin/FormalArchive.vue'
const archive = ref(false)

const history = ref<Page<Run>>({ items: [], page: 1, size: 20, total: 0 })
const current = shallowRef<Run>()
const result = shallowRef<Result>()
const trial = ref(structuredClone(defaults))
const open = ref(false), starting = ref(false), loading = ref(true), exporting = ref(false)
const fault = ref(''), submitError = ref(''), exportError = ref('')
const active = computed(() => current.value?.status === 'queued' || current.value?.status === 'running')
let timer: number | undefined
let revision = 0
onUnmounted(() => { revision++; window.clearTimeout(timer) })

async function load(id?: string, page = 1) {
  const key = ++revision
  window.clearTimeout(timer)
  fault.value = ''
  exportError.value = ''
  loading.value = true
  result.value = undefined
  try {
    if (!id) {
      current.value = undefined
      const records = await experiments.list(page)
      if (key !== revision) return
      history.value = records
      id = records.items[0]?.id
    }
    current.value = history.value.items.find(r => r.id === id)
    if (!id) {
      return
    }
    const data = await experiments.detail(id)
    if (key !== revision) return
    current.value = data.run
    history.value.items = history.value.items.map(r => r.id === id ? data.run : r)
    if (active.value) timer = window.setTimeout(() => load(id), 2000)
    else if (data.run.status === 'succeeded') result.value = data
  } catch (error) {
    if (key === revision) fault.value = errorText(error)
  } finally {
    if (key === revision) { loading.value = false }
  }
}
async function start() {
  if (starting.value) return
  starting.value = true
  submitError.value = ''
  const key = ++revision
  window.clearTimeout(timer)
  try {
    const run = await experiments.start(trial.value)
    if (key !== revision) return
    archive.value = false
    open.value = false
    if (history.value.page !== 1) return load()
    history.value.items = [run, ...history.value.items].slice(0, history.value.size)
    history.value.total++
    current.value = run
    result.value = undefined
    fault.value = exportError.value = ''
    timer = window.setTimeout(() => load(run.id), 2000)
  } catch (error) { submitError.value = errorText(error) }
  finally { starting.value = false }
}
async function download(id: string) {
  if (exporting.value || result.value?.run.id !== id) return
  exporting.value = true
  exportError.value = ''
  try {
    const blob = await experiments.csv(id)
    const link = document.createElement('a')
    link.href = URL.createObjectURL(blob)
    link.download = 'experiment-' + id + '.csv'
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000)
  } catch (error) { exportError.value = errorText(error) }
  finally { exporting.value = false }
}
load()
</script>
<template>
  <div class="experiment">
    <header class="admin-head">
      <h1>实验对比</h1>
      <div>
        <el-button :disabled="loading || exporting || starting" @click="archive=false;load()"><RefreshCw :size="16" />刷新记录</el-button>
        <el-button type="primary" :disabled="loading || exporting || (active && !fault)" @click="submitError = ''; open = true"><Plus :size="16" />新建实验</el-button>
      </div>
    </header>
    <p v-if="archive && fault" class="notice warning" role="alert">本机实验加载失败 · {{ fault }}</p>
    <nav class="view-switch" aria-label="实验数据来源">
      <button :aria-pressed="!archive" @click="archive=false">本机实验{{ active ? ' · 运行中' : '' }}</button>
      <button :aria-pressed="archive" @click="archive=true">正式存档与对比演示</button>
    </nav>
    <p v-if="archive" class="notice warning">当前展示历史实验存档，数据独立于本机实时运行结果。切换至「本机实验」可查看当前记录。</p>
    <FormalArchive v-if="archive" />
    <template v-else>
    <section v-if="current" class="admin-card summary">
      <div class="admin-tools">
        <select aria-label="实验记录" :value="current.id" :disabled="exporting" @change="load(($event.target as HTMLSelectElement).value)">
          <option v-for="r in history.items" :key="r.id" :value="r.id">{{ r.id }} · {{ formatTime(r.created_at) }} · {{ statuses[r.status] }}</option>
        </select>
        <strong role="status">{{ statuses[current.status] }} · {{ current.completed }} / {{ current.total }}</strong>
        <el-button v-if="result" :loading="exporting" @click="download(current.id)"><Download :size="16" />导出全部 CSV</el-button>
      </div>
      <div v-if="history.total > history.size" class="admin-page">
        共 {{ history.total }} 条 · 第 {{ history.page }} / {{ Math.ceil(history.total / history.size) }} 页
        <el-button :disabled="exporting || history.page === 1" @click="load(undefined, history.page - 1)">上一页</el-button>
        <el-button :disabled="exporting || history.page * history.size >= history.total" @click="load(undefined, history.page + 1)">下一页</el-button>
      </div>
      <progress v-if="active && current.total" :value="current.completed" :max="current.total" aria-label="实验进度" />
      <p>{{ current.config.dataset_id }} · {{ current.config.scenes.length }} 个场景 · {{ current.config.groups.length }} 组方法 · {{ current.config.repeats }} 轮 · Top K {{ current.config.top_k }} · 种子 {{ current.config.seed }}</p>

      <div v-if="current.status === 'failed'" class="form-error" role="alert">实验失败 · {{ current.error || '后端未提供失败原因' }}</div>
      <div v-if="exportError" class="form-error" role="alert">{{ exportError }}</div>
    </section>
    <AsyncState :loading="loading && !current" :error="fault" :empty="!current" empty-title="暂无实验记录" empty-text="点击新建实验，选择场景、方法和轮数。" @retry="load(current?.id)">
      <ExperimentResults v-if="result" :key="result.run.id" :result="result" />
    </AsyncState>
    </template>
    <el-dialog v-model="open" title="新建实验" width="min(540px, 92vw)" :close-on-click-modal="false" :show-close="!starting" :close-on-press-escape="!starting">
      <p>隔离题库 campus-v1 · Top K 3 · 种子 42</p>
      <h3>实验场景</h3>
      <ElCheckboxGroup v-model="trial.scenes" :disabled="starting">
        <el-checkbox v-for="(label,key) in scenes" :key="key" :value="key">{{ label }}</el-checkbox>
      </ElCheckboxGroup>
      <h3>实验方法</h3>
      <ElCheckboxGroup v-model="trial.groups" :disabled="starting">
        <el-checkbox v-for="(label,key) in methods" :key="key" :value="key">{{ label }}</el-checkbox>
      </ElCheckboxGroup>
      <p class="notice" :class="{ warning: trial.groups.includes('chain') }">C 组需接入真实联盟链。实验服务未接通时，勾选 C 组会导致整次实验失败。</p>
      <h3>每题轮数</h3>
      <ElInputNumber v-model="trial.repeats" aria-label="每题轮数" :min="1" :max="10" :precision="0" :disabled="starting" />
      <div v-if="submitError" role="alert" class="form-error">{{ submitError }}</div>
      <template #footer>
        <el-button :disabled="starting" @click="open = false">取消</el-button>
        <el-button type="primary" :loading="starting" :disabled="!trial.scenes.length || !trial.groups.length || !trial.repeats" @click="start">启动实验</el-button>
      </template>
    </el-dialog>
  </div>
</template>
<style scoped>
.view-switch{display:flex;gap:18px;margin:0 0 18px;border-bottom:1px solid #d5e3dc}
.view-switch button{border:none;background:none;padding:9px 0 13px;color:#53675f;font-size:15px}
.view-switch button[aria-pressed=true]{border-bottom:3px solid #166659;color:#124d44;font-weight:bold}

.summary { margin-bottom:16px }
.summary p { font-size:13px; line-height:1.8; color:#5b7269 }

.summary .admin-tools { margin-bottom:10px }
.summary .admin-tools .el-button { margin-left:auto }
progress { width:100%; accent-color:var(--color-primary) }
.experiment :deep(select) { max-width:100%; min-width:88px; height:34px; padding:0 10px; font:inherit; color:inherit; border:1px solid var(--el-border-color); border-radius:7px; background:white }
h3 { margin:22px 0 6px; font-size:14px }
@media(max-width:760px){ .summary .admin-tools .el-button { margin-left:0 } }
</style>

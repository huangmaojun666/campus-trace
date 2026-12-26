<script setup lang="ts">
import { computed, watch, onUnmounted, ref, shallowRef } from 'vue'
import { Download, Plus, RefreshCw } from 'lucide-vue-next'
import { ElCheckboxGroup, ElInputNumber } from 'element-plus'
import { defaults, experiments, methods, scenes, statuses, type Run, type Result } from '@/api/admin/experiments'
import { errorText } from '@/api/request'
import type { Page } from '@/types/api'
import { formatTime } from '@/utils/format'
import ExperimentResults from '@/components/admin/ExperimentResults.vue'
import AsyncState from '@/components/common/AsyncState.vue'

import FormalArchive from '@/components/admin/FormalArchive.vue'
import ExperimentOverview from '@/components/admin/ExperimentOverview.vue'
import { getRuntime } from '@/api/runtime'
const model = ref('')
const reports = { overview:'实验总览', matrix:'场景分析', compare:'同题对比', batches:'批次对比', records:'实验记录' }
const report = ref<keyof typeof reports>('overview')
const checking = ref(false), estimate = ref(0)
const history = ref<Page<Run>>({ items: [], page: 1, size: 20, total: 0 })
const current = shallowRef<Run>()
const result = shallowRef<Result>()
const trial = ref(structuredClone(defaults))
const open = ref(false), starting = ref(false), loading = ref(true), exporting = ref(false)
const fault = ref(''), submitError = ref(''), exportError = ref('')
const running = computed(() => history.value.items.some(r => r.status === 'queued' || r.status === 'running'))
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
      while (records.items.length < records.total) {
        const next = await experiments.list(++page)
        if (key !== revision) return
        if (!next.items.length) break
        records.items.push(...next.items)
      }
      records.size = Math.max(20, records.items.length)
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
watch(trial, () => { estimate.value = 0; submitError.value = '' }, { deep:true })
async function check() {
  const config = JSON.parse(JSON.stringify(trial.value))
  checking.value = true
  estimate.value = 0
  submitError.value = ''
  try {
    const result = await experiments.preflight(config)
    if (JSON.stringify(config) === JSON.stringify(trial.value)) {
      model.value = result.model + ' · ' + result.source
      estimate.value = result.total
    }
  } catch (e) { submitError.value = errorText(e) }
  finally { checking.value = false }
}
function configure(reuse = false) {
  trial.value = reuse && current.value ? { ...structuredClone(current.value.config), dataset_id: 'campus-v2' } : structuredClone(defaults)
  submitError.value = ''
  estimate.value = 0
  open.value = true
  model.value = '读取中…'
  getRuntime().then(info => {
    if (!estimate.value) model.value = info.generation === 'configured' ? info.model + (info.personal ? ' · 管理员配置' : ' · 服务器默认') : '请先在顶部模型设置中保存对话模型'
  }).catch(() => { model.value = '读取失败，请运行检查' })
}
async function start() {
  if (starting.value || checking.value) return
  if (!estimate.value) return
  starting.value = true
  submitError.value = ''
  const key = ++revision
  window.clearTimeout(timer)
  try {
    const run = await experiments.start(trial.value)
    if (key !== revision) return
    report.value = 'records'
    open.value = false
    history.value.items = [run, ...history.value.items]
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
      <h1>实验分析中心</h1>
      <div>
        <el-button :disabled="loading || exporting || starting" @click="load()"><RefreshCw :size="16" />刷新记录</el-button>
        <el-button type="primary" :disabled="loading || exporting || running" @click="configure()"><Plus :size="16" />新建实验</el-button>
      </div>
    </header>
    <nav class="view-switch" aria-label="实验分析">
      <button v-for="(title,key) in reports" :key="key" :aria-pressed="report===key" @click="report=key">{{ title }}</button>
    </nav>
    <section v-if="report==='records' && history.items.length" class="admin-card summary">
      <button class="batch" v-for="r in history.items" :key="r.id" @click="load(r.id)" :aria-pressed="current?.id===r.id">
        <strong>{{ r.config.name || r.id }}</strong><span>{{ r.model }}</span>
        <span>{{ formatTime(r.created_at) }}</span><span>{{ statuses[r.status] }} · {{r.completed}} / {{r.total}}</span>
      </button>
    </section>
    <section v-if="current" class="admin-card summary">
      <div class="admin-tools">
        <select aria-label="实验记录" :value="current.id" :disabled="exporting" @change="load(($event.target as HTMLSelectElement).value)">
          <option v-for="r in history.items" :key="r.id" :value="r.id">{{ r.config.name || r.id }} · {{r.model}} · {{ formatTime(r.created_at) }} · {{ statuses[r.status] }}</option>
        </select>
        <el-button :disabled="running || loading || starting" @click="configure(true)">复用参数</el-button>
        <strong role="status">{{ statuses[current.status] }} · {{ current.completed }} / {{ current.total }}</strong>
        <FormalArchive v-if="result" :result="result" />
        <el-button v-if="result" :loading="exporting" @click="download(current.id)"><Download :size="16" />导出全部 CSV</el-button>
      </div>
      <p>{{current.model}} · {{current.source}}　存档目录 <code>./experiments/runs/{{current.id}}/</code></p>
      <progress v-if="active && current.total" :value="current.completed" :max="current.total" aria-label="实验进度" />
      <p>{{ current.config.dataset_id }} · {{ current.config.scenes.length }} 个场景 · {{ current.config.groups.length }} 组方法 · {{ current.config.repeats }} 轮 · Top K {{ current.config.top_k }} · 种子 {{ current.config.seed }} · 预热 {{current.config.warmup || 0}} 轮 · 超时 {{current.config.timeout_ms ? current.config.timeout_ms+" ms" : "默认"}}</p>

      <div v-if="current.status === 'failed'" class="form-error" role="alert">实验失败 · {{ current.error || '后端未提供失败原因' }}</div>
      <div v-if="exportError" class="form-error" role="alert">{{ exportError }}</div>
    </section>
    <AsyncState :loading="loading && !current" :error="fault" :empty="!current" empty-title="暂无实验记录" empty-text="点击新建实验，选择场景、方法和轮数。" @retry="load(current?.id)">
      <ExperimentOverview v-if="result && (report==='overview'||report==='batches')" :key="report+result.run.id"
        :result="result" :runs="history.items" :compare="report==='batches'" />
      <ExperimentResults v-else-if="result && report!=='records'" :key="result.run.id" :result="result" :compare="report==='compare'" />
      <p v-else-if="result" class="notice">结果已保存。切换到实验总览、场景分析或批次对比查看。</p>


    </AsyncState>
    <el-dialog v-model="open" @closed="estimate=0" title="新建实验" width="min(540px, 92vw)" :close-on-click-modal="false" :show-close="!starting && !checking" :close-on-press-escape="!starting && !checking">
      <el-input v-model="trial.name" maxlength="80" aria-label="实验名称" placeholder="实验名称（可选）" :disabled="checking || starting"/>
      <p>生成模型 · {{model}}</p>
      <p>隔离题库 {{ trial.dataset_id }} · Top K {{trial.top_k}} · 种子 {{trial.seed}}</p>
      <h3>实验场景</h3>
      <ElCheckboxGroup v-model="trial.scenes" :disabled="starting || checking">
        <el-checkbox v-for="(label,key) in scenes" :key="key" :value="key">{{ label }}</el-checkbox>
      </ElCheckboxGroup>
      <h3>实验方法</h3>
      <ElCheckboxGroup v-model="trial.groups" :disabled="starting || checking">
        <el-checkbox v-for="(label,key) in methods" :key="key" :value="key">{{ label }}</el-checkbox>
      </ElCheckboxGroup>
      <p class="notice" :class="{ warning: trial.groups.includes('chain') }">运行前检查不调用模型。启动后会发送实验题目与文本，可能产生费用。C 组还会向独立实验合约写入交易。</p>
      <h3>每题轮数</h3>
      <ElInputNumber v-model="trial.repeats" aria-label="每题轮数" :min="1" :max="10" :precision="0" :disabled="starting || checking" />
      <details class="advanced">
        <summary>高级参数</summary>
        <label>检索 Top K <ElInputNumber v-model="trial.top_k" :min="1" :max="10" :precision="0" :disabled="starting || checking"/></label>
        <label>随机种子 <ElInputNumber v-model="trial.seed" :min="0" :max="2147483647" :precision="0" :disabled="starting || checking"/></label>
        <label>预热轮数 <ElInputNumber v-model="trial.warmup" :min="0" :max="10" :precision="0" :disabled="starting || checking"/></label>
        <label>超时毫秒（0 为默认） <ElInputNumber v-model="trial.timeout_ms" :min="0" :max="600000" :precision="0" :step="1000" :disabled="starting || checking"/></label>
      </details>
      <p v-if="estimate" class="notice" role="status">题库{{trial.groups.includes('chain')?'与链服务':''}}检查通过 · 共 {{ estimate }} 次评测，不含预热。模型调用以运行结果为准。</p>
      <div v-if="submitError" role="alert" class="form-error">{{ submitError }}</div>
      <template #footer>
        <el-button :disabled="starting || checking" @click="open = false">取消</el-button>
        <el-button :loading="checking" :disabled="starting || !trial.scenes.length || !trial.groups.length || !trial.repeats" @click="check">运行前检查</el-button>
        <el-button type="primary" :loading="starting" :disabled="!estimate || checking || !trial.scenes.length || !trial.groups.length || !trial.repeats" @click="start">启动实验</el-button>
      </template>
    </el-dialog>
  </div>
</template>
<style scoped>
.batch{display:grid;width:100%;grid-template-columns:2fr 1fr 1fr 1fr;text-align:left;color:inherit;gap:10px;padding:14px;background:white;border:0;border-bottom:1px solid #e0ebe6;overflow-wrap:anywhere}
.batch[aria-pressed=true],.batch:hover{background:#eaf6f1}
@media(max-width:800px){.batch{grid-template-columns:1fr 1fr}}

.view-switch{display:flex;flex-wrap:wrap;gap:18px;margin:0 0 18px;border-bottom:1px solid #d5e3dc}
.view-switch button{border:none;background:none;padding:9px 0 13px;color:#53675f;font-size:15px}
.view-switch button[aria-pressed=true]{border-bottom:3px solid #166659;color:#124d44;font-weight:bold}

.advanced{margin:16px 0}
.advanced label{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-top:10px}
.summary { margin-bottom:16px }
.summary p { font-size:13px; line-height:1.8; color:#5b7269 }

.summary .admin-tools { margin-bottom:10px }
.summary .admin-tools .el-button { margin-left:auto }
progress { width:100%; accent-color:var(--color-primary) }
.experiment :deep(select) { max-width:100%; min-width:88px; height:34px; padding:0 10px; font:inherit; color:inherit; border:1px solid var(--el-border-color); border-radius:7px; background:white }
h3 { margin:22px 0 6px; font-size:14px }
@media(max-width:760px){ .summary .admin-tools .el-button { margin-left:0 } }
</style>

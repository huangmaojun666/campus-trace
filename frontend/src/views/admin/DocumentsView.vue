<script setup lang="ts">
import { notifyDocuments, useLiveRefresh } from '@/composables/useLiveRefresh'
import { useRoute } from 'vue-router'
import { onUnmounted, ref } from 'vue'
import { Plus, Search, FileCheck2, Layers, ArrowRight } from 'lucide-vue-next'
import { ElAlert } from 'element-plus'
import { documents, versions, reviewQueue, publicationSummary } from '@/api/admin/documents'
import { formatTime } from '@/utils/format'
import { type ApiError, errorText } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { useAsync } from '@/composables/useAsync'
import type { Document, Status, Version } from '@/types/api'
import AdminTable from '@/components/admin/AdminTable.vue'
import DocumentUpload from '@/components/admin/DocumentUpload.vue'
import ReviewDrawer from '@/components/admin/ReviewDrawer.vue'
import VersionBadge from '@/components/admin/VersionBadge.vue'
import OriginalDownload from '@/components/admin/OriginalDownload.vue'

const props = defineProps<{ reviewing?: boolean }>()
const user = useAuthStore().user!
const publisher = user.role === 'publisher'
const labels = { pending: '待审核', active: '已生效', expired: '已替换', rejected: '已驳回', revoked: '已废止' }
const route = useRoute()
const filterKey = 'zhiyuan.documents.' + user.id + '.' + route.path
const savedFilters = new URLSearchParams(sessionStorage.getItem(filterKey) || '')
const initial = route.query.status || savedFilters.get('status')
const q = ref(savedFilters.get('q') || '')
const status = ref<Status | ''>(props.reviewing ? (initial === 'active' || initial === 'rejected' || initial === 'revoked' ? initial : 'pending') :
  (typeof initial === 'string' && Object.hasOwn(labels,initial) ? initial as Status : ''))
const size = 10, page = ref(Number(savedFilters.get('page')) || 1)
const {data:queue, run:refreshQueue, error:queueError} = useAsync(reviewQueue)
function waitingTime(value:string) {
  const minutes = Math.max(0, Math.floor((Date.now()-Date.parse(value))/60000))
  return minutes >= 1440 ? Math.floor(minutes/1440)+' 天' : minutes >= 60 ? Math.floor(minutes/60)+' 小时' : minutes+' 分钟'
}
let autoPending = false
let applied = { q: q.value, status: status.value }
const { data, loading, error, run:load, refresh:reload } = useAsync(() => documents({
  ...applied, page: page.value, size, org_id: publisher || props.reviewing ? user.org_id : undefined,
}))
const publication = useAsync(publicationSummary)
const changedRows = ref<string[]>([])
const syncLabels = {processing:'登记中', failed:'登记异常'}
const publicationLabels = {pending:'待审核',processing:'登记中',active:'已生效',rejected:'已驳回',revoked:'已废止',failed:'登记异常'}
const updated = ref('')
useLiveRefresh(() => {
  if (!loading.value && !selected.value && !uploading.value && !syncing.value) {
    if (autoPending) { autoPending = false; status.value = ''; applied.status = '' }
    changedRows.value = []
    void run(true)
  }
})
async function run(background = false) {
  const filters = { ...applied, status:autoPending ? '' : applied.status, page:String(page.value) }
  sessionStorage.setItem(filterKey, new URLSearchParams(filters).toString())
  const previous = data.value?.items
  if (props.reviewing) void refreshQueue()
  if (publisher) void publication.refresh()
  await (background ? reload() : load())
  if (background && previous && data.value) {
    const changesThisPage = data.value.items.filter(row => previous.some(old => old.id===row.id &&
      (old.latest?.status !== row.latest?.status || old.latest?.sync !== row.latest?.sync || old.latest_v !== row.latest_v)))
    if (changesThisPage.length) changedRows.value = changesThisPage.map(row => row.title+' · V'+row.latest_v+' '+(row.latest ? (row.latest.sync==='confirmed'?labels[row.latest.status]:syncLabels[row.latest.sync]) : ''))
  }
  if (!error.value) updated.value = formatTime(new Date().toISOString())
  if (data.value && !data.value.items.length && page.value > 1) change(1)
}
function change(n: number) { page.value = n; run() }
function search() { autoPending = false; applied = { q: q.value.trim(), status: status.value }; change(1) }
const target = ref<Document>(), uploading = ref(false), selected = ref<Version>()
const baseline = ref<Version>()
const notice = ref(''), warning = ref(false), syncing = ref(false)
function open(row?: Document) { target.value = row; uploading.value = true; notice.value = '' }
function close() { uploading.value = false; selected.value = undefined }
function blocked(e: ApiError) {
  close()
  warning.value = true
  notice.value = errorText(e) + (e.status === 409 ? '。请核对刷新后的版本，再决定是否重试。' : '')
  run()
}
let timer: number, timeout: number
let disposed = false
onUnmounted(() => { disposed = true; window.clearTimeout(timer); window.clearTimeout(timeout) })
function saved(value: Version) {
  close()
  if (publisher) {
    // 提交后的待审核筛选只用于定位新稿，刷新后可以看到审批结果。
    q.value = ''
    status.value = 'pending'
    applied = { q:'', status:status.value }
    autoPending = true
    change(1)
  } else search()
  const label = '《' + value.title + '》V' + value.v
  let finished = false
  function finish(message: string, failed = false) {
    finished = true
    window.clearTimeout(timeout)
    window.clearTimeout(timer)
    notice.value = label + ' ' + message
    warning.value = failed
    notifyDocuments()
    if (syncing.value) run()
    syncing.value = false
  }
  async function poll() {
    if (disposed) return
    try {
      const found = (await versions(value.doc_id)).find(v => v.v === value.v)
      if (disposed || finished) return
      if (found && found.sync !== 'processing') return report(found)
      timer = window.setTimeout(poll, 2000)
    } catch (e) { if (!disposed && !finished) finish('查询登记状态失败，' + errorText(e), true) }
  }
  function report(v: Version) {
    if (v.sync === 'failed') return finish('登记失败，请联系管理员核对。', true)
    if (v.sync === 'confirmed') return finish('登记已确认 · ' + labels[v.status])
    syncing.value = true
    warning.value = false
    notice.value = label + ' 正在等待登记确认…'
    timeout = window.setTimeout(() => {
      if (!disposed) finish('登记仍待确认，请稍后刷新。', true)
    }, 30000)
    timer = window.setTimeout(poll, 2000)
  }
  report(value)
}
run()
</script>
<template>
  <header class="admin-head">
    <h1>{{ reviewing ? '文档审核' : '文档管理' }}</h1>
    <el-button v-if="publisher" type="primary" :disabled="syncing" @click="open()"><Plus :size="16" />新建文档</el-button>
  </header>
  <p class="muted small sync-note" aria-live="off">上次同步 {{ updated || '—' }} · 返回页面时自动更新 <button class="text-link" :disabled="loading || syncing" @click="run()">立即刷新</button></p>
  <el-alert v-if="changedRows.length" :title="'文档状态已更新 · '+changedRows.join('、')" type="info" @close="changedRows=[]"/>
  <div v-if="reviewing || publisher" class="workflow">
    <div class="role-summary">
      <component :is="reviewing ? FileCheck2 : Layers" :size="26"/>
      <div><strong>{{ reviewing ? '本机构审核' : '制度发布' }}</strong>
        <p>{{ reviewing ? '核对变更和送审正文后，填写独立审核意见。' : '审核通过前，学生仍使用当前生效版。' }}</p>
      </div>
    </div>
    <div v-if="reviewing" class="queue">
      <button v-for="key in (['pending','active','rejected','revoked'] as const)" :key="key" :aria-pressed="status===key"
        @click="status=key;search()">{{ labels[key] }}</button>
    </div>
    <div v-else class="steps"><span>01 提交文件</span><ArrowRight/><span>02 登记确认</span><ArrowRight/><span>03 独立审核</span><ArrowRight/><span>04 生效</span></div>
  </div>
  <section v-if="publisher && publication.data.value" class="publication">
    <h2>本机构发布进度 <small>每份制度按最新版统计</small></h2>
    <div class="insight-grid">
      <article v-for="(label,key) in publicationLabels" :key="key" class="admin-card">
        {{label}}<strong :class="{attention: (key==='failed'||key==='rejected') && publication.data.value[key]}">{{publication.data.value[key]}}</strong>
      </article>
    </div>
  </section>
  <p v-if="publication.error.value" role="alert">{{publication.error.value}}</p>
  <div v-if="reviewing && queue" class="queue-counts">
    <strong>待审核 {{queue.pending}}</strong><span>我今日已审 {{queue.today}}</span>
    <span>历次驳回 {{queue.rejected}}</span><span>登记异常 {{queue.failed}}</span>
  </div>
  <p v-if="queueError" role="alert">{{queueError}}</p>
  <section class="admin-card">
    <form class="admin-tools" @submit.prevent="search">
      <el-input v-model="q" placeholder="搜索文档标题" aria-label="文档标题关键词" clearable />
      <el-select v-if="!reviewing" v-model="status" placeholder="全部状态" aria-label="版本状态" @change="search">
        <el-option label="全部状态" value="" />
        <template v-for="(label, key) in labels" :key="key">
          <el-option :label="label" :value="key" />
        </template>
      </el-select>
      <el-button type="primary" native-type="submit"><Search :size="15" />查询</el-button>
      <el-button @click="q = ''; status = reviewing ? 'pending' : ''; search()">重置</el-button>
    </form>
    <el-alert v-if="notice" :title="notice" :type="warning ? 'warning' : syncing ? 'info' : 'success'" :closable="!syncing" show-icon @close="notice = ''" />
    <AdminTable :empty-title="reviewing && status==='pending' && !applied.q ? '当前没有待审核的制度' : undefined"
      :empty-text="reviewing && status==='pending' && !applied.q ? '可切换到已生效，查看版本历史和审批凭证。' : undefined"
      :loading="loading" :error="error" :page="page" :size="size" :total="data?.total || 0" @change="change" @retry="run()">
      <template #columns><th>文档标题</th><th>发布机构</th><th>当前生效版</th><th>最新版</th><th>操作</th></template>
      <tr v-for="row in data?.items" :key="row.id">
        <td><strong>{{ row.title }}</strong><small :title="row.id">{{ row.id.length > 16 ? row.id.slice(0,8)+'…'+row.id.slice(-4) : row.id }}</small></td>
        <td>{{ row.latest?.org_name || row.org_id }}
          <template v-if="reviewing && row.latest?.status==='pending'">
            <small>提交人 {{row.latest.author_id}}</small>
            <small>{{formatTime(row.latest.created_at)}} · 等待 {{waitingTime(row.latest.created_at)}}</small>
          </template>
        </td>
        <td><VersionBadge v-if="row.active" :version="row.active" /><span v-else class="muted">暂无</span></td>
        <td>
          <template v-if="row.latest">
            <VersionBadge :version="row.latest" />
            <small v-if="publisher && row.latest.comment" class="opinion">审核意见 · {{row.latest.comment}}</small>
            <div><OriginalDownload :key="row.latest.v" :version="row.latest" /></div>
          </template>
          <span v-else>请刷新</span>
        </td>
        <td>
          <RouterLink :to="'/admin/versions/' + encodeURIComponent(row.id) + (reviewing ? '?from=reviews&amp;status='+status : '')">版本历史</RouterLink>
          <el-button v-if="publisher && row.org_id === user.org_id" link type="primary"
            :disabled="syncing || !row.latest || !!row.unconfirmed || row.history.some(v => v.status === 'pending')" @click="open(row)">提交新版</el-button>
          <template v-if="reviewing && (applied.status==='pending' || applied.status==='active') && user.role === 'reviewer' && row.org_id === user.org_id">
            <template v-for="v in row.history" :key="v.v">
              <template v-if="v.status === applied.status">
              <details v-if="v.status==='active'"><summary>更多操作</summary>
                <el-button link type="danger" :disabled="syncing || !!row.unconfirmed || v.author_id===user.id" @click="notice='';baseline=row.active;selected=v">废止 V{{v.v}}</el-button>
              </details>
              <el-button v-else link type="primary" :disabled="syncing || !!row.unconfirmed || v.author_id === user.id"
                @click="notice = ''; baseline = row.active; selected = v">{{ v.author_id === user.id ? '不可自审' : '审核' }} V{{ v.v }}</el-button>
              </template>
            </template>
          </template>
          <small v-if="applied.status && (!reviewing || applied.status==='rejected' || applied.status==='revoked')">匹配{{labels[applied.status]}}版本 · {{row.history.filter(v => v.status===applied.status).map(v=>'V'+v.v).join('、')}}</small>
          <small v-if="row.unconfirmed">V{{ row.unconfirmed.v }} {{ row.unconfirmed.sync === 'failed' ? '登记失败，请联系管理员对账' : '待确认，请稍后刷新' }}</small>
        </td>
      </tr>
    </AdminTable>
  </section>
  <DocumentUpload v-if="uploading" @refresh="run()" :target="target" :org="user.org_id" @close="close" @saved="saved" @blocked="blocked" />
  <ReviewDrawer v-if="selected" :active="baseline" :version="selected" @close="close" @saved="saved" @blocked="blocked" />
</template>
<style scoped>
.sync-note,.publication{margin-bottom:16px}
.publication h2{font-size:16px;margin-bottom:10px}
.publication small{font-size:12px;font-weight:400;color:#526e63}
.publication strong{display:block;font-size:24px;margin-top:6px}
.attention{color:#b14323}
.opinion{white-space:normal;overflow-wrap:anywhere;max-width:260px}
.queue{flex-wrap:wrap}

.queue-counts{display:flex;gap:20px;flex-wrap:wrap;color:#135546;margin:0 0 16px;padding:16px;background:#e7f3ee;border-radius:12px}

.workflow,.role-summary,.steps,.queue{display:flex;align-items:center;gap:12px}
.workflow{background:#123f38;color:white;padding:22px 24px;flex-wrap:wrap;justify-content:space-between;border-radius:14px;margin-bottom:18px}
.role-summary strong{font-size:20px}
.role-summary p{color:#c6ded5;margin:5px 0 0;font-size:14px}
.queue button{border:1px solid #ffffff40;background:transparent;color:white;border-radius:8px;padding:10px 15px;font:inherit}
.queue button[aria-pressed=true]{background:#e0f5e9;color:#12433a}
.steps{font-size:14px;flex-wrap:wrap}
.steps svg{width:16px;color:#7ec2ad}
@media(max-width:760px){.workflow{padding:16px}.steps{gap:6px;font-size:12px}}

.el-alert { margin-bottom:16px }
td:first-child { min-width:160px }
td:nth-child(n+3) { white-space:nowrap; min-width:130px }
td a { margin-right:14px; color:var(--el-color-primary) }
@media (max-width:760px) {
  :deep(.admin-scroll thead) { position:absolute; clip-path:inset(50%); width:1px; overflow:hidden }
  .admin-scroll tr { display:grid; grid-template-columns:1fr 1fr; padding:12px 0; border-block-start:1px solid var(--color-border) }
  .admin-scroll tr td { padding:7px 4px; min-width:0; max-width:none; border:none }
  td:first-child, td:last-child { grid-column:1/-1 }
  td:nth-child(2) { grid-column:1/-1; color:var(--el-text-color-secondary) }
  td:nth-child(3)::before, td:nth-child(4)::before { display:block; margin-bottom:6px; color:var(--el-text-color-secondary) }
  td:nth-child(3)::before { content:'当前生效版' }
  td:nth-child(4)::before { content:'最新版' }
}
</style>

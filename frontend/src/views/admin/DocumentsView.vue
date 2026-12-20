<script setup lang="ts">
import { onUnmounted, ref } from 'vue'
import { Plus, Search } from 'lucide-vue-next'
import { ElAlert } from 'element-plus'
import { documents, versions } from '@/api/admin/documents'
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
const q = ref(''), status = ref<Status | ''>(props.reviewing ? 'pending' : '')
const size = 10, page = ref(1)
let applied = { q: '', status: status.value }
const { data, loading, error, run } = useAsync(() => documents({
  ...applied, page: page.value, size, org_id: publisher ? user.org_id : undefined,
}))
function change(n: number) { page.value = n; run() }
function search() { applied = { q: q.value.trim(), status: status.value }; change(1) }
const target = ref<Document>(), uploading = ref(false), selected = ref<Version>()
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
  if (publisher) { q.value = ''; status.value = 'pending' }
  search()
  const label = '《' + value.title + '》V' + value.v
  let finished = false
  function finish(message: string, failed = false) {
    finished = true
    window.clearTimeout(timeout)
    window.clearTimeout(timer)
    notice.value = label + ' ' + message
    warning.value = failed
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
  <section class="admin-card">
    <form class="admin-tools" @submit.prevent="search">
      <el-input v-model="q" placeholder="搜索文档标题" aria-label="文档标题关键词" clearable />
      <el-select v-model="status" aria-label="版本状态" @change="search">
        <el-option v-if="!reviewing" label="全部状态" value="" />
        <template v-for="(label, key) in labels" :key="key">
          <el-option v-if="!reviewing || key === 'pending' || key === 'active'" :label="label" :value="key" />
        </template>
      </el-select>
      <el-button type="primary" native-type="submit"><Search :size="15" />查询</el-button>
      <el-button @click="q = ''; status = reviewing ? 'pending' : ''; search()">重置</el-button>
    </form>
    <el-alert v-if="notice" :title="notice" :type="warning ? 'warning' : syncing ? 'info' : 'success'" :closable="!syncing" show-icon @close="notice = ''" />
    <AdminTable :loading="loading" :error="error" :page="page" :size="size" :total="data?.total || 0" @change="change" @retry="run">
      <template #columns><th>文档标题</th><th>发布机构</th><th>当前生效版</th><th>最新版</th><th>操作</th></template>
      <tr v-for="row in data?.items" :key="row.id">
        <td><strong>{{ row.title }}</strong><small>{{ row.id }}</small></td>
        <td>{{ row.latest?.org_name || row.org_id }}</td>
        <td><VersionBadge v-if="row.active" :version="row.active" /><span v-else class="muted">暂无</span></td>
        <td>
          <template v-if="row.latest">
            <VersionBadge :version="row.latest" />
            <div><OriginalDownload :key="row.latest.v" :version="row.latest" /></div>
          </template>
          <span v-else>请刷新</span>
        </td>
        <td>
          <RouterLink :to="'/admin/versions/' + encodeURIComponent(row.id)">版本历史</RouterLink>
          <el-button v-if="publisher && row.org_id === user.org_id" link type="primary"
            :disabled="syncing || !row.latest || !!row.unconfirmed || row.history.some(v => v.status === 'pending')" @click="open(row)">提交新版</el-button>
          <template v-if="reviewing && user.role === 'reviewer' && row.org_id === user.org_id">
            <template v-for="v in row.history" :key="v.v">
              <el-button v-if="v.status === applied.status" link type="primary" :disabled="syncing || !!row.unconfirmed || v.author_id === user.id"
                @click="notice = ''; selected = v">{{ v.author_id === user.id ? '不可自审' : v.status === 'pending' ? '审核' : '废止' }} V{{ v.v }}</el-button>
            </template>
          </template>
          <small v-if="row.unconfirmed">V{{ row.unconfirmed.v }} {{ row.unconfirmed.sync === 'failed' ? '登记失败，请联系管理员对账' : '待确认，请稍后刷新' }}</small>
        </td>
      </tr>
    </AdminTable>
  </section>
  <DocumentUpload v-if="uploading" :target="target" :org="user.org_id" @close="close" @saved="saved" @blocked="blocked" />
  <ReviewDrawer v-if="selected" :version="selected" @close="close" @saved="saved" @blocked="blocked" />
</template>
<style scoped>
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

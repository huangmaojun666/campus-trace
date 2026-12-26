<script setup lang="ts">
import { reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Search } from 'lucide-vue-next'
import { organizations } from '@/api/admin'
import { bases, getBase, createBase, editBase, deleteBase } from '@/api/admin/kb'
import { ApiError, errorText } from '@/api/request'
import AdminTable from '@/components/admin/AdminTable.vue'
import { useAsync } from '@/composables/useAsync'
import { useAuthStore } from '@/stores/auth'
import type { KB } from '@/types/api'

const user = useAuthStore().user!
const defaults = () => ({ q: '', org_id: '', category: '', enabled: undefined as boolean | undefined })
const filters = reactive(defaults())
let applied = defaults()
const page = ref(1), size = 10
const actionError = ref('')
const orgs = useAsync(organizations)
const orgName = (id: string) => orgs.data.value?.find(o => o.id === id)?.name || id
const { data, loading, error, run } = useAsync(() => bases({ ...applied, page: page.value, size }))
function change(n: number) { page.value = n; actionError.value = ''; run() }
function search(reset = false) {
  if (reset) Object.assign(filters, defaults())
  applied = { ...filters, q: filters.q.trim(), category: filters.category.trim() }
  change(1)
}
function refresh() { actionError.value = ''; orgs.run(); run() }
refresh()

const busy = ref(false), open = ref(false), failure = ref('')
const form = reactive({ id: '', name: '', category: '' })
async function edit(row?: KB) {
  busy.value = true
  failure.value = actionError.value = ''
  try {
    const detail = row && await getBase(row.id)
    Object.assign(form, { id: detail?.id || '', name: detail?.name || '', category: detail?.category || '' })
    open.value = true
  } catch (e) { actionError.value = errorText(e); run() }
  finally { busy.value = false }
}
async function save() {
  if (busy.value) return
  const fields = { name: form.name.trim(), category: form.category.trim() }
  if (!fields.name || !fields.category) { failure.value = '请填写知识库名称和类别'; return }
  busy.value = true
  failure.value = ''
  try {
    if (form.id) await editBase(form.id, fields)
    else await createBase({ ...fields, org_id: user.org_id })
    open.value = false
    ElMessage.success(form.id ? '知识库已更新' : '知识库已创建')
    if (form.id) change(1)
    else search(true)
  } catch (e) {
    if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
      open.value = false
      actionError.value = errorText(e)
      run()
    } else failure.value = errorText(e)
  }
  finally { busy.value = false }
}
async function confirmChange(row: KB, remove = false) {
  const action = remove ? '删除' : row.enabled ? '停用' : '启用'
  const note = remove ? '只能删除空知识库，删除后无法恢复。' : row.enabled
    ? '学生将无法检索此库，历史记录保留。' : '学生将可检索此库中的生效文档。'
  try {
    await ElMessageBox.confirm('确认' + action + '「' + row.name + '」？' + note, action + '知识库',
      { confirmButtonText: '确认' + action, cancelButtonText: '取消', type: 'warning' })
  } catch { return }
  busy.value = true
  actionError.value = ''
  try {
    if (remove) await deleteBase(row.id)
    else await editBase(row.id, { enabled: !row.enabled })
    ElMessage.success('知识库已' + action)
    const leavesPage = remove || applied.enabled !== undefined
    change(leavesPage && data.value?.items.length === 1 ? Math.max(1, page.value - 1) : page.value)
  } catch (e) {
    if (remove && e instanceof ApiError && e.status === 409) {
      actionError.value = '「' + row.name + '」非空，无法删除。可停用知识库以停止检索。' + errorText(e)
    } else actionError.value = errorText(e)
    run()
  } finally { busy.value = false }
}
</script>
<template>
  <header class="admin-head">
    <h1>知识库管理</h1>
    <el-button type="primary" :disabled="busy || orgs.loading.value || !!orgs.error.value" @click="edit()"><Plus :size="16" />新建知识库</el-button>
  </header>
  <section class="admin-card">
    <form class="admin-tools" @submit.prevent="search()">
      <el-input v-model="filters.q" clearable aria-label="搜索知识库" placeholder="知识库名称" />
      <el-select v-model="filters.org_id" clearable filterable aria-label="筛选机构" placeholder="全部机构">
        <el-option v-for="org in orgs.data.value" :key="org.id" :label="org.name" :value="org.id" />
      </el-select>
      <el-input v-model="filters.category" clearable aria-label="筛选类别" placeholder="输入完整类别" />
      <el-select v-model="filters.enabled" clearable aria-label="筛选状态" placeholder="全部状态">
        <el-option label="已启用" :value="true" /><el-option label="已停用" :value="false" />
      </el-select>
      <el-button native-type="submit" type="primary"><Search :size="15" />查询</el-button>
      <el-button @click="search(true)">重置</el-button>
    </form>
    <p v-if="actionError" class="form-error" role="alert">{{ actionError }}</p>
    <AdminTable :loading="loading || orgs.loading.value" :error="error || orgs.error.value" :total="data?.total || 0"
      :page="page" :size="size" @change="change" @retry="refresh">
      <template #columns><th>知识库名称</th><th>所属机构</th><th>类别</th><th>文档总数</th><th>生效文档 / 片段</th><th>状态</th><th>操作</th></template>
      <tr v-for="row in data?.items" :key="row.id">
        <td>{{ row.name }}</td><td>{{ orgName(row.org_id) }}</td><td>{{ row.category }}</td><td>{{ row.document_count }}</td><td>{{row.active_count ?? '—'}} / {{row.chunk_count ?? '—'}}</td>
        <td><el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '已启用' : '已停用' }}</el-tag></td>
        <td v-if="row.org_id === user.org_id">
          <el-button link type="primary" :disabled="busy" @click="edit(row)">编辑</el-button>
          <el-button link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy" @click="confirmChange(row)">{{ row.enabled ? '停用' : '启用' }}</el-button>
          <el-button v-if="user.role === 'admin'" link type="danger" :disabled="busy" @click="confirmChange(row, true)">删除</el-button>
        </td>
        <td v-else>只读</td>
      </tr>
    </AdminTable>
  </section>
  <el-dialog v-model="open" :title="form.id ? '编辑知识库' : '新建知识库'" width="min(430px, 92vw)"
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy">
    <form class="editor" @submit.prevent="save">
      <span>所属机构 · {{ orgName(user.org_id) }}</span>
      <label>知识库名称<el-input v-model="form.name" maxlength="120" aria-label="知识库名称" /></label>
      <label>类别<el-input v-model="form.category" maxlength="120" aria-label="类别" /></label>
      <p v-if="failure" class="form-error" role="alert">{{ failure }}</p>
      <div><el-button :disabled="busy" @click="open = false">取消</el-button><el-button type="primary" native-type="submit" :loading="busy">保存</el-button></div>
    </form>
  </el-dialog>
</template>
<style scoped>
.editor { display:grid; gap:16px; padding:6px }
.editor label { display:grid; gap:6px }
.editor > div { text-align:right }
</style>

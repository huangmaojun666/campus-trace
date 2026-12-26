<script setup lang="ts">
import { reactive, ref } from 'vue'
import { Search } from 'lucide-vue-next'
import { logs, users } from '@/api/admin'
import { formatTime } from '@/utils/format'
import { useAsync } from '@/composables/useAsync'
import AdminTable from '@/components/admin/AdminTable.vue'

const actions: Record<string, string> = {
  'experiment.start':'启动实验','kb.create':'创建知识库','kb.update':'修改知识库','kb.delete':'删除知识库',
  login: '登录', logout: '退出登录', 'user.register': '学生注册', 'user.create': '创建账号',
  'user.update': '更新账号', 'org.create': '创建机构', 'org.update': '更新机构',
  'document.publish': '发布文档', 'document.active': '批准版本', 'document.rejected': '驳回版本', 'document.revoked': '废止版本',
}
const results: Record<string,string> = {ok:'成功', processing:'等待确认', confirmed:'已确认', failed:'失败'}
const blank = { result: '', action: '', actor_id: '', target: '', start: '', end: '' }
const filters = reactive({ ...blank }), applied = ref({ ...blank })
const size = 10, page = ref(1)
const query = ref('')
const actors = useAsync(() => users({ q: query.value, page: 1, size: 30 }))
function findActors(q: string) { query.value = q; actors.run() }
findActors('')
const { data, loading, error, run } = useAsync(() => {
  const { actor_id, target, start, end } = applied.value
  // 后端采用左闭右开区间，结束日期包含当天。
  const midnight = (day: string) => Date.parse(day + 'T00:00:00+08:00')
  return logs({ page: page.value, size, actor_id, action: applied.value.action, result: applied.value.result, target: target.trim(),
    since: start ? new Date(midnight(start)).toISOString() : undefined,
    until: end ? new Date(midnight(end) + 86400000).toISOString() : undefined })
})
function change(n: number) { page.value = n; run() }
function search(reset = false) {
  if (reset) { Object.assign(filters, blank); findActors('') }
  applied.value = { ...filters }
  change(1)
}
search()
</script>
<template>
  <header class="admin-head"><h1>审计日志</h1><span class="muted">时间均为 UTC+8</span></header>
  <section class="admin-card">
    <form class="admin-tools" @submit.prevent="search()">
      <el-select v-model="filters.actor_id" filterable remote clearable allow-create :remote-method="findActors"
        :loading="actors.loading.value" placeholder="操作人或 ID" aria-label="操作人" no-data-text="请输入账号或 ID">
        <el-option v-for="u in actors.data.value?.items" :key="u.id" :label="u.display_name + ' (' + u.username + ')'" :value="u.id" />
      </el-select>
      <el-select v-model="filters.action" clearable placeholder="全部操作" aria-label="操作类型">
        <el-option v-for="(label,key) in actions" :key="key" :value="key" :label="label"/>
      </el-select>
      <el-select v-model="filters.result" clearable placeholder="全部结果" aria-label="操作结果">
        <el-option v-for="(label,key) in results" :key="key" :value="key" :label="label"/>
      </el-select>
      <label>从 <input v-model="filters.start" type="date" aria-label="开始日期" :max="filters.end || '9999-12-31'" /></label>
      <label>至 <input v-model="filters.end" type="date" aria-label="结束日期" :min="filters.start" max="9999-12-31" /></label>
      <el-input v-model="filters.target" placeholder="目标（精确匹配）" aria-label="目标" clearable />
      <el-button type="primary" native-type="submit"><Search :size="15" />查询</el-button>
      <el-button @click="search(true)">重置</el-button>
    </form>
    <p v-if="actors.error.value" role="alert">操作人列表加载失败，可直接输入 ID。{{ actors.error.value }}</p>
    <AdminTable :loading="loading" :error="error" :page="page" :size="size" :total="data?.total || 0" @change="change" @retry="run">
      <template #columns><th>时间</th><th>操作人 ID</th><th>操作</th><th>目标</th><th>结果</th><th>请求编号</th></template>
      <tr v-for="row in data?.items" :key="row.id">
        <td>{{ formatTime(row.created_at).replace(' UTC+8', '') }}</td>
        <td><code>{{ row.actor_id }}</code></td>
        <td><b :class="{business:row.action.startsWith('document.')}">{{ actions[row.action] || row.action }}</b></td><td><RouterLink v-if="row.document_title" :to="'/admin/versions/'+encodeURIComponent(row.target.split('/')[0])">{{ row.document_title }} · V{{ row.target.split('/')[1] }}</RouterLink><code v-else>{{ row.target }}</code></td>
        <td><el-tag :type="['ok','confirmed'].includes(row.final_result || row.result) ? 'success' : 'warning'">{{ results[row.final_result || row.result] || row.result }}</el-tag>
          <small v-if="row.final_result">提交时 · {{ results[row.result] || row.result }} <span v-if="row.block_number != null"> · 区块 #{{ row.block_number }}</span></small></td>
        <td><details v-if="row.request_id.length>16"><summary>{{ row.request_id.slice(0,8) }}…{{ row.request_id.slice(-4) }}</summary><code>{{ row.request_id }}</code></details><code v-else>{{ row.request_id }}</code></td>
      </tr>
    </AdminTable>
  </section>
</template>
<style scoped>
summary{cursor:pointer;font-family:monospace}
.business{color:var(--color-primary);background:var(--color-primary-soft);border-radius:5px;padding:4px}

input { border:1px solid var(--el-border-color); border-radius:7px; color:inherit; padding:0 8px; height:32px; background:white }
code { font-size:12px; user-select:all }
td:first-child { min-width:145px }
td:last-child { min-width:175px }
</style>

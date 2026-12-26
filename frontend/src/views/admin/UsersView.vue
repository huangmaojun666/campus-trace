<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Search } from 'lucide-vue-next'
import { createUser, createOrg, editUser, editOrg, organizations, users, type Org, type UserFields } from '@/api/admin'
import { ApiError, errorText } from '@/api/request'
import { useAsync } from '@/composables/useAsync'
import { useAuthStore } from '@/stores/auth'
import { roleLabels } from '@/utils/format'
import type { Role, User } from '@/types/api'
import AdminTable from '@/components/admin/AdminTable.vue'
import HashValue from '@/components/common/HashValue.vue'

const auth = useAuthStore()
const orgMode = ref(false), page = ref(1), size = 10
const kind = computed(() => orgMode.value ? '机构' : '账号')
const filters = reactive({ q: '', role: undefined as Role | undefined, org_id: '', bound: undefined as boolean|undefined })
const applied = ref({ ...filters })
const { data: orgs, loading, error, run } = useAsync(organizations)
const list = useAsync(() => users({ ...applied.value, page: page.value, size }))
const rows = computed(() => orgMode.value
  ? orgs.value?.slice((page.value - 1) * size, page.value * size)
  : list.data.value?.items)
const orgMap = computed(() => new Map(orgs.value?.map(o => [o.id, o])))
function change(n: number) {
  page.value = n
  if (!orgMode.value) list.run()
}
function search(reset = false) {
  if (reset) Object.assign(filters, { q: '', role: undefined, org_id: '', bound: undefined })
  applied.value = { ...filters }
  change(1)
}
function refresh() { run(); change(page.value) }
watch(orgMode, () => { page.value = 1; refresh() }, { immediate: true })

let notice: ReturnType<typeof ElMessage> | undefined
const open = ref(false), busy = ref(false), failure = ref('')
const form = reactive({ id: '', username: '', password: '', name: '', role: 'student' as Role, org_id: '', account: '' })
const originalAccount = ref('')
function edit(row?: Org | User) {
  const user = row && 'username' in row ? row : undefined
  originalAccount.value = user?.account || ''
  Object.assign(form, { id: row?.id || '', username: user?.username || '', password: '',
    name: row && 'name' in row ? row.name : user?.display_name || '',
    role: user?.role || 'student', org_id: user?.org_id || '', account: originalAccount.value })
  failure.value = ''
  open.value = true
}
async function save() {
  if (busy.value) return
  busy.value = true
  failure.value = ''
  try {
    const name = form.name.trim()
    if (!name) throw new Error('名称不能为空')
    if (orgMode.value) {
      if (form.id) await editOrg(form.id, { name })
      else await createOrg(name)
    } else {
      if (!orgMap.value.get(form.org_id)?.enabled) throw new Error('请选择已启用的机构')
      const fields: UserFields = { display_name: name, role: form.role, org_id: form.org_id }
      // 编辑其他字段时省略原地址，避免覆盖其他管理员刚更新的绑定。
      const address = form.account.trim()
      if (address !== originalAccount.value && address.toLowerCase() !== originalAccount.value) {
        if (!address) throw new Error('暂不支持解绑，请保留原地址或填写新地址')
        if (!/^0x[0-9a-fA-F]{40}$/.test(address) || /^0x0{40}$/.test(address)) {
          throw new Error('请输入 0x 开头、后接 40 位十六进制字符的非零地址')
        }
        fields.account = address.toLowerCase()
        if (originalAccount.value) {
          try {
            await ElMessageBox.confirm('更换「' + form.username + '」的地址可能影响历史版本的身份核验。请确认新地址已配置签名和合约权限。',
              '更换链账户地址', { confirmButtonText: '确认更换', cancelButtonText: '取消', type: 'warning' })
          } catch { return }
        }
      }
      if (form.id) await editUser(form.id, fields)
      else {
        if (!form.username.trim() || !form.password) throw new Error('请填写用户名和初始密码')
        await createUser({ ...fields, username: form.username.trim(), password: form.password })
      }
    }
    open.value = false
    notice?.close(); notice = ElMessage.success(kind.value + '已保存')
    if (!form.id) search(true)
    else change(page.value)
    if (orgMode.value) run()
  } catch (e) {
    failure.value = errorText(e)
    if (e instanceof ApiError && e.status === 409) {
      if (!orgMode.value && form.account.trim()) failure.value += '。请核对用户名和链账户地址是否已被占用。'
      refresh()
    }
  } finally { busy.value = false }
}
async function toggle(row: Org | User) {
  const action = row.enabled ? '停用' : '启用'
  const name = 'username' in row ? row.username : row.name
  const note = row.enabled ? ('username' in row ? '该账号将退出登录。' : '该机构下所有账号将退出登录且无法登录。') : ''
  try {
    await ElMessageBox.confirm('确认' + action + '「' + name + '」？' + note, action + kind.value,
      { confirmButtonText: '确认' + action, cancelButtonText: '取消', type: 'warning' })
  } catch { return }
  busy.value = true
  try {
    await ('username' in row ? editUser : editOrg)(row.id, { enabled: !row.enabled })
    notice?.close(); notice = ElMessage.success(kind.value + '已' + action)
  } catch (e) { ElMessage.error(errorText(e)) }
  finally { busy.value = false; refresh() }
}
</script>
<template>
  <header class="admin-head">
    <h1>账号与机构</h1>
    <el-button type="primary" :disabled="busy || loading || !!error" @click="edit()"><Plus :size="16" />新建{{ kind }}</el-button>
  </header>
  <section class="admin-card">
    <div class="tabs">
      <button v-for="tab in [false,true]" :key="String(tab)" :aria-pressed="orgMode === tab" :disabled="busy" @click="orgMode = tab">{{ tab ? '机构管理' : '账号管理' }}</button>
    </div>
    <form v-if="!orgMode" class="admin-tools" @submit.prevent="search()">
      <el-input v-model="filters.q" clearable placeholder="用户名或显示名" aria-label="用户名或显示名" />
      <el-select v-model="filters.bound" clearable placeholder="全部链账户" aria-label="链账户绑定">
        <el-option label="已绑定" :value="true"/><el-option label="未绑定" :value="false"/>
      </el-select>
      <el-select v-model="filters.role" clearable placeholder="全部角色" aria-label="筛选角色">
        <el-option v-for="(label, role) in roleLabels" :key="role" :label="label" :value="role" />
      </el-select>
      <el-select v-model="filters.org_id" clearable filterable placeholder="全部机构" aria-label="筛选机构">
        <el-option v-for="o in orgs" :key="o.id" :label="o.name" :value="o.id" />
      </el-select>
      <el-button native-type="submit" type="primary"><Search :size="15" />查询</el-button>
      <el-button @click="search(true)">重置</el-button>
    </form>
    <AdminTable :loading="loading || (!orgMode && list.loading.value)" :error="error || (!orgMode ? list.error.value : '')"
      :page="page" :size="size" :total="(orgMode ? orgs?.length : list.data.value?.total) || 0" @change="change" @retry="refresh">
      <template #columns>
        <th>{{ kind }}名称</th><template v-if="!orgMode"><th>角色</th><th>所属机构</th><th>链账户地址</th></template><th>状态</th><th>操作</th>
      </template>
      <tr v-for="row in rows" :key="row.id">
        <template v-if="'username' in row">
          <td>{{ row.display_name }}<small>{{ row.username }}</small></td><td><span class="role" :class="row.role">{{ roleLabels[row.role] }}</span></td>
          <td>{{ orgMap.get(row.org_id)?.name || row.org_id }}<small v-if="orgMap.get(row.org_id)?.enabled === false">机构已停用</small></td>
          <td class="account">
            <HashValue v-if="row.account" label="链账户地址" :value="row.account" />
            <span v-else class="muted">未绑定</span>
          </td>
        </template>
        <td v-else>{{ row.name }}<small>{{ row.id }}</small></td>
        <td><el-tag :type="row.enabled ? 'success' : 'info'">{{ row.enabled ? '已启用' : '已停用' }}</el-tag></td>
        <td>
          <el-button link type="primary" :disabled="busy || (!orgMode && row.id === auth.user?.id)" @click="edit(row)">编辑</el-button>
          <el-button link :type="row.enabled ? 'danger' : 'primary'" :disabled="busy || row.id === (orgMode ? auth.user?.org_id : auth.user?.id)" @click="toggle(row)">{{ row.enabled ? '停用' : '启用' }}</el-button>
        </td>
      </tr>
    </AdminTable>
  </section>
  <el-dialog v-model="open" :title="(form.id ? '编辑' : '新建') + kind" width="min(480px, 94vw)" align-center :close-on-click-modal="false"
    :show-close="!busy" :close-on-press-escape="!busy" @closed="form.password = ''">
    <form id="account-editor" class="editor" @submit.prevent="save">
      <template v-if="!orgMode">
        <label>用户名<el-input v-model="form.username" aria-label="用户名" maxlength="120" :disabled="!!form.id" /></label>
        <label v-if="!form.id">初始密码<el-input v-model="form.password" aria-label="初始密码" type="password" autocomplete="new-password" maxlength="256" show-password /></label>
      </template>
      <label>{{ orgMode ? '机构名称' : '显示名' }}<el-input v-model="form.name" :aria-label="orgMode ? '机构名称' : '显示名'" maxlength="120" /></label>
      <template v-if="!orgMode">
        <label>角色<el-select v-model="form.role" aria-label="分配角色">
          <el-option v-for="(label, role) in roleLabels" :key="role" :value="role" :label="label" />
        </el-select></label>
        <label>所属机构<el-select v-model="form.org_id" filterable aria-label="绑定机构" placeholder="请选择机构">
          <el-option v-for="o in orgs" :key="o.id" :disabled="!o.enabled" :value="o.id" :label="o.name" />
        </el-select></label>
        <label>链账户地址{{ originalAccount ? '' : '（选填）' }}
          <el-input v-model="form.account" aria-label="链账户地址" aria-describedby="account-help" autocomplete="off"
            placeholder="0x 开头的 40 位十六进制地址" :spellcheck="false" />
        </label>
        <small id="account-help">仅填写公开地址，切勿输入私钥。签名和合约授权需在链端配置。</small>
        <small v-if="form.id">保存后该账号需要重新登录。</small>
      </template>
    </form>
    <template #footer>
      <p v-if="failure" class="form-error" role="alert">{{ failure }}</p>
      <el-button :disabled="busy" @click="open = false">取消</el-button>
      <el-button type="primary" :loading="busy" native-type="submit" form="account-editor">保存</el-button>
    </template>
  </el-dialog>
</template>
<style scoped>
.role{display:inline-block;border-radius:6px;padding:4px 9px;background:#edf2f2;color:#405467;font-weight:600}
.role.admin{color:#70448f;background:#f2ebfc}
.role.publisher{color:#135b52;background:#e1f5eb}
.role.reviewer{color:#925515;background:#fcf2dd}

.tabs { display:flex; gap:24px; border-bottom:1px solid var(--color-border); margin-bottom:20px }
.tabs button { background:none; border:0; padding:0 3px 14px; color:#60756f }
.tabs button[aria-pressed=true] { color:var(--color-primary); border-bottom:2px solid; font-weight:600 }
.editor { display:grid; gap:12px; padding:6px }
.editor label { display:grid; gap:6px }
.editor small { color:#52645c; line-height:1.6 }
.editor :deep(input[aria-label="链账户地址"]) { font:13px Consolas, monospace }
.form-error { text-align:left; overflow-wrap:anywhere }
.account :deep(.hash-row) { padding:0 }
.account :deep(.hash-row > .muted) { display:none }
.account :deep(.hash-text code) { color:var(--color-primary); font-size:12px }
</style>

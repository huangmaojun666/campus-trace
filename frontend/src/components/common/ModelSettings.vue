<script setup lang="ts">
import { computed, ref } from 'vue'
import { Settings2 } from 'lucide-vue-next'
import { ElMessage } from 'element-plus'
import { request, errorText } from '@/api/request'

type PublicSettings = { base_url: string; model: string }
const emit = defineEmits<{ changed: [] }>()
const path = '/model-settings'
const visible = ref(false), busy = ref(''), error = ref(''), tested = ref(false)
const saved = ref<PublicSettings | null>(null)
const url = ref(''), model = ref(''), key = ref('')
const unchanged = computed(() => saved.value && saved.value.base_url === url.value.trim()
  && saved.value.model === model.value.trim() && !key.value)
async function run(action: 'load' | 'save' | 'test' | 'clear') {
  if (busy.value) return
  error.value = ''; tested.value = false; busy.value = action
  try {
    if (action === 'load') {
      saved.value = null; key.value = ''; url.value = ''; model.value = ''
      visible.value = true
      saved.value = await request<PublicSettings | null>(path)
      url.value = saved.value?.base_url ?? ''; model.value = saved.value?.model ?? ''
      return
    }
    if (action === 'clear') {
      await request(path, { method: 'DELETE' })
      saved.value = null
    } else {
      const body = { base_url: url.value.trim(), model: model.value.trim(), api_key: key.value.trim() }
      if (/rerank|embedding/i.test(body.model)) throw new Error('请填写对话生成模型，重排和向量模型不能用于生成回答。')
      if (!body.base_url || !body.model)
        throw new Error('请填写服务地址和模型名称。')
      const endpoint = new URL(body.base_url)
      if (!['http:', 'https:'].includes(endpoint.protocol) || endpoint.username || endpoint.password
        || endpoint.search || endpoint.hash) throw new Error('请填写不含账号、密钥或查询参数的 HTTP 或 HTTPS 地址。')
      if (action === 'test') {
        await request(path + '/test', { method: 'POST', body: unchanged.value ? undefined : body, timeout: 55000 })
        tested.value = true
        return
      }
      await request(path, { method: 'PUT', body })
    }
    visible.value = false; key.value = ''
    emit('changed')
    ElMessage.success(action === 'save' ? '已保存，下一次提问生效' : '已恢复服务器默认配置')
  } catch (e) { error.value = errorText(e) }
  finally { busy.value = '' }
}
</script>

<template>
  <button class="text-link model-button" @click="run('load')"><Settings2 :size="14" />模型设置</button>
  <el-dialog v-model="visible" title="模型设置" width="min(480px, 94vw)" append-to-body
    :close-on-click-modal="false" :show-close="!busy" :close-on-press-escape="!busy" @closed="key = ''">
    <form id="model-form" class="model-form" @submit.prevent="run('save')" @input="tested = false; error = ''">
      <p>使用兼容 OpenAI Chat Completions 的服务。保存后，所有用户的问答和新实验都会使用该模型。退出登录后仍有效，服务重启后需重新配置。</p>
      <label>服务地址（支持本机、局域网和公网）
        <el-input v-model="url" :disabled="!!busy" maxlength="512" autocomplete="off" placeholder="https://api.example.com/v1" />
      </label>
      <label>模型名称
        <el-input v-model="model" :disabled="!!busy" maxlength="160" placeholder="填写服务商提供的模型 ID" />
      </label>
      <label>API Key（无鉴权服务可留空）
        <el-input v-model="key" :disabled="!!busy" type="password" show-password autocomplete="new-password"
          :placeholder="saved ? '已保存密钥，修改时请重新输入' : '输入 API 密钥'" />
      </label>
      <p v-if="error" role="alert" class="failure">{{ error }}</p>
      <p v-else-if="tested" role="status" class="success">连接成功，模型已响应。{{ unchanged ? '' : '请保存以启用。' }}</p>
    </form>
    <template #footer>
      <div class="model-actions">
        <el-button v-if="saved" text type="danger" :disabled="!!busy" @click="run('clear')">清除配置</el-button>
        <span />
        <el-button :disabled="!!busy" :loading="busy === 'test'" @click="run('test')">测试连接</el-button>
        <el-button type="primary" :disabled="!!busy || !!unchanged" :loading="busy === 'save'" @click="run('save')">保存</el-button>
      </div>
    </template>
  </el-dialog>
</template>

<style scoped>
.model-button { display:inline-flex; align-items:center; gap:4px; white-space:nowrap; font-size:12px; font-weight:600 }
.model-form { display:grid; gap:16px; color:#264b40; font-size:14px }
.model-form label { display:grid; gap:6px; font-weight:600 }
.model-form p { margin:0; font-size:13px; line-height:1.65; color:#526c62 }
.model-form .failure { color:#ae3326 }
.model-form .success { color:#236845 }
.model-actions { display:flex; align-items:center; flex-wrap:wrap; gap:6px }
.model-actions span { flex:1 }
.model-actions .el-button { margin:0; padding-inline:11px }
</style>

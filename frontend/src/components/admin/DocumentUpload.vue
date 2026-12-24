<script setup lang="ts">
import { computed, ref } from 'vue'
import { UploadCloud } from 'lucide-vue-next'
import { ElForm, ElFormItem } from 'element-plus'
import { enabledBases, upload, versions, inspectUpload, type UploadPreview } from '@/api/admin/documents'
import { ApiError, errorText } from '@/api/request'
import { useAsync } from '@/composables/useAsync'
import type { Document, Version } from '@/types/api'

const props = defineProps<{ target?: Document; org: string }>()
const emit = defineEmits<{ close: []; saved: [value: Version]; refresh: []; blocked: [error: ApiError] }>()
const title = ref(''), kb = ref(''), file = ref<File>(), error = ref(''), busy = ref(false)
const preview = ref<UploadPreview>()
const parsing = ref(false)
const conflict = ref(false)
const baseVersion = ref(props.target?.latest_v)
async function reloadVersion() {
  if (!props.target || !file.value || busy.value || parsing.value) return
  busy.value = true
  try {
    const history = await versions(props.target.id)
    if (!history.length || history.some(v => v.status==='pending' || v.sync!=='confirmed')) {
      error.value = '当前版本仍待审批或登记，已保留文件，请稍后刷新。'
      return
    }
    const latest = Math.max(...history.map(v => v.v))
    preview.value = await inspectUpload(file.value, props.target.id)
    baseVersion.value = latest
    conflict.value = false
    error.value = ''
  } catch (e) { error.value = errorText(e) }
  finally { busy.value = false }
}
const changed = computed(() => {
  const value = preview.value
  if (!value?.base_v) return []
  return Array.from({length:Math.max(value.previous.length,value.chunks.length)}, (_,i) => ({
    n:i+1, before:value.previous[i], after:value.chunks[i],
  })).filter(row => row.before !== row.after)
})
const bases = useAsync(() => enabledBases(props.org))
if (!props.target) bases.run()
const type = computed(() => file.value?.name.split('.').pop()?.toUpperCase())
const ready = computed(() => file.value && (props.target || (title.value.trim() && kb.value)))
async function choose(value?: File) {
  if (busy.value || !value) return
  error.value = ''
  file.value = undefined
  preview.value = undefined
  parsing.value = false
  if (!/\.(txt|md|pdf|docx)$/i.test(value.name)) error.value = '不支持此文件类型'
  else if (!value.size || value.size > 2 * 1024 * 1024) error.value = '文件不能为空或超过 2 MiB'
  else {
    file.value = value
    parsing.value = true
    try {
      const result = await inspectUpload(value, props.target?.id)
      if (file.value === value) preview.value = result
    } catch (e) {
      if (file.value === value) error.value = errorText(e)
    } finally { if (file.value === value) parsing.value = false }
  }
}
function select(event: Event) {
  const input = event.target as HTMLInputElement
  choose(input.files?.[0])
  input.value = ''
}
async function submit() {
  if (!ready.value || busy.value || conflict.value || !file.value || !preview.value) return
  busy.value = true
  error.value = ''
  try {
    emit('saved', await upload(file.value, props.target ? {...props.target, latest_v:baseVersion.value!} : { title: title.value, kb_id: kb.value }))
  } catch (e) {
    if (e instanceof ApiError && e.status === 409) {
      conflict.value = !!props.target
      emit('refresh')
      error.value = errorText(e) + '。已保留文件，请核对版本后重新提交。'
    } else if (e instanceof ApiError && [403, 404].includes(e.status)) emit('blocked', e)
    else error.value = errorText(e)
  } finally { busy.value = false }
}
</script>
<template>
  <el-dialog :model-value="true" :title="target ? '提交新版' : '新建文档'" width="min(560px,94vw)" align-center
    :show-close="!busy" :close-on-click-modal="false" :close-on-press-escape="!busy" @close="emit('close')">
    <el-form label-position="top" :disabled="busy" @submit.prevent="submit">
      <p v-if="target">《{{ target.title }}》 · 基于 V{{ baseVersion }} 换版，审核通过后生效。</p>
      <template v-else>
        <el-form-item label="文档标题"><el-input v-model="title" maxlength="80" aria-label="文档标题" /></el-form-item>
        <el-form-item label="知识库">
          <el-select v-model="kb" aria-label="知识库" :loading="bases.loading.value" placeholder="选择本机构知识库" no-data-text="本机构没有启用的知识库">
            <el-option v-for="base in bases.data.value" :key="base.id" :label="base.name" :value="base.id" />
          </el-select>
          <span v-if="bases.error.value" role="alert">{{ bases.error.value }} <el-button link @click="bases.run">重试</el-button></span>
        </el-form-item>
      </template>
      <div class="stages" role="status">
        <b :class="{current:!busy}">{{ file ? '已选文件' : '选择文件' }}</b> → <b :class="{current:busy}">{{ busy ? '上传登记中' : '上传与登记' }}</b> → <b>等待审核</b>
      </div>
      <label class="drop" @dragover.prevent @drop.prevent="choose($event.dataTransfer?.files[0])">
        <input type="file" :disabled="busy" accept=".txt,.md,.pdf,.docx" aria-label="选择文件" @change="select" />
        <UploadCloud :size="24" />
        <strong>{{ file ? file.name : '拖入文件或点击选择' }}</strong>
        <span v-if="file">{{ type }} · {{ file.size }} 字节 · 点击重新选择</span>
        <small>UTF-8 TXT / MD、文本 PDF 或 DOCX，最大 2 MiB</small>
      </label>
      <p v-if="parsing" role="status">正在解析正文并检查重复文件…</p>
      <section v-if="preview" class="parsed">
        <strong>登记前预览 · {{preview.chunks.length}} 段</strong>
        <p v-if="preview.duplicate" class="notice warning">相同文件已登记在《{{preview.duplicate.title}}》V{{preview.duplicate.v}}，请核对是否需要重复提交。</p>
        <details><summary>查看文件摘要 · SHA-256</summary><code>{{preview.digest}}</code></details>
        <details v-if="preview.base_v" open><summary>对比 V{{preview.base_v}} · {{changed.length}} 处段落变化</summary>
          <div class="excerpt"><div v-for="row in changed" :key="row.n">第 {{row.n}} 段
            <p v-if="row.before"><del>{{row.before}}</del></p>
            <p v-if="row.after"><ins>{{row.after}}</ins></p>
          </div></div>
        </details>
        <details :open="!target"><summary>分段正文</summary>
          <ol class="excerpt"><li v-for="(chunk,i) in preview.chunks" :key="i">{{chunk}}</li></ol>
        </details>
      </section>

      <p v-if="error" role="alert">{{ error }}</p>
      <el-button v-if="conflict" :disabled="busy || parsing" @click="reloadVersion">刷新版本并重新核对</el-button>
    </el-form>
    <template #footer>
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <el-button type="primary" :loading="busy" :disabled="!ready || busy || conflict || (!preview)" @click="submit">
        {{ busy ? '正在上传并登记' : target ? '确认提交新版' : '上传首版' }}
      </el-button>
    </template>
  </el-dialog>
</template>
<style scoped>
.parsed { margin:16px 0; overflow-wrap:anywhere; line-height:1.7 }
.parsed summary { cursor:pointer; color:var(--el-color-primary) }
.excerpt { max-height:22vh; overflow:auto; background:#f4f8f6; padding:12px 12px 12px 32px }
.excerpt del { color:#9d4233 }
.excerpt ins { color:#08604a }

.stages{display:flex;gap:8px;align-items:center;justify-content:space-between;font-size:13px;background:#f0f6f3;color:#63786e;border-radius:9px;padding:14px;margin:14px 0}
.stages .current{color:#096451}

.drop { position:relative; display:grid; justify-items:center; gap:10px; padding:24px 10px; border:1px dashed var(--el-color-primary); border-radius:8px; background:var(--color-background); text-align:center }
.drop:focus-within { outline:2px solid var(--el-color-primary) }
.drop input { position:absolute; inset:0; opacity:0; width:100%; height:100%; cursor:pointer }
.drop strong, p { overflow-wrap:anywhere; max-width:100% }
.drop svg { color:var(--el-color-primary) }
[role=alert] { color:var(--el-color-danger) }
</style>

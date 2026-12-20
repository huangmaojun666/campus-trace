<script setup lang="ts">
import { computed, ref } from 'vue'
import { UploadCloud } from 'lucide-vue-next'
import { ElForm, ElFormItem } from 'element-plus'
import { enabledBases, upload } from '@/api/admin/documents'
import { ApiError, errorText } from '@/api/request'
import { useAsync } from '@/composables/useAsync'
import type { Document, Version } from '@/types/api'
import { isMock } from '@/config'

const props = defineProps<{ target?: Document; org: string }>()
const emit = defineEmits<{ close: []; saved: [value: Version]; blocked: [error: ApiError] }>()
const title = ref(''), kb = ref(''), file = ref<File>(), error = ref(''), busy = ref(false)
const bases = useAsync(() => enabledBases(props.org))
if (!props.target) bases.run()
const type = computed(() => file.value?.name.split('.').pop()?.toUpperCase())
const ready = computed(() => file.value && (props.target || (title.value.trim() && kb.value)))
function choose(value?: File) {
  if (busy.value || !value) return
  error.value = ''
  file.value = undefined
  if (!/\.(txt|md|pdf|docx)$/i.test(value.name)) error.value = '不支持此文件类型'
  else if (!value.size || value.size > 2 * 1024 * 1024) error.value = '文件不能为空或超过 2 MiB'
  else file.value = value
}
function select(event: Event) {
  const input = event.target as HTMLInputElement
  choose(input.files?.[0])
  input.value = ''
}
async function submit() {
  if (!ready.value || busy.value || !file.value) return
  busy.value = true
  error.value = ''
  try {
    emit('saved', await upload(file.value, props.target || { title: title.value, kb_id: kb.value }))
  } catch (e) {
    if (e instanceof ApiError && [403, 404, 409].includes(e.status)) emit('blocked', e)
    else error.value = errorText(e)
  } finally { busy.value = false }
}
</script>
<template>
  <el-dialog :model-value="true" :title="target ? '提交新版' : '新建文档'" width="480px"
    :show-close="!busy" :close-on-click-modal="false" :close-on-press-escape="!busy" @close="emit('close')">
    <el-form label-position="top" :disabled="busy" @submit.prevent="submit">
      <p v-if="target">《{{ target.title }}》 · 基于 V{{ target.latest_v }} 换版，审核通过后生效。</p>
      <template v-else>
        <el-form-item label="文档标题"><el-input v-model="title" maxlength="80" aria-label="文档标题" /></el-form-item>
        <el-form-item label="知识库">
          <el-select v-model="kb" aria-label="知识库" :loading="bases.loading.value" placeholder="选择本机构知识库" no-data-text="本机构没有启用的知识库">
            <el-option v-for="base in bases.data.value" :key="base.id" :label="base.name" :value="base.id" />
          </el-select>
          <span v-if="bases.error.value" role="alert">{{ bases.error.value }} <el-button link @click="bases.run">重试</el-button></span>
        </el-form-item>
      </template>
      <label class="drop" @dragover.prevent @drop.prevent="choose($event.dataTransfer?.files[0])">
        <input type="file" :disabled="busy" accept=".txt,.md,.pdf,.docx" aria-label="选择文件" @change="select" />
        <UploadCloud :size="24" />
        <strong>{{ file ? file.name : '拖入文件或点击选择' }}</strong>
        <span v-if="file">{{ type }} · {{ file.size }} 字节 · 点击重新选择</span>
        <small>UTF-8 TXT / MD、文本 PDF 或 DOCX，最大 2 MiB</small>
      </label>
      <p v-if="isMock" class="muted">Mock 仅供示例文件演示，文本保存在当前浏览器。PDF、DOCX 不解析正文。</p>
      <p v-if="error" role="alert">{{ error }}</p>
    </el-form>
    <template #footer>
      <el-button :disabled="busy" @click="emit('close')">取消</el-button>
      <el-button type="primary" :loading="busy" :disabled="!ready || busy" @click="submit">
        {{ busy ? '正在上传并登记' : target ? '确认提交新版' : '上传首版' }}
      </el-button>
    </template>
  </el-dialog>
</template>
<style scoped>
.drop { position:relative; display:grid; justify-items:center; gap:10px; padding:24px 10px; border:1px dashed var(--el-color-primary); border-radius:8px; background:var(--color-background); text-align:center }
.drop:focus-within { outline:2px solid var(--el-color-primary) }
.drop input { position:absolute; inset:0; opacity:0; width:100%; height:100%; cursor:pointer }
.drop strong, p { overflow-wrap:anywhere; max-width:100% }
.drop svg { color:var(--el-color-primary) }
[role=alert] { color:var(--el-color-danger) }
</style>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import { listChats, deleteChat, createChat, historyLocation } from '@/api/chats'
import { getKBs } from '@/api/student'
import { errorText } from '@/api/request'
import { formatTime } from '@/utils/format'
import { useAsync } from '@/composables/useAsync'
import type { Chat, KB } from '@/types/api'
import AsyncState from '@/components/common/AsyncState.vue'
import AppIcon from '@/components/common/AppIcon.vue'
const router = useRouter()
const q = ref(''), state = useAsync(() => listChats())
const { data, loading, error, run } = state
const filtered = computed(() => data.value?.filter(c => [c.title,c.last_question].some(t => t?.toLowerCase().includes(q.value.trim().toLowerCase()))).sort((a,b) => b.updated_at.localeCompare(a.updated_at)) || [])
const deleting = ref<Chat | null>(null), deletingBusy = ref(false), dialog = ref(false), creating = ref(false), formError = ref('')
const title = ref(''), kbIds = ref<string[]>([]), kbs = ref<KB[]>([])
onMounted(run)
async function remove() {
  if (!deleting.value || deletingBusy.value) return
  deletingBusy.value = true
  try { await deleteChat(deleting.value.id); deleting.value = null; await run(); ElMessage.success('会话已删除') }
  catch (reason) { ElMessage.error(errorText(reason)) } finally { deletingBusy.value = false }
}
async function openCreate() {
  dialog.value = true; formError.value = ''; title.value = ''; kbIds.value = []
  try { kbs.value = await getKBs(); kbIds.value = kbs.value.map(k => k.id) } catch (reason) { kbs.value = []; formError.value = errorText(reason) }
}
async function create() {
  if (creating.value) return
  formError.value = ''
  if (!title.value.trim() || !kbIds.value.length) { formError.value = '请填写标题并选择知识库'; return }
  creating.value = true
  try { const chat = await createChat(title.value.trim(), kbIds.value); await router.push({ path: '/ask', query: { chat: chat.id } }) }
  catch (reason) { formError.value = errorText(reason) } finally { creating.value = false }
}
</script>
<template><div class="page-heading heading-row"><div><span class="eyebrow">YOUR CONVERSATIONS</span><h1>历史会话</h1><p class="muted">保留问题与引用的来处，让思考有迹可循。</p></div><el-button type="primary" @click="openCreate"><AppIcon name="plus" :size="17" />新建会话</el-button></div><div class="notice history-location"><AppIcon name="history" :size="16" />{{ historyLocation }}。历史校验结果为回答时的快照，重新使用前请核验当前状态。</div><div class="toolbar"><el-input v-model="q" aria-label="搜索会话" placeholder="搜索标题或最近问题" clearable><template #prefix><AppIcon name="search" :size="17" /></template></el-input><el-button :disabled="loading" @click="run"><AppIcon name="refresh" :size="16" />刷新</el-button></div><AsyncState :loading="loading" :error="error" :empty="!filtered.length" empty-title="还没有匹配的会话" empty-text="换个关键词，或开启一段新的校园制度问答。" @retry="run"><div class="chat-list"><article v-for="chat in filtered" :key="chat.id" class="chat-row"><span class="chat-row-icon"><AppIcon name="ask" :size="23" /></span><RouterLink :to="`/ask?chat=${encodeURIComponent(chat.id)}`" class="chat-row-main"><h3>{{ chat.title }}</h3><p v-if="chat.last_question && chat.last_question!==chat.title">最近提问 · {{chat.last_question}}</p>
  <p v-if="chat.turn_count != null">{{chat.turn_count}} 轮对话 <span v-if="chat.last_mode"> · {{chat.last_mode==='refused'?'上次未能回答':chat.last_mode==='generated'?'上次由模型回答':'上次为原文摘录'}}</span></p>
  <p>{{ formatTime(chat.updated_at) }} · {{ chat.kb_ids.length }} 个知识库</p></RouterLink><RouterLink class="text-link chat-open" :to="`/ask?chat=${encodeURIComponent(chat.id)}`">重新打开<AppIcon name="arrow" :size="16" /></RouterLink><button class="icon-button danger-hover" :aria-label="`删除会话：${chat.title}`" @click="deleting = chat"><AppIcon name="trash" :size="18" /></button></article></div></AsyncState>
<el-dialog :model-value="!!deleting" title="删除这段会话？" width="min(440px, 92vw)" :close-on-click-modal="!deletingBusy" :close-on-press-escape="!deletingBusy" :show-close="!deletingBusy" @update:model-value="!$event && !deletingBusy && (deleting = null)"><p>会话“{{ deleting?.title }}”及其中的问答记录将被删除。</p><template #footer><el-button :disabled="deletingBusy" @click="deleting = null">取消</el-button><el-button type="danger" :loading="deletingBusy" @click="remove">删除会话</el-button></template></el-dialog>
<el-dialog v-model="dialog" title="新建会话" width="min(480px, 92vw)"><form @submit.prevent="create"><label class="form-field"><span>会话标题</span><el-input v-model="title" aria-label="会话标题" maxlength="80" placeholder="例如：奖学金与助学金" /></label><label class="form-field"><span>知识库范围</span><el-select v-model="kbIds" aria-label="会话知识库" multiple placeholder="选择知识库"><el-option v-for="kb in kbs" :key="kb.id" :label="kb.name" :value="kb.id" /></el-select></label><p v-if="formError" class="form-error" role="alert">{{ formError }}</p></form><template #footer><el-button :disabled="creating" @click="dialog = false">取消</el-button><el-button type="primary" :loading="creating" @click="create">创建并提问</el-button></template></el-dialog>
</template>

<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getKBs, ask } from '@/api/student'
import { askStream } from '@/api/qa'
import { isLegacy } from '@/config'
import { createChat, getTurns, appendLocalTurn, historyLocation } from '@/api/chats'
import { errorText } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { useAsync } from '@/composables/useAsync'
import type { Answer, SourceRef } from '@/types/api'
import AppIcon from '@/components/common/AppIcon.vue'
import AsyncState from '@/components/common/AsyncState.vue'
import SourceDrawer from '@/components/sources/SourceDrawer.vue'
import AnswerMarkdown from '@/components/sources/AnswerMarkdown.vue'
const auth = useAuthStore(), route = useRoute()
const kbState = useAsync(getKBs)
const { data: kbs, loading, error: kbError, run: loadKBs } = kbState
const kbIds = ref<string[]>([]), question = ref(''), asked = ref(''), result = ref<Answer | null>(null)
const busy = ref(false), error = ref(''), notice = ref(''), historical = ref(false), loadingHistory = ref(!!route.query.chat)
const stream = ref(sessionStorage.getItem('zhiyuan.qa.stream') === 'true'), streamText = ref('')
const selected = ref<SourceRef | null>(null), drawerOpen = ref(false)
const chatId = ref(typeof route.query.chat === 'string' ? route.query.chat : '')
let controller: AbortController | null = null
const invalidScope = computed(() => !!kbs.value && !!chatId.value && kbIds.value.some(id => !kbs.value!.some(kb => kb.id === id)))
const suggestions = [ { icon: 'book', topic: '奖助学金', question: '奖学金申请条件是什么？' }, { icon: 'file', topic: '教务管理', question: '请假超过三天需要谁审批？' }, { icon: 'clock', topic: '校园服务', question: '实验室的开放时间是什么？' } ]
async function init(initial = false) {
  await loadKBs()
  if (!kbs.value) return
  if (initial && !chatId.value) kbIds.value = kbs.value.map(k => k.id)
  else if (!chatId.value) {
    const valid = kbIds.value.filter(id => kbs.value!.some(kb => kb.id === id))
    if (valid.length !== kbIds.value.length) notice.value = '部分知识库已停用或不可见，已从检索范围移除。'
    kbIds.value = valid
  }
}
function refreshScope() { if (!busy.value && !loadingHistory.value && !loading.value) void init() }
function visible() { if (document.visibilityState === 'visible') refreshScope() }
onMounted(async () => {
  window.addEventListener('focus', refreshScope)
  document.addEventListener('visibilitychange', visible)
  await init(true)
  if (chatId.value && auth.user) {
    loadingHistory.value = true
    try {
      const { listChats } = await import('@/api/chats')
      const [chats, turns] = await Promise.all([listChats(auth.user.id), getTurns(auth.user.id, chatId.value)])
      const chat = chats.find(c => c.id === chatId.value)
      if (!chat) throw new Error('会话不存在或已删除')
      kbIds.value = chat.kb_ids
      const last = turns.at(-1)
      if (last) { asked.value = last.question; result.value = last.result; historical.value = true }
    } catch (reason) { error.value = errorText(reason); chatId.value = ''; result.value = null }
    finally { loadingHistory.value = false }
  }
})
onBeforeUnmount(() => { controller?.abort(); window.removeEventListener('focus', refreshScope); document.removeEventListener('visibilitychange', visible) })
async function submit(sample?: string) {
  if (busy.value || loadingHistory.value || !auth.user) return
  if (sample) question.value = sample
  const q = question.value.trim()
  error.value = ''; notice.value = ''
  if (q.length < 2 || q.length > 300) { error.value = '请输入 2–300 个字符的问题'; return }
  if (!kbIds.value.length) { error.value = '请至少选择一个启用的知识库'; return }
  if (kbIds.value.some(id => !kbs.value?.some(kb => kb.id === id))) { error.value = '会话中的知识库已停用或不可见，请开启新问答'; return }
  result.value = null; streamText.value = ''; historical.value = false; drawerOpen.value = false; selected.value = null
  asked.value = q; busy.value = true; controller = new AbortController()
  try {
    sessionStorage.setItem('zhiyuan.qa.stream', String(stream.value))
    if (!chatId.value) chatId.value = (await createChat(auth.user.id, q.slice(0, 40), kbIds.value, controller.signal)).id
    if (controller.signal.aborted) throw controller.signal.reason
    const input = { question: q, kb_ids: kbIds.value, chat_id: chatId.value }
    const answer = !isLegacy && stream.value
      ? await askStream(input, text => { streamText.value += text }, controller.signal)
      : await ask(input, controller.signal)
    result.value = answer
    try { appendLocalTurn(auth.user.id, chatId.value, q, answer) } catch (reason) { notice.value = errorText(reason) }
    question.value = ''
  } catch (reason) { error.value = controller?.signal.aborted ? '已停止本次请求。未展示不完整回答；可重新提问。' : errorText(reason) }
  finally { busy.value = false; controller = null; streamText.value = '' }
}
function openSource(index: number) { const source = result.value?.sources[index]; if (source) { selected.value = source; drawerOpen.value = true } }
</script>
<template>
  <div class="ask-page"><div class="ask-topline"><span class="page-kicker"><i class="status-dot" />校园制度 · 可信问答</span><RouterLink class="text-link" to="/library">浏览知识库 <AppIcon name="up" :size="15" /></RouterLink></div>
    <div class="ask-intro" :class="{ compact: result || busy }"><span class="intro-symbol"><AppIcon name="layers" :size="34" /></span><p class="eyebrow">ASK WITH CONFIDENCE</p><h1>关于校园，你想了解什么<span>？</span></h1><p class="intro-description">从现行制度中寻找答案，让每一次提问都有可信的依据。</p></div>
    <AsyncState :loading="loading" :error="kbError" :empty="!kbs?.length" empty-title="还没有可用的知识库" empty-text="请联系发布部门上传并审核制度后，再开始提问。" @retry="init(true)">
      <form class="question-composer" @submit.prevent="submit()"><div class="composer-scope"><AppIcon name="library" :size="17" /><span>检索范围</span><el-select v-model="kbIds" aria-label="检索知识库" multiple collapse-tags collapse-tags-tooltip :max-collapse-tags="2" placeholder="选择知识库" :disabled="busy || !!chatId"><el-option v-for="kb in kbs" :key="kb.id" :label="kb.name" :value="kb.id" /></el-select><span v-if="chatId" class="scope-locked small muted">会话范围已固定</span><button v-else type="button" class="icon-button" aria-label="刷新知识库范围" :disabled="busy" @click="init()"><AppIcon name="refresh" :size="14" /></button></div><el-input v-model="question" aria-label="你的问题" type="textarea" :rows="3" resize="none" maxlength="300" placeholder="例如：奖学金的申请条件是什么？" :disabled="busy || loadingHistory" @keydown.ctrl.enter.prevent="submit()" @keydown.meta.enter.prevent="submit()" /><div class="composer-actions"><span><AppIcon name="shield" :size="15" />仅依据可验证的有效制度回答</span><div><el-checkbox v-if="!isLegacy" v-model="stream" :disabled="busy" aria-label="流式回答">流式回答</el-checkbox><span class="character-count">{{ question.length }}/300</span><el-button v-if="busy" @click="controller?.abort()">停止请求</el-button><el-button v-else type="primary" native-type="submit" :disabled="loadingHistory || invalidScope"><AppIcon name="send" :size="17" />发送问题</el-button></div></div></form>
    </AsyncState>
    <p v-if="invalidScope" class="notice warning" role="status">会话中的知识库已停用或不可见，请开启新问答并选择可用知识库。</p><p v-if="error" class="notice warning" role="alert">{{ error }}<button v-if="!busy && asked" class="text-link" @click="submit(asked)">重新提问</button></p><p v-if="notice" class="notice warning">{{ notice }}</p>
    <section v-if="busy || loadingHistory" class="surface answer-loading" aria-live="polite"><div class="answer-label"><AppIcon name="shield" :size="21" /><strong>{{ loadingHistory ? '正在恢复历史会话' : '正在检索与校验来源' }}</strong></div><template v-if="streamText"><AnswerMarkdown class="streaming-answer" :text="streamText" /><p class="muted small">正在接收回答，完整来源将在结束后展示。</p></template><el-skeleton v-else :rows="3" animated /></section>
    <section v-else-if="result" class="answer-section" aria-live="polite"><div class="asked-question"><span>你的问题</span><h2>{{ asked }}</h2></div><article class="surface answer-card"><div class="answer-card-top"><div class="answer-label"><span class="answer-logo"><AppIcon name="layers" :size="20" /></span><strong>知源的回答</strong></div><span class="mode-label">{{ historical ? '历史回答快照' : result.mode === 'refused' ? '无有效依据 · 拒答' : result.mode === 'generated' ? '模型生成' : '原文摘录' }}</span></div><div v-if="historical" class="notice warning">这是历史记录。引用可能已换版，请打开来源重新核验，或重新提问。</div><AnswerMarkdown :text="result.answer" :source-count="result.mode === 'refused' ? 0 : result.sources.length" @source="openSource" /><div v-if="result.mode !== 'refused' && result.sources.length" class="citation-inline"><span>引用依据</span><button v-for="(source, i) in result.sources" :key="i" class="citation-chip" @click="openSource(i)">[{{ i + 1 }}] {{ source.org_name }} · V{{ source.v }}<AppIcon name="up" :size="13" /></button></div><div class="answer-footnote"><AppIcon name="help" :size="14" />回答仅供参考，具体执行请以原文与主管部门解释为准。<span>{{ result.elapsed_ms }} ms</span></div></article>
      <div v-if="result.mode !== 'refused' && result.sources.length" class="source-cards"><div class="section-caption"><h3>答案的来处 <span>{{ result.sources.length }}</span></h3><span class="muted small">点击来源，查看原文与核验证据</span></div><button v-for="(source, i) in result.sources" :key="i" class="source-card" @click="openSource(i)"><span class="source-number">{{ String(i + 1).padStart(2, '0') }}</span><div class="source-card-content"><h3>{{ source.title }} <span>V{{ source.v }}</span></h3><p>{{ source.org_name }} · 第 {{ source.chunk }} 段 · {{ source.ledger === 'local' ? '本地模拟' : '联盟链' }}</p><blockquote v-if="!historical">{{ source.text }}</blockquote></div><div class="source-card-status"><span :class="historical || !source.verified ? 'text-warning' : 'text-success'">{{ historical ? '历史引用 · 待重验' : source.verified ? '回答时校验通过' : '未通过核验' }}</span><AppIcon name="up" :size="18" /></div></button></div>
      <RouterLink class="text-link history-link" to="/chats"><AppIcon name="history" :size="16" />查看全部会话 <span class="muted small">{{ historyLocation }}</span></RouterLink>
    </section>
    <template v-else-if="!busy"><div class="suggestions-heading"><span>不妨从这些问题开始</span><span class="muted">EXPLORE YOUR CAMPUS</span></div><div class="suggestion-grid"><button v-for="item in suggestions" :key="item.topic" class="suggestion-card" :disabled="loading || !!kbError || !kbs?.length" @click="submit(item.question)"><span class="suggestion-topic"><AppIcon :name="item.icon" :size="18" />{{ item.topic }}</span><strong>{{ item.question }}</strong><AppIcon name="up" :size="18" /></button></div><div class="trust-strip"><div><span>01</span><strong>检索有效制度</strong><p>从选定知识库查找依据</p></div><AppIcon name="chevron" :size="16" /><div><span>02</span><strong>核对来源完整性</strong><p>检查版本状态与登记摘要</p></div><AppIcon name="chevron" :size="16" /><div><span>03</span><strong>回答附带引用</strong><p>随时回到原文验证</p></div></div></template>
  </div><SourceDrawer v-model="drawerOpen" :source="selected" :historical="historical" />
</template>

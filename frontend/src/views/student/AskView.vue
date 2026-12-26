<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute } from 'vue-router'
import { getKBs, getDocuments, ask } from '@/api/student'
import { askStream } from '@/api/qa'
import { listChats, getTurns, historyLocation } from '@/api/chats'
import { errorText } from '@/api/request'
import { useAuthStore } from '@/stores/auth'
import { useAsync } from '@/composables/useAsync'
import type { Answer, SourceRef, Turn } from '@/types/api'
import { ShieldCheck, FileSearch } from 'lucide-vue-next'
import AppIcon from '@/components/common/AppIcon.vue'
import AsyncState from '@/components/common/AsyncState.vue'
import SourceDrawer from '@/components/sources/SourceDrawer.vue'
import AnswerMarkdown from '@/components/sources/AnswerMarkdown.vue'
const auth = useAuthStore(), route = useRoute()
const kbState = useAsync(getKBs)
const { data: kbs, loading, error: kbError, run: loadKBs } = kbState
const kbIds = ref<string[]>([]), question = ref(''), asked = ref(''), result = ref<Answer | null>(null)
const busy = ref(false), error = ref(''), notice = ref(''), historical = ref(false), loadingHistory = ref(!!route.query.chat)
const stream = ref(sessionStorage.getItem('zhiyuan.qa.stream') !== 'false'), streamText = ref('')
const selected = ref<SourceRef | null>(null), drawerOpen = ref(false)
const chatId = ref(typeof route.query.chat === 'string' ? route.query.chat : '')
const previous = ref<Pick<Turn, 'question' | 'result'>[]>([])
const stage = ref(''), drawerHistorical = ref(false)
const fallbackLabels: Record<string, string> = {
  timeout:'生成超时', service:'模型服务异常', citation:'引用校验失败', citation_index:'引用编号无效',
  content:'内容核对失败', format:'回答格式异常', configuration:'模型配置异常', authentication:'密钥验证失败', rate_limit:'调用受限', incomplete:'生成未完成',
}
async function copyAnswer(answer: Answer) {
  try {
    const refs = answer.sources.map((source, i) => '['+(i+1)+'] '+source.title+' · V'+source.v+' · 第'+source.chunk+'段')
    await navigator.clipboard.writeText([answer.answer, ...refs].join('\n'))
    notice.value = '已复制回答及引用'
  } catch { notice.value = '浏览器未允许复制，请选中回答后手动复制。' }
}
function showSource(source: SourceRef, past = false) {
  selected.value = source
  drawerHistorical.value = past
  drawerOpen.value = true
}
const scrollKey = () => 'zhiyuan.read.' + auth.user?.id + '.' + chatId.value
let controller: AbortController | null = null
const invalidScope = computed(() => !!kbs.value && !!chatId.value && kbIds.value.some(id => !kbs.value!.some(kb => kb.id === id)))
const titles = ref<Awaited<ReturnType<typeof getDocuments>>>([])
let titleRequest = 0
async function refreshSuggestions() {
  const request = ++titleRequest
  const docs = await getDocuments(undefined, undefined, true).catch(() => [])
  if (request === titleRequest) titles.value = docs
}
function replacements(sources: SourceRef[]) {
  const versions = new Map(titles.value.map(doc => [doc.id,doc.active_v]))
  return sources.flatMap((s,i) => {
    const v = versions.get(s.doc_id)
    return v && v !== s.v && sources.findIndex(other=>other.doc_id===s.doc_id)===i
      ? [{doc_id:s.doc_id, v, old:s.v, citation:i+1}] : []
  })
}
const suggestions = computed(() => {
  const docs = titles.value.filter(d => kbIds.value.includes(d.kb_id))
  const questions = docs.flatMap(doc => doc.suggestions ?? [])
  return Array.from(new Set(questions)).slice(0, 3).map(question => ({
    question, icon: 'file', topic: question.includes('哪里') ? '提交地点' : question.includes('材料') ? '材料清单' : question.includes('条件') ? '申请条件' : '制度解读'
  }))
})
const seconds = ref(0)
let clock: number
async function init(initial = false) {
  await loadKBs()
  if (!kbs.value) return
  void refreshSuggestions()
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
      const [chats, turns] = await Promise.all([listChats(), getTurns(chatId.value)])
      const chat = chats.find(c => c.id === chatId.value)
      if (!chat) throw new Error('会话不存在或已删除')
      kbIds.value = chat.kb_ids
      previous.value = turns.slice(0, -1)
      const last = turns.at(-1)
      if (last) { asked.value = last.question; result.value = last.result; historical.value = true }
    } catch (reason) { error.value = errorText(reason); chatId.value = ''; result.value = null }
    finally {
      loadingHistory.value = false
      await nextTick()
      if (chatId.value) window.scrollTo({ top: Number(sessionStorage.getItem(scrollKey()) || 0) })
    }
  }
})
onBeforeUnmount(() => { if (chatId.value) sessionStorage.setItem(scrollKey(), String(window.scrollY)); clearInterval(clock); controller?.abort(); window.removeEventListener('focus', refreshScope); document.removeEventListener('visibilitychange', visible) })
async function submit(sample?: string) {
  if (busy.value || loadingHistory.value || !auth.user) return
  if (sample) question.value = sample
  const q = question.value.trim()
  error.value = ''; notice.value = ''
  if (q.length < 2 || q.length > 300) { error.value = '请输入 2–300 个字符的问题'; return }
  if (!kbIds.value.length) { error.value = '请至少选择一个启用的知识库'; return }
  if (kbIds.value.some(id => !kbs.value?.some(kb => kb.id === id))) { error.value = '会话中的知识库已停用或不可见，请开启新问答'; return }
  stage.value = '正在检索并核验有效制度'
  streamText.value = ''; drawerOpen.value = false; selected.value = null
  seconds.value = 0
  const start = Date.now()
  clock = window.setInterval(() => { seconds.value = Math.floor((Date.now() - start) / 1000) }, 1000)
  window.scrollTo({ top: 0 })
  busy.value = true; controller = new AbortController()
  try {
    sessionStorage.setItem('zhiyuan.qa.stream', String(stream.value))
    const input = { question: q, kb_ids: kbIds.value, ...(chatId.value ? {chat_id: chatId.value} : {start_chat:true}) }
    const answer = stream.value
      ? await askStream(input, text => { streamText.value += text }, controller.signal, count => {
        stage.value = count ? '已核验 ' + count + ' 条依据，正在整理回答' : '未找到充分依据，正在整理结果'
      })
      : await ask(input, controller.signal)
    if (answer.chat_id) chatId.value = answer.chat_id
    if (result.value) previous.value.push({ question: asked.value, result: result.value })
    asked.value = q
    historical.value = false
    result.value = answer
    question.value = ''
    await nextTick()
    if (previous.value.length) document.querySelector('.asked-question')?.scrollIntoView({ block:'start' })
  } catch (reason) { error.value = controller?.signal.aborted ? '已停止本次请求。未展示不完整回答；可重新提问。' : errorText(reason) }
  finally { clearInterval(clock); busy.value = false; controller = null; streamText.value = '' }
}
function openSource(index: number) { const source = result.value?.sources[index]; if (source) showSource(source, historical.value) }
</script>
<template>
  <div class="ask-page" :class="{ conversation:result || busy || loadingHistory }"><div class="ask-topline"><span class="page-kicker"><i class="status-dot" />校园制度 · 可信问答</span><RouterLink class="text-link" to="/library">浏览知识库 <AppIcon name="up" :size="15" /></RouterLink></div>
    <div class="ask-intro" :class="{ compact: result || busy }"><span class="intro-symbol"><AppIcon name="layers" :size="34" /></span><h1>关于校园，你想了解什么<span>？</span></h1><p class="intro-description">选择知识库提问，点击回答中的引用即可核对原文。</p></div>
    <AsyncState :loading="loading" :error="kbError" :empty="!kbs?.length" empty-title="还没有可用的知识库" empty-text="请联系发布部门上传并审核制度后，再开始提问。" @retry="init(true)">
      <form class="question-composer" @submit.prevent="submit()"><div class="composer-scope"><AppIcon name="library" :size="17" /><span>检索范围</span><el-select v-model="kbIds" aria-label="检索知识库" multiple collapse-tags collapse-tags-tooltip :max-collapse-tags="2" placeholder="选择知识库" :disabled="busy || !!chatId"><el-option v-for="kb in kbs" :key="kb.id" :label="kb.name" :value="kb.id" /></el-select><span v-if="chatId" class="scope-locked small muted">会话范围已固定</span><button v-else type="button" class="icon-button" aria-label="刷新知识库范围" :disabled="busy" @click="init()"><AppIcon name="refresh" :size="14" /></button></div><el-input v-model="question" aria-label="你的问题" type="textarea" :rows="result || busy ? 1 : 3" resize="none" maxlength="300" :placeholder="result ? '继续提问…' : suggestions[0] ? '例如：' + suggestions[0].question : '输入你想了解的制度问题…'" :disabled="busy || loadingHistory" @keydown.ctrl.enter.prevent="submit()" @keydown.meta.enter.prevent="submit()" /><div class="composer-actions"><span><AppIcon name="shield" :size="15" />仅依据可验证的有效制度回答</span><div><el-checkbox v-model="stream" :disabled="busy" aria-label="流式回答">流式回答</el-checkbox><span class="character-count">{{ question.length }}/300</span><el-button v-if="busy" @click="controller?.abort()">停止请求</el-button><el-button v-else type="primary" native-type="submit" :disabled="loadingHistory || invalidScope"><AppIcon name="send" :size="17" />发送问题</el-button></div></div></form>
    </AsyncState>
    <p v-if="invalidScope" class="notice warning" role="status">会话中的知识库已停用或不可见，请开启新问答并选择可用知识库。</p><p v-if="error" class="notice warning" role="alert">{{ error }}<button v-if="!busy && question.trim()" class="text-link" @click="submit()">重新提问</button></p><p v-if="notice" class="notice warning">{{ notice }}</p>
    <section v-if="busy || loadingHistory" class="surface answer-loading" aria-live="polite"><div class="answer-label"><AppIcon name="shield" :size="21" /><strong>{{ loadingHistory ? '正在恢复历史会话' : streamText ? '正在接收回答' : stage }}</strong><span v-if="busy">{{ seconds }} 秒</span></div><template v-if="streamText"><AnswerMarkdown class="streaming-answer" :text="streamText" /><p class="muted small">正在接收回答，完整来源将在结束后展示。</p></template><el-skeleton v-else :rows="result || busy ? 1 : 3" animated /></section>
    <section v-if="result" class="answer-section" aria-live="polite"><div v-if="previous.length" class="earlier">
        <h3>此前对话 · {{ previous.length }} 轮</h3>
        <article v-for="turn in previous" :key="turn.result.answer_id" class="surface earlier-turn">
          <strong>{{ turn.question }}</strong>
          <AnswerMarkdown :text="turn.result.answer" :source-count="turn.result.sources.length"
            @source="i => showSource(turn.result.sources[i], true)" />
          <div v-for="item in replacements(turn.result.sources)" :key="item.doc_id" class="notice warning">
            引用 [{{item.citation}}] 已换版 · V{{item.old}} → V{{item.v}}
            <button class="text-link" @click="showSource({doc_id:item.doc_id,v:item.v})">查看现行原文</button>
          </div>
          <div class="reply-tools">
            <button v-for="(source,i) in turn.result.sources" :key="i" class="citation-chip" @click="showSource(source,true)">
              [{{i+1}}] {{source.title}} · V{{source.v}} · 历史引用
            </button>
            <button class="text-link" @click="copyAnswer(turn.result)">复制回答</button>
            <button class="text-link" :disabled="busy" @click="submit(turn.question)">重新提问</button>
          </div>
        </article>
      </div>
      <div class="asked-question"><span>你的问题</span><h2>{{ asked }}</h2></div><article class="surface answer-card"><div class="answer-card-top"><div class="answer-label"><span class="answer-logo"><AppIcon name="layers" :size="20" /></span><strong>知源的回答</strong></div><span class="mode-label">{{ historical ? '历史回答快照' : result.fallback ? '模型调用未完成' : result.mode === 'refused' ? '无有效依据 · 拒答' : result.mode === 'generated' ? '模型生成' : '原文摘录' }}</span></div><div v-if="historical && result.sources.length" class="notice warning">这是历史记录。引用可能已换版，请打开来源重新核验，或重新提问。</div><p v-if="result.fallback" class="notice warning">{{fallbackLabels[result.fallback] || '生成失败'}}。</p>
      <div v-for="item in replacements(result.sources)" :key="item.doc_id" class="notice warning">
        引用 [{{item.citation}}] 已从 V{{item.old}} 更新至 V{{item.v}}。
        <button class="text-link" @click="showSource({doc_id:item.doc_id,v:item.v})">核对现行原文</button>
        <button class="text-link" :disabled="busy || invalidScope" @click="submit(asked)">按现行版本重新提问</button>
      </div>
      <AnswerMarkdown :text="result.answer" :source-count="result.mode === 'refused' ? 0 : result.sources.length" @source="openSource" />
      <div v-if="result.mode==='refused'" class="notice">
        {{result.fallback ? '模型未能完成回答，可稍后重试或直接查看原文。' : '建议补充制度名称和具体事项，或在新问答中调整检索范围。'}}
        <RouterLink class="text-link" to="/library">查阅现行制度 →</RouterLink>
      </div>
      <div v-if="result.mode !== 'refused' && result.sources.length" class="citation-inline"><span>引用依据</span><button v-for="(source, i) in result.sources" :key="i" class="citation-chip" @click="openSource(i)">[{{ i + 1 }}] {{ source.org_name }} · V{{ source.v }}<AppIcon name="up" :size="13" /></button></div><div class="reply-tools">
        <button class="text-link" @click="copyAnswer(result)">复制回答</button>
        <button class="text-link" :disabled="busy" @click="submit(asked)">重新提问</button>
      </div><div class="answer-footnote"><AppIcon name="help" :size="14" />回答仅供参考，具体执行请以原文与主管部门解释为准。<span>{{ result.elapsed_ms }} ms</span></div></article>
      <div v-if="result.mode !== 'refused' && result.sources.length" class="source-cards"><div class="section-caption"><component :is="historical || !result.sources.every(s => s.verified) ? FileSearch : ShieldCheck" :size="28" /><h3>答案的来处 <span>{{ result.sources.length }}</span></h3><button class="text-link small" @click="openSource(0)">{{ result.sources.length === 1 ? '查看核验详情' : '核验首条来源' }} ↗</button></div><button v-for="(source, i) in result.sources" :key="i" class="source-card" @click="openSource(i)"><span class="source-number">{{ String(i + 1).padStart(2, '0') }}</span><div class="source-card-content"><h3>{{ source.title }} <span>V{{ source.v }}</span></h3><p>{{ source.org_name }} · 第 {{ source.chunk }} 段 · {{ source.ledger === 'local' ? '本地模拟' : '联盟链' }}</p><blockquote v-if="!historical">{{ source.text }}</blockquote></div><div class="source-card-status"><span :class="historical || !source.verified ? 'text-warning' : 'text-success'">{{ historical ? '历史引用 · 待重验' : source.verified ? '回答时校验通过' : '未通过核验' }}</span><AppIcon name="up" :size="18" /></div></button></div>
      <RouterLink class="text-link history-link" to="/chats"><AppIcon name="history" :size="16" />查看全部会话 <span class="muted small">{{ historyLocation }}</span></RouterLink>
    </section>
    <template v-else-if="!busy && suggestions.length"><div class="suggestions-heading"><span>不妨从这些问题开始</span><span class="muted">根据所选范围推荐</span></div><div class="suggestion-grid"><button v-for="item in suggestions" :key="item.question" class="suggestion-card" :disabled="loading || !!kbError || !kbs?.length" @click="submit(item.question)"><span class="suggestion-topic"><AppIcon :name="item.icon" :size="18" />{{ item.topic }}</span><strong>{{ item.question }}</strong><AppIcon name="up" :size="18" /></button></div><details class="trust-guide"><summary>回答如何核验？</summary><div class="trust-strip"><div><span>01</span><strong>检索有效制度</strong><p>从选定知识库查找依据</p></div><AppIcon name="chevron" :size="16" /><div><span>02</span><strong>核对来源完整性</strong><p>检查版本状态与登记摘要</p></div><AppIcon name="chevron" :size="16" /><div><span>03</span><strong>回答附带引用</strong><p>随时回到原文验证</p></div></div></details></template>
  </div>
  <SourceDrawer v-model="drawerOpen" :source="selected" :historical="drawerHistorical" />
</template>

<style scoped>
.earlier { display:grid; gap:12px; margin:20px 0 }
.earlier-turn { padding:18px; overflow-wrap:anywhere }
.reply-tools { display:flex; flex-wrap:wrap; align-items:center; gap:14px; margin:14px 0 }
.reply-tools button { max-width:100%; white-space:normal; overflow-wrap:anywhere }
</style>

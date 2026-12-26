<script setup lang="ts">
import { useRoute, useRouter } from 'vue-router'
import { useLiveRefresh } from '@/composables/useLiveRefresh'
import { computed, onMounted, ref, watch } from 'vue'
import { getKBs, getKB, getDocuments, getOrganizations } from '@/api/student'
import { useAsync } from '@/composables/useAsync'
import type { SourceRef } from '@/types/api'
import AsyncState from '@/components/common/AsyncState.vue'
import AppIcon from '@/components/common/AppIcon.vue'
import SourceDrawer from '@/components/sources/SourceDrawer.vue'
const state = useAsync(async () => { const [kbs, docs, orgs] = await Promise.all([getKBs(), getDocuments(), getOrganizations()]); return { kbs, docs, orgs } })
const { data, loading, error, run } = state
const q = ref(''), category = ref('全部分类'), kbId = ref(''), drawer = ref(false), selected = ref<SourceRef | null>(null)
const notice = ref('')
const kbState = useAsync(async () => kbId.value ? getKB(kbId.value) : null)
const { data: kbDetail, loading: kbLoading, error: kbError } = kbState
watch(kbId, kbState.run)
const categories = computed(() => ['全部分类', ...new Set(data.value?.kbs.map(k => k.category) || [])])
const visibleKBs = computed(() => data.value?.kbs.filter(k => category.value === '全部分类' || k.category === category.value) || [])
const filtered = computed(() => data.value?.docs.filter(d => d.active_v && d.title.includes(q.value) && (!kbId.value || d.kb_id === kbId.value) && visibleKBs.value.some(k => k.id === d.kb_id)) || [])
function open(id: string, v: number) { selected.value = { doc_id: id, v }; drawer.value = true }
function choose(value: string) { category.value = value; kbId.value = '' }
async function refresh() {
  await (data.value ? state.refresh() : run())
  if (kbId.value) void kbState.refresh()
  if (data.value && kbId.value && !data.value.kbs.some(k => k.id === kbId.value)) { kbId.value = ''; notice.value = '原知识库已停用或不可见，已刷新可用范围。' }
  if (!categories.value.includes(category.value)) category.value = '全部分类'
}
const route = useRoute(), router = useRouter()
async function openLinked() {
  const id = route.query.document
  await refresh()
  if (typeof id !== 'string' || id!==route.query.document || !data.value) return
  const doc = data.value.docs.find(d => d.id===id)
  if (doc?.active_v) open(doc.id,doc.active_v)
  else notice.value='该制度已换版或不可见，请重新选择。'
  const query = {...route.query}
  delete query.document
  void router.replace({path:route.path,query})
}
watch(() => route.query.document, id => { if (id) void openLinked() })
onMounted(openLinked)
useLiveRefresh(() => { if (!drawer.value && !loading.value) void refresh() }, 60000)
</script>
<template><div class="page-heading heading-row"><div><span class="eyebrow">THE KNOWLEDGE LIBRARY</span><h1>在制度原文中，找到依据。</h1><p class="muted">浏览当前公开的生效版本，核对发布机构与来源。</p></div><span class="library-heading-icon"><AppIcon name="library" :size="40" /></span></div><div class="library-toolbar"><div class="category-tabs" role="group" aria-label="知识库分类"><button v-for="item in categories" :key="item" :class="{ active: category === item }" @click="choose(item)">{{ item }}</button></div><el-button :disabled="loading" @click="refresh"><AppIcon name="refresh" :size="16" />刷新</el-button></div><div class="toolbar"><el-input v-model="q" aria-label="搜索制度" placeholder="搜索制度名称…" clearable><template #prefix><AppIcon name="search" :size="18" /></template></el-input><el-select v-model="kbId" aria-label="筛选知识库" placeholder="全部知识库" clearable><el-option v-for="kb in visibleKBs" :key="kb.id" :label="kb.name" :value="kb.id" /></el-select></div><div v-if="kbId" class="notice" aria-live="polite"><span v-if="kbLoading">正在读取知识库详情…</span><span v-else-if="kbError">{{ kbError }} <button class="text-link" @click="kbState.run">重试</button></span><span v-else-if="kbDetail">{{ kbDetail.name }} · {{ kbDetail.category }} · {{ kbDetail.enabled ? '已启用' : '已停用' }} · {{ kbDetail.document_count }} 份文档（接口统计）</span></div><p v-if="notice" class="notice">{{ notice }}</p><AsyncState :loading="loading" :error="error" :empty="!filtered.length" empty-title="没有匹配的生效制度" empty-text="请调整搜索与分类，或联系发布部门完成上传和审核。" @retry="refresh"><div class="section-caption"><span class="muted small">{{ filtered.length }} 份生效制度</span><span class="muted small">仅展示有权读取的当前版本</span></div><div class="document-grid"><button v-for="doc in filtered" :key="doc.id" class="document-card" @click="open(doc.id, doc.active_v!)"><div class="document-card-top"><span class="document-icon"><AppIcon name="file" :size="25" /></span><span class="status-pill active"><i class="status-dot" />已生效</span></div><span class="document-category">{{ data?.kbs.find(k => k.id === doc.kb_id)?.category }}</span><h2>{{ doc.title }}</h2><p>{{ data?.orgs.find(org => org.id === doc.org_id)?.name || '机构信息暂不可用' }} · V{{ doc.active_v }}</p><div class="document-card-footer"><span>查看原文与核验</span><AppIcon name="up" :size="18" /></div></button></div></AsyncState><SourceDrawer v-model="drawer" :source="selected" /></template>

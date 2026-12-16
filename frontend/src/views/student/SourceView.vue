<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import EvidencePanel from '@/components/sources/EvidencePanel.vue'
import AppIcon from '@/components/common/AppIcon.vue'
const route = useRoute()
const valid = computed(() => /^\d+$/.test(String(route.params.v)) && Number(route.params.v) >= 1 && Number.isSafeInteger(Number(route.params.v)) && (!route.query.chunk || /^\d+$/.test(String(route.query.chunk)) && Number(route.query.chunk) >= 1 && Number.isSafeInteger(Number(route.query.chunk))))
const source = computed(() => ({ doc_id: String(route.params.id), v: Number(route.params.v), chunk: Number(route.query.chunk || 1) }))
</script>
<template><div class="source-page"><RouterLink class="text-link" to="/ask"><AppIcon name="arrow" class="back-arrow" :size="16" />返回智能问答</RouterLink><div class="page-heading"><span class="eyebrow">TRACE THE SOURCE</span><h1>一份引用，一条证据链。</h1><p class="muted">从原文、版本到登记记录，逐项核对答案的依据。</p></div><section class="surface source-surface"><EvidencePanel v-if="valid" :source="source" :historical="route.query.historical === '1'" /><p v-else class="notice warning">版本与片段编号必须为正整数，请检查来源链接。</p></section></div></template>

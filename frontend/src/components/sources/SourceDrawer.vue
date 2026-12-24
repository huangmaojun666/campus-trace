<script setup lang="ts">
import type { SourceRef } from '@/types/api'
import EvidencePanel from './EvidencePanel.vue'
defineProps<{ modelValue: boolean; source: SourceRef | null; historical?: boolean }>()
defineEmits<{ 'update:modelValue': [value: boolean] }>()
</script>
<template><el-drawer :model-value="modelValue" title="来源与可信证据" class="source-drawer" size="min(1040px, 100vw)" destroy-on-close @update:model-value="$emit('update:modelValue', $event)"><template v-if="source"><RouterLink class="text-link drawer-full-link" :to="`/sources/${encodeURIComponent(source.doc_id)}/${source.v}?chunk=${source.chunk || 1}${historical ? '&historical=1' : ''}`" @click="$emit('update:modelValue', false)">在完整页面中查看 ↗</RouterLink><EvidencePanel :source="source" :historical="historical" /></template></el-drawer></template>

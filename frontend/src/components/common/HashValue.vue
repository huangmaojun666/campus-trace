<script setup lang="ts">
import { ref } from 'vue'
import { ElMessage } from 'element-plus'
import AppIcon from './AppIcon.vue'
defineProps<{ value?: string; label: string }>()
const expanded = ref(false)
async function copy(value: string) { try { await navigator.clipboard.writeText(value); ElMessage.success('已复制完整摘要') } catch { expanded.value = true; ElMessage.info('请展开摘要后手动复制') } }
</script>
<template><div class="hash-row"><span class="muted">{{ label }}</span><div v-if="value" class="hash-value"><button class="hash-text" :aria-label="`${expanded ? '收起' : '展开'}${label}`" :aria-expanded="expanded" @click="expanded = !expanded"><code>{{ expanded ? value : `${value.slice(0, 12)}…${value.slice(-10)}` }}</code></button><button class="icon-button" :aria-label="`复制${label}`" @click="copy(value)"><AppIcon name="copy" :size="15" /></button></div><span v-else class="muted">未提供</span></div></template>

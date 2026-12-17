<script setup lang="ts">
import { computed } from 'vue'
import AppIcon from './AppIcon.vue'
const props = withDefaults(defineProps<{ loading?: boolean; error?: string; empty?: boolean; emptyTitle?: string; emptyText?: string }>(), { emptyTitle: '暂无内容', emptyText: '准备好数据后，可点击刷新重试。' })
const details = computed(() => props.error?.split(/（(请求编号：[^）]+)）$/))
defineEmits<{ retry: [] }>()
</script>
<template>
  <div v-if="loading" class="state-box" aria-live="polite" aria-busy="true"><el-skeleton :rows="4" animated /><p>正在加载，请稍候…</p></div>
  <div v-else-if="error" class="state-box error" role="alert">
    <AppIcon name="warning" :size="30" />
    <h3>暂时无法加载</h3>
    <p>{{ details?.[0] }}<small v-if="details?.[1]">{{ details[1] }}</small></p>
    <el-button @click="$emit('retry')">重试</el-button>
  </div>
  <div v-else-if="empty" class="state-box"><AppIcon name="book" :size="36" /><h3>{{ emptyTitle }}</h3><p>{{ emptyText }}</p><slot name="empty-action"><el-button @click="$emit('retry')">刷新</el-button></slot></div>
  <slot v-else />
</template>
<style scoped>
.error p { max-width:48em; text-wrap:balance; margin-inline:auto; line-height:1.8; color:#805d32 }
.error small { display:block; margin-top:6px; color:#64756e; font-size:11px }
</style>

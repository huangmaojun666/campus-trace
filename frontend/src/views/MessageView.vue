<script setup lang="ts">
import AppIcon from '@/components/common/AppIcon.vue'
defineProps<{ kind: 'forbidden' | 'missing' }>()
</script>
<template><div class="message-page"><AppIcon name="shield" :size="48" /><span class="eyebrow">{{ kind === 'forbidden' ? '403 · ACCESS DENIED' : '404 · PAGE NOT FOUND' }}</span><h1>{{ kind === 'forbidden' ? '当前账号没有访问权限' : '这个页面暂时找不到' }}</h1><p class="muted">{{ kind === 'forbidden' ? '管理端仅对授权的发布员、审核员和管理员开放。' : '请检查地址，或返回智能问答继续。' }}</p><RouterLink class="button-link primary" to="/ask">返回智能问答</RouterLink></div></template>

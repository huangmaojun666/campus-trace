<script setup lang="ts">
import AppIcon from '@/components/common/AppIcon.vue'
</script>
<template><div class="admin-shell"><aside class="admin-sidebar"><h2>知源 · 管理端</h2><RouterLink to="/admin/overview"><AppIcon name="dashboard" />管理概览</RouterLink><RouterLink to="/admin/documents"><AppIcon name="file" />文档管理</RouterLink><RouterLink to="/ask"><AppIcon name="arrow" />学生端预览</RouterLink></aside><main class="admin-workspace"><RouterView /></main></div></template>

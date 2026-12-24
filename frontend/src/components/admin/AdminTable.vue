<script setup lang="ts">
import AsyncState from '@/components/common/AsyncState.vue'
defineProps<{ loading: boolean; error: string; total: number; page: number; size: number; emptyTitle?:string; emptyText?:string }>()
defineEmits<{ change: [page: number]; retry: [] }>()
</script>
<template>
  <AsyncState :loading="loading" :error="error" :empty="total === 0" :empty-title="emptyTitle || '暂无记录'" :empty-text="emptyText || '请检查筛选条件或刷新列表。'" @retry="$emit('retry')">
    <div class="admin-scroll"><table><thead><tr><slot name="columns" /></tr></thead><tbody><slot /></tbody></table></div>
    <footer class="admin-page">
      共 {{ total }} 条 · 第 {{ page }} / {{ Math.ceil(total / size) }} 页
      <el-button :disabled="page <= 1" @click="$emit('change', page - 1)">上一页</el-button>
      <el-button :disabled="page * size >= total" @click="$emit('change', page + 1)">下一页</el-button>
    </footer>
  </AsyncState>
</template>

<script setup lang="ts">
import type { Status } from '@/types/api'
defineProps<{ status?: Status; sync?: string }>()
const labels: Record<string, string> = { pending: '待审核', active: '已生效', expired: '已替换', rejected: '已驳回', revoked: '已废止', processing: '同步待确认', failed: '同步失败' }
</script>
<template><span class="status-pill" :class="sync === 'failed' || sync === 'processing' ? sync : status"><i class="status-dot" />{{ labels[sync === 'failed' || sync === 'processing' ? sync : status || ''] || '状态未知' }}</span></template>

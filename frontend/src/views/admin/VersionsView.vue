<script setup lang="ts">
import { ref } from 'vue'
import { ElTimeline, ElTimelineItem } from 'element-plus'
import { versions } from '@/api/admin/documents'
import { useAsync } from '@/composables/useAsync'
import { formatTime } from '@/utils/format'
import AsyncState from '@/components/common/AsyncState.vue'
import VersionBadge from '@/components/admin/VersionBadge.vue'
import TxDetail from '@/components/admin/TxDetail.vue'

const props = defineProps<{ id: string }>()
const { data, loading, error, run } = useAsync(async () => (await versions(props.id)).sort((a, b) => b.v - a.v))
const tx = ref('')
run()
</script>
<template>
  <header class="admin-head"><h1>版本历史</h1><RouterLink to="/admin/documents">返回文档管理</RouterLink></header>
  <section class="admin-card">
    <AsyncState :loading="loading" :error="error" :empty="!data?.length" @retry="run">
      <h2>{{ data?.[0]?.title }}</h2>
      <el-timeline>
        <el-timeline-item v-for="item in data" :key="item.v" :timestamp="formatTime(item.created_at)" placement="top">
          <VersionBadge :version="item" />
          <p>{{ item.org_name }} · 提交人 {{ item.author_id }}</p>
          <p v-if="item.reviewer_id">审核人 {{ item.reviewer_id }} · {{ formatTime(item.reviewed_at) }}</p>
          <p v-if="item.comment">{{ item.comment }}</p>
          <el-button v-if="item.tx_hash" link type="primary" @click="tx = item.tx_hash">查看交易回执</el-button>
          <small v-else class="muted">暂无交易哈希</small>
        </el-timeline-item>
      </el-timeline>
    </AsyncState>
  </section>
  <el-dialog :model-value="!!tx" title="交易回执" @close="tx = ''"><TxDetail v-if="tx" ledger="fisco" :tx-hash="tx" /></el-dialog>
</template>
<style scoped>
.el-timeline { margin-top:24px; padding-left:6px }
.admin-card { overflow-wrap:anywhere }
</style>

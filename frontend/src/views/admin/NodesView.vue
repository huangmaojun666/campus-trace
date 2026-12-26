<script setup lang="ts">
import { computed, ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { nodes } from '@/api/admin'
import { useAsync } from '@/composables/useAsync'
import NetworkMap from '@/components/admin/NetworkMap.vue'
import AdminTable from '@/components/admin/AdminTable.vue'

import { useLiveRefresh } from '@/composables/useLiveRefresh'
const page = ref(1), size = 20
const { data, loading, error, run, refresh } = useAsync(() => nodes(page.value, size))
const highest = computed(() => Math.max(-1,...(data.value?.items || []).filter(n=>n.online).map(n=>n.height)))
useLiveRefresh(() => { if (!loading.value) void refresh() })
run()
</script>
<template>
  <header class="admin-head">
    <h1>节点状态</h1>
    <el-button :loading="loading" @click="run"><RefreshCw :size="15" />刷新</el-button>
  </header>
  <section class="admin-card">
    <div class="admin-head">
      <h2>联盟链节点与连接关系</h2>
      <span v-if="data?.items.length">本页在线 {{ data.items.filter(n => n.online).length }} / {{ data.items.length }}</span>
    </div>
    <p v-if="data?.items.some(n => !n.online)" role="status">存在离线节点，请检查对应机构的节点服务和网络连接。</p>
    <NetworkMap v-if="data?.items.length" :nodes="data.items" />
    <AdminTable :loading="loading" :error="error" :total="data?.total ?? 0" :page="page" :size="size"
      @retry="run" @change="page = $event; run()">
      <template #columns><th>节点 ID</th><th>所属机构</th><th>状态</th><th>区块高度</th><th>落后本页最高高度</th><th>已连接节点 ID</th></template>
      <tr v-for="node in data?.items" :key="node.id">
        <td><code>{{ node.id }}</code></td><td>{{ node.org_name }}</td>
        <td><el-tag :type="node.online ? 'success' : 'danger'">{{ node.online ? '在线' : '离线' }}</el-tag></td>
        <td>{{ node.height < 0 ? '未知' : node.height }}</td>
        <td>{{node.online && node.height>=0 ? highest-node.height+' 块' : '—'}}</td>
        <td><div v-for="peer in node.peers" :key="peer"><code>{{ peer }}</code></div>
          <span v-if="!node.peers.length" class="muted">{{ node.online ? '无连接' : '未知' }}</span></td>
      </tr>
    </AdminTable>
  </section>
</template>
<style scoped>
.admin-card :deep(.map-caption){margin-bottom:22px}
p { color:#945322; margin:0 0 18px }
</style>

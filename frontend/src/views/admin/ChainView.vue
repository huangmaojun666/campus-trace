<script setup lang="ts">
import { ref } from 'vue'
import { RefreshCw } from 'lucide-vue-next'
import { network, blocks } from '@/api/admin'
import { useAsync } from '@/composables/useAsync'
import { formatTime } from '@/utils/format'
import AsyncState from '@/components/common/AsyncState.vue'
import HashValue from '@/components/common/HashValue.vue'
import AdminTable from '@/components/admin/AdminTable.vue'
import TxDetail from '@/components/admin/TxDetail.vue'

const { data: chain, loading, error, run } = useAsync(network)
const height = ref(''), selected = ref<number>(), page = ref(1), size = 10
const invalid = ref(false), hash = ref(''), receipt = ref('')
const receiptPanel = ref<HTMLElement>(), requestId = ref(0)
const { data, loading: waiting, error: fault, run: load } = useAsync(() => blocks(page.value, size, selected.value))

async function refresh() {
  await run()
  if (chain.value?.ledger === 'fisco') await load()
}
function search() {
  const value = height.value.trim()
  invalid.value = !!value && (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)))
  if (invalid.value) return
  selected.value = value ? Number(value) : undefined
  page.value = 1
  load()
}
function inspect(value: string) {
  hash.value = receipt.value = value.trim()
  requestId.value++
  receiptPanel.value?.scrollIntoView({ block: 'nearest' })
}
refresh()
</script>
<template>
  <header class="admin-head">
    <h1>链浏览器</h1>
    <el-button :loading="loading" @click="refresh"><RefreshCw :size="15" />刷新</el-button>
  </header>
  <AsyncState :loading="loading" :error="error" :empty="!chain" @retry="refresh">
    <section v-if="chain?.ledger === 'local'" class="admin-card">本地模式未启用真实链，无法查询区块和交易回执。</section>
    <template v-else-if="chain">
      <section class="admin-card">
        <div class="admin-tools">
          <h2>区块高度 #{{ chain.height }}</h2>
          <span>链 ID {{ chain.chain_id }}</span><span>群组 {{ chain.group_id }}</span>
          <span>在线节点 {{ chain.nodes_online }}</span><span>交易总数 {{ chain.tx_count }}</span>
        </div>
        <HashValue label="合约地址" :value="chain.contract" />
      </section>
      <section ref="receiptPanel" class="admin-card">
        <form class="admin-tools" @submit.prevent="inspect(hash)">
          <h2>交易回执</h2>
          <el-input v-model="hash" @input="receipt = ''" aria-label="交易哈希" placeholder="输入交易哈希，或点击下方区块中的交易" clearable />
          <el-button type="primary" native-type="submit" :disabled="!hash.trim()">查询回执</el-button>
        </form>
        <TxDetail v-if="receipt" :key="requestId" :tx-hash="receipt" :ledger="chain.ledger" />
      </section>
      <section class="admin-card">
        <form class="admin-tools" @submit.prevent="search">
          <h2>{{ selected === undefined ? '最新区块' : '区块 #' + selected }}</h2>
          <el-input v-model="height" inputmode="numeric" aria-label="区块高度" placeholder="输入区块高度" clearable />
          <el-button type="primary" native-type="submit">查询区块</el-button>
          <el-button @click="height = ''; search()">最新区块</el-button>
        </form>
        <p v-if="invalid" role="alert">请输入有效的非负整数高度。</p>
        <AdminTable :loading="waiting" :error="fault" :total="data?.total ?? 0" :page="page" :size="size"
          @retry="load" @change="page = $event; load()">
          <template #columns><th>高度</th><th>出块时间</th><th>区块哈希</th><th>交易哈希</th></template>
          <tr v-for="block in data?.items" :key="block.hash">
            <td>#{{ block.number }}</td><td>{{ formatTime(block.timestamp) }}</td><td><code>{{ block.hash }}</code></td>
            <td>
              <span v-if="!block.tx_hashes.length" class="muted">无交易</span>
              <button v-for="tx in block.tx_hashes" :key="tx" class="tx" @click="inspect(tx)">{{ tx }}</button>
            </td>
          </tr>
        </AdminTable>
      </section>
    </template>
  </AsyncState>
</template>
<style scoped>
.admin-card + .admin-card { margin-top:16px }
.admin-tools > .el-input { flex:1 1 220px }
form:only-child { margin-bottom:0 }
.tx { display:block; text-align:left; color:var(--el-color-primary); background:none; border:none; padding:4px 0; font-family:monospace; overflow-wrap:anywhere }
.tx:hover { text-decoration:underline }
p { color:var(--el-color-danger) }
</style>

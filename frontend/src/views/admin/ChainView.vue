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
const invalid = ref(false), hash = ref(''), receipt = ref(''), invalidHash = ref(false)
const receiptPanel = ref<HTMLElement>(), requestId = ref(0)
const { data, loading: waiting, error: fault, run: load } = useAsync(() => {
  // 切换区块时清除上次交易，避免空页或故障时仍展示之前的成功回执。
  receipt.value = ''
  return blocks(page.value, size, selected.value)
})

async function refresh() {
  receipt.value = ''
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
  hash.value = value.trim()
  invalidHash.value = !/^0x[0-9a-fA-F]{64}$/.test(hash.value)
  receipt.value = invalidHash.value ? '' : hash.value
  if (invalidHash.value) return
  requestId.value++
  receiptPanel.value?.scrollIntoView({ block: 'nearest' })
}
refresh()
const operations:Record<string,string> = {register:'文档登记',approve:'审核通过',reject:'审核驳回',revoke:'版本废止'}
</script>
<template>
  <header class="admin-head">
    <h1>链浏览器</h1>
    <el-button :loading="loading || waiting" @click="refresh"><RefreshCw :size="15" />刷新</el-button>
  </header>
  <AsyncState :loading="loading" :error="error" :empty="!chain" @retry="refresh">
    <section v-if="chain?.ledger === 'local'" class="admin-card">本地模式未启用真实链，无法查询区块和交易回执。</section>
    <template v-else-if="chain">
      <section class="admin-card">
        <div class="admin-tools chain-summary">
          <h2>区块高度 #{{ chain.height }}</h2>
          <span>链 ID {{ chain.chain_id }}</span><span>群组 {{ chain.group_id }}</span>
          <span>在线节点 {{ chain.nodes_online }}</span><span>交易总数 {{ chain.tx_count }}</span>
        </div>
        <HashValue label="合约地址" :value="chain.contract" />
      </section>
      <section ref="receiptPanel" class="admin-card">
        <form class="admin-tools" @submit.prevent="inspect(hash)">
          <h2>交易回执</h2>
          <el-input v-model="hash" @input="receipt = ''; invalidHash = false" aria-label="交易哈希" placeholder="输入交易哈希，或点击下方区块中的交易" clearable />
          <el-button type="primary" native-type="submit" :disabled="!hash.trim()">查询回执</el-button>
        </form>
        <p v-if="invalidHash" role="alert">交易哈希应为 0x 开头的 64 位十六进制值。</p>
        <TxDetail v-if="receipt" :key="requestId" :tx-hash="receipt" :ledger="chain.ledger" />
      </section>
      <section class="admin-card">
        <form class="admin-tools" @submit.prevent="search">
          <h2>{{ selected === undefined ? '最新区块' : '区块 #' + selected }}</h2>
          <el-input v-model="height" @input="invalid = false" inputmode="numeric" aria-label="区块高度" placeholder="输入区块高度" clearable />
          <el-button type="primary" native-type="submit" :loading="waiting">查询区块</el-button>
          <el-button :disabled="waiting" @click="height = ''; search()">最新区块</el-button>
        </form>
        <p v-if="invalid" role="alert">请输入有效的非负整数高度。</p>
        <AdminTable :loading="waiting" :error="fault" :total="data?.total ?? 0" :page="page" :size="size"
          @retry="load" @change="page = $event; load()">
          <template #columns><th>高度</th><th>出块时间</th><th>已确认业务</th><th>区块哈希</th><th>交易哈希</th></template>
          <tr v-for="block in data?.items" :key="block.hash">
            <td class="height">#{{ block.number }}</td><td>{{ block.number === 0 ? '创世区块' : formatTime(block.timestamp) }}</td>
            <td>
              <div v-for="event in block.business" :key="event.tx_hash">
                <RouterLink :to="'/admin/versions/'+encodeURIComponent(event.doc_id)">{{event.title}} · V{{event.v}}</RouterLink>
                <small>{{event.org}} · {{operations[event.action] || event.action}}</small>
                <button class="text-link" @click="inspect(event.tx_hash)">查看回执</button>
              </div>
              <span v-if="!block.business?.length" class="muted">—</span>
            </td>
            <td><details><summary><code>{{ block.hash.slice(0,10) }}…{{ block.hash.slice(-8) }}</code></summary><code>{{ block.hash }}</code></details></td>
            <td>
              <span v-if="!block.tx_hashes.length" class="muted">无交易</span>
              <button v-for="tx in block.tx_hashes" :key="tx" class="tx" :title="tx" :aria-label="tx" @click="inspect(tx)">{{ tx.slice(0,12) }}…{{ tx.slice(-8) }} ↗</button>
            </td>
          </tr>
        </AdminTable>
      </section>
    </template>
  </AsyncState>
</template>
<style scoped>
.chain-summary{color:#e0f1ea;border-radius:10px;padding:18px 22px;background:#124a42;gap:16px 30px}
.chain-summary h2{font-size:21px;color:white;margin-right:auto}
.height{font-weight:700;color:#0e6357}
.height::before{content:'';background:#198373;display:inline-block;width:9px;height:9px;border-radius:2px;transform:rotate(45deg);margin-right:10px}
summary{cursor:pointer}
details[open] code{word-break:break-all}

.admin-card + .admin-card { margin-top:16px }
.admin-tools > .el-input { flex:1 1 220px }
form:only-child { margin-bottom:0 }
.tx { display:block; text-align:left; color:var(--el-color-primary); background:none; border:none; padding:4px 0; font-family:monospace; overflow-wrap:anywhere }
.tx:hover { text-decoration:underline }
p { color:var(--el-color-danger) }
</style>

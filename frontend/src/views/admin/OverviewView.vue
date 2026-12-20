<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Files, MessagesSquare, ShieldCheck, ShieldAlert, RefreshCw, Network } from 'lucide-vue-next'
import { dashboard, network, nodes } from '@/api/admin'
import AsyncState from '@/components/common/AsyncState.vue'
import { useAsync } from '@/composables/useAsync'

const days = ref(7)
const { data, loading, error, run } = useAsync(() => dashboard(days.value))
const { data: chain, loading: waiting, error: fault, run: refreshNetwork } = useAsync(network)
const { data: list, loading: pending, error: nodeError, run: refreshNodes } = useAsync(() => nodes())
async function refreshChain() {
  await refreshNetwork()
  if (chain.value?.ledger === 'fisco') await refreshNodes()
}
watch(days, run, { immediate: true })
refreshChain()
const peak = computed(() => Math.max(1, ...data.value?.daily.flatMap(d => [d.questions, d.blocked]) || []))
const metrics = computed(() => {
  const s = data.value
  return s ? [
    { label: '文档总数', value: s.documents, note: s.chunks + ' 个知识片段', icon: Files },
    { label: '问答次数', value: s.questions, note: '近 ' + days.value + ' 天', icon: MessagesSquare },
    { label: '校验通过率', value: s.checks ? (100 * s.verified / s.checks).toFixed(1) + '%' : '暂无数据',
      note: `${s.verified} 次通过 / ${s.checks} 次校验`, icon: ShieldCheck },
    { label: '拦截次数', value: s.blocked, note: '近 ' + days.value + ' 天', icon: ShieldAlert },
  ] : []
})
</script>
<template>
  <header class="admin-head">
    <h1>管理概览</h1>
    <div>
      <el-select v-model="days" aria-label="统计周期" style="width:110px;margin-right:10px">
        <el-option v-for="n in [7, 14, 30]" :key="n" :value="n" :label="'近 ' + n + ' 天'" />
      </el-select>
      <el-button :loading="loading || waiting || pending" @click="run(); refreshChain()"><RefreshCw :size="15" />刷新</el-button>
    </div>
  </header>
  <AsyncState :loading="loading" :error="error" @retry="run">
    <template v-if="data">
      <div class="metrics">
        <section v-for="m in metrics" :key="m.label" class="admin-card">
          <component :is="m.icon" :size="36" />{{ m.label }}
          <strong>{{ m.value.toLocaleString() }}</strong><small>{{ m.note }}</small>
        </section>
      </div>
      <div class="charts">
        <section class="admin-card">
          <div class="admin-head"><h2>问答趋势 <small>UTC</small></h2><small class="legend">问答 <i /> 拦截</small></div>
          <div class="admin-scroll">
            <div class="plot" :style="{ minWidth: days * 46 + 'px' }">
              <div v-for="d in data.daily" :key="d.date" class="day" :title="d.date + ' 问答 ' + d.questions + '，拦截 ' + d.blocked">
                <div v-for="(val, i) in [d.questions, d.blocked]" :key="i" class="bar" :style="{ height: val / peak * 80 + '%' }"><span>{{ val }}</span></div>
                <small>{{ d.date.slice(5).replace('-', '/') }}</small>
              </div>
            </div>
          </div>
        </section>
        <section class="admin-card">
          <h2>机构文档分布</h2>
          <p v-if="!data.by_org.length" class="empty">暂无文档</p>
          <div class="distribution">
            <div v-for="o in data.by_org" :key="o.org_name">
              <b>{{ o.count }}</b>{{ o.org_name }}
              <div><div :style="{ width: o.count / Math.max(1, data.documents) * 100 + '%' }" /></div>
            </div>
          </div>
        </section>
      </div>
    </template>
  </AsyncState>
  <section class="admin-card">
    <div class="admin-head"><h2>链节点概览</h2><RouterLink to="/admin/nodes">查看全部节点</RouterLink></div>
    <AsyncState :loading="waiting" :error="fault" :empty="!chain" @retry="refreshChain">
      <div v-if="chain?.ledger === 'local'" class="empty">本地模式未启用真实链。</div>
      <div v-else-if="chain">
        <div class="admin-tools">
          <strong>区块高度 #{{ chain.height }}</strong>
          <span>在线节点 {{ chain.nodes_online }}</span><span>交易总数 {{ chain.tx_count }}</span>
          <small v-if="list">显示 {{ list.items.length }} / {{ list.total }} 个节点</small>
        </div>
        <AsyncState :loading="pending" :error="nodeError" @retry="refreshChain">
          <div v-if="!list?.items.length" class="empty"><Network :size="20" /> 暂无节点</div>
          <div v-else class="admin-scroll">
            <table><thead><tr><th>节点</th><th>所属机构</th><th>状态</th><th>区块高度</th></tr></thead>
              <tbody><tr v-for="n in list.items" :key="n.id">
                <td>{{ n.id }}</td><td>{{ n.org_name }}</td>
                <td><el-tag :type="n.online ? 'success' : 'danger'">{{ n.online ? '在线' : '离线' }}</el-tag></td>
                <td>{{ n.height < 0 ? '未知' : n.height }}</td>
              </tr></tbody>
            </table>
          </div>
        </AsyncState>
      </div>
    </AsyncState>
  </section>
</template>
<style scoped>
.metrics,.charts { display:grid; gap:18px; grid-template-columns:repeat(4,1fr); margin-bottom:18px }
.metrics strong { display:block; font-size:30px; line-height:1.5; margin:5px 0 }
.metrics svg { float:right; color:var(--color-primary); background:var(--color-primary-soft); padding:8px; border-radius:10px }
.metrics section:last-child svg { color:#a46120; background:#fdf1df }
small,.empty { font-size:12px; color:#62766e; font-weight:400 }
.charts { grid-template-columns:1.8fr 1fr }
.plot { height:180px; margin-bottom:30px; display:flex; background:repeating-linear-gradient(to top,#e7edea 0 1px,transparent 1px 36px) }
.day { position:relative; flex:1; display:flex; align-items:end; justify-content:center; gap:4px }
.day small { position:absolute; top:104% }
.bar { width:min(25%,20px); position:relative; border-radius:4px 4px 0 0 }
.bar span { position:absolute; bottom:100%; left:50%; transform:translateX(-50%); font-size:11px }
.legend:before,.legend i { content:''; display:inline-block; width:9px; height:9px; border-radius:2px; margin:0 4px 0 12px }
.bar,.legend:before { background:#218473 }
.bar + .bar,.legend i { background:#e49c50 }
.distribution { max-height:220px; overflow:auto; overflow-wrap:anywhere }
.distribution > div { margin-top:17px; font-size:13px }
.distribution b { float:right }
.distribution > div div { background:#edf3f1; height:7px; border-radius:6px; margin-top:6px }
.distribution > div div div { background:#459789 }
.empty { text-align:center; padding:24px; background:var(--color-background) }
@media(max-width:1050px) { .metrics { grid-template-columns:repeat(2,1fr); gap:10px } .charts { grid-template-columns:1fr } }
@media(max-width:480px) { .metrics svg { width:24px; height:24px; padding:4px } }
</style>

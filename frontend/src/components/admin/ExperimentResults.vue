<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { methods, scenes, type Result, type Scene } from '@/api/admin/experiments'
import { isMock } from '@/config'
import HashValue from '@/components/common/HashValue.vue'

const props = defineProps<{ result: Result }>()
const config = props.result.run.config
const scene = ref<Scene>(config.scenes[0])
const caseId = ref('')
const round = ref(1)
const samples = computed(() => props.result.samples.filter(s => s.scene === scene.value))
const ids = computed(() => [...new Set(samples.value.map(s => s.case_id))].sort())
const rounds = computed(() => [...new Set(samples.value.filter(s => s.case_id === caseId.value).map(s => s.repeat))].sort((a,b) => a-b))
watch(ids, values => caseId.value = values[0] || '', { immediate: true })
watch(rounds, values => round.value = values[0], { immediate: true })
const selected = computed(() => samples.value.filter(s => s.case_id === caseId.value && s.repeat === round.value))
const groups = computed(() => config.groups.map(group => ({
  group, sample: selected.value.find(s => s.group === group),
  metric: props.result.metrics.find(m => m.scene === scene.value && m.group === group),
})))
function rate(n: number, total: number) {
  return total ? (100 * n / total).toFixed(1).replace(/\.0$/, '') + '%' : '—'
}
</script>
<template>
  <section class="admin-card">
    <div class="admin-tools">
      <h2>分组统计</h2>
      <select v-model="scene" aria-label="统计场景">
        <option v-for="s in config.scenes" :key="s" :value="s">{{ scenes[s] }}</option>
      </select>
      <span class="muted">{{ samples.length }} 条逐轮记录</span>
    </div>
    <div class="admin-scroll">
      <table aria-label="分组统计">
        <thead><tr><th>实验方法</th><th>正确率（正确 / 样本）</th><th>拒答率</th><th>无效引用率</th><th>均值 / P95（ms）</th></tr></thead>
        <tbody>
          <tr v-for="{ group, metric: m } in groups" :key="group">
            <td>{{ methods[group] }}</td>
            <template v-if="m && m.evaluated">
              <td><strong>{{ rate(m.correct,m.evaluated) }}</strong> · {{ m.correct }} / {{ m.evaluated }}
                <div class="bar"><div :style="{ width: rate(m.correct,m.evaluated) }" /></div>
              </td>
              <td>{{ rate(m.refused,m.evaluated) }} · {{ m.refused }} / {{ m.evaluated }}</td>
              <td>{{ rate(m.invalid_citations,m.citation_count) }} · {{ m.invalid_citations }} / {{ m.citation_count }}</td>
              <td>{{ m.mean_ms }} / {{ m.p95_ms }}</td>
            </template>
            <td v-else colspan="4">暂无评测数据</td>
          </tr>
        </tbody>
      </table>
    </div>
    <p class="note">统计仅包含成功评测的样本。无效引用率按引用总数计算，无引用时显示「—」。应拒答题需拒答且无引用才计为正确。</p>
    <div class="admin-tools">
      <h2>逐题对比</h2>
      <template v-if="ids.length">
        <select v-model="caseId" aria-label="题号"><option v-for="id in ids" :key="id">{{ id }}</option></select>
        <select v-model="round" aria-label="轮次"><option v-for="n in rounds" :key="n" :value="n">第 {{ n }} 轮</option></select>
        <span>预期答案 · {{ selected[0]?.expected || '未提供' }}</span>
      </template>
    </div>
    <div v-if="ids.length" class="answers">
      <article v-for="{ group, sample } in groups" :key="group">
        <strong>{{ methods[group] }}</strong>
        <template v-if="sample">
          <small>{{ sample.refused ? '拒答' : '回答' }} · {{ sample.elapsed_ms }} ms</small>
          <p>{{ sample.answer || '未提供回答文本' }}</p>
          <div v-for="(c,i) in sample.citations" :key="i" class="source">
            <b>[{{ i+1 }}] {{ c.title }} · V{{ c.v }}</b>
            <small>{{ c.doc_id }} · 片段 {{ c.chunk }} · {{ c.ledger === 'local' ? '本地登记' : '链上登记' }}</small>
            <small>{{ c.verified ? (isMock ? '模拟核验通过' : '核验通过') : group === 'plain' ? '未执行核验' : '核验未通过' }}</small>
            <HashValue v-if="c.ledger === 'fisco' && c.tx_hash" label="交易哈希" :value="c.tx_hash" />
            {{ c.text }}
          </div>
          <small v-if="!sample.citations.length">无引用</small>
        </template>
        <p v-else>该轮缺少记录</p>
      </article>
    </div>
    <p v-else>当前场景暂无逐题记录</p>
  </section>
</template>
<style scoped>
.admin-tools { margin-bottom:14px }
td { white-space:nowrap }
.bar { height:5px; border-radius:4px; background:var(--color-border); margin-top:7px }
.bar div { height:100%; border-radius:inherit; background:var(--color-primary) }
.note, small { display:block; color:#647970; font-size:12px }
.note { margin:12px 0 28px }
.answers { display:grid; grid-auto-columns:minmax(0,1fr); grid-auto-flow:column; gap:14px }
article { background:var(--color-background); border-radius:8px; padding:16px; overflow-wrap:anywhere; line-height:1.7 }
article strong { color:var(--color-primary) }
article p { margin:10px 0; white-space:pre-wrap }
.source { font-size:13px; border-top:1px solid var(--color-border); padding-top:10px; margin-top:10px }
@media(max-width:900px){ .answers { grid-auto-flow:row } }
</style>

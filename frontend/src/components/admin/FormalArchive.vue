<script setup lang="ts">
import { computed, ref } from 'vue'
import { Expand, Minimize2 } from 'lucide-vue-next'
import { methods, scenes, type Scene, type Group } from '@/api/admin/experiments'
import { cases, samples } from '@/api/admin/formal.json'

const scene = ref<Scene>('chunk')
const index = ref(0)
const round = ref(1)
const presenting = ref(false)
const questions = computed(() => cases.filter(c => c.scene === scene.value))
const question = computed(() => questions.value[index.value])
const groups = Object.keys(methods) as Group[]
const outcomes = {correct:'正确', wrong:'回答错误', failed:'运行失败'}
const stats = groups.map(group => {
  const rows = samples.filter(s => s.group === group)
  return { group, total:rows.length, counts:Object.entries(outcomes).map(([key,label]) =>
    ({key,label,n:rows.filter(s => s.outcome === key).length})) }
})
const selected = computed(() => groups.map(group => ({
  group, sample:samples.find(s => s.id === question.value.id && s.group === group && s.round === round.value)!,
})))
const normalIds = new Set(cases.filter(c => c.scene === 'normal').map(c => c.id))
function mean(group:Group) {
  const rows = samples.filter(s => normalIds.has(s.id) && s.group === group)
  return rows.reduce((sum,s) => sum+s.ms,0)/rows.length
}
const overhead = Math.round(mean('chain')-mean('central'))
</script>
<template>
  <section class="archive" :class="{presenting}" @keydown.esc="presenting=false">
    <div class="admin-card comparison">
      <header class="admin-head">
        <div><h2>同题对比 <small>正式实验存档 · 只读</small></h2></div>
        <el-button @click="presenting=!presenting">
          <component :is="presenting ? Minimize2 : Expand" :size="16"/>{{ presenting?'退出演示':'放大演示' }}
        </el-button>
      </header>
      <div class="scenes">
        <button v-for="(label,key) in scenes" :key="key" :aria-pressed="scene===key"
          @click="scene=key; index=0; round=1">{{ label }}</button>
      </div>
      <div class="question">
        <h3>{{ question.question }}</h3>
        <select v-model="index" aria-label="存档题号"><option v-for="(q,i) in questions" :key="q.id" :value="i">{{ q.id }}</option></select>
        <select v-model="round" aria-label="存档轮次"><option v-for="i in 3" :key="i" :value="i">第 {{ i }} 轮</option></select>
      </div>
      <p class="context">
        <template v-if="scene==='chunk'">{{ question.original }} <b>篡改后</b> {{ question.changed }}</template>
        <template v-else-if="scene==='version' || scene==='pending'">V1 · {{ question.original }} <b>V2 {{ scene==='pending'?'待审核':'已生效' }}</b> {{ question.revision }}</template>
        <template v-else>{{ scenes[scene] }}</template>
        <strong>预期 · {{ question.expected }}</strong>
      </p>
      <div class="results">
        <div v-for="{group,sample} in selected" :key="group" class="method" :class="sample.outcome">
          <h4>{{ methods[group] }}</h4>
          <p>{{ sample.outcome==='failed' ? '模型运行失败' : sample.refused ? '拒绝回答' : sample.answer.replace(/\[\d+\]/g, '') }}</p>
          <span>{{ outcomes[sample.outcome as keyof typeof outcomes] }} · {{ Math.round(sample.ms) }} ms</span>
          <small v-if="sample.refused">{{ sample.answer }}</small>
          <details v-else-if="sample.answer"><summary>查看原始回答</summary>{{ sample.answer }}</details>
        </div>
      </div>
    </div>
    <div class="admin-card totals">
      <header class="admin-head"><h2>全量结果 · {{ samples.length }} 条</h2><span>36 题 × 3 组 × 3 轮</span></header>
      <div class="summary-row" v-for="item in stats" :key="item.group">
        <b>{{ methods[item.group] }}</b>
        <div class="bar">
          <template v-for="c in item.counts" :key="c.key"><span v-if="c.n" :class="c.key" :style="{flex:c.n}">{{ c.label }} {{ c.n }}</span></template>
        </div>
      </div>
      <p>正常场景 18 对样本中，联盟链校验比数据库校验平均增加 {{ overhead }} ms，可额外核对审批交易和跨节点记录。</p>
      <small>来源 · experiments/formal/evidence-chain/results.csv　历史实验链数据，与当前服务状态无关。</small>
    </div>
  </section>
</template>
<style scoped>
.archive { display:grid;gap:16px;min-width:0 }
.presenting {position:fixed;inset:0;z-index:1500;overflow:auto;background:#edf4f0;padding:clamp(12px,4vw,64px);align-content:start}
.presenting .comparison{padding:clamp(16px,4vw,60px)}
details{margin-top:8px;font-size:14px}
summary{cursor:pointer}
.presenting .method h4,.presenting .context,.presenting .method span{font-size:17px}
.presenting .method p{font-size:clamp(24px,3vw,44px)}
small{font-size:13px;font-weight:400;color:#526e63}
h2 small{display:inline-block;margin-left:8px;background:#eef4ef;padding:5px 9px;border-radius:6px}
.scenes,.question,.context{display:flex;align-items:center;flex-wrap:wrap;gap:10px}
.scenes button{background:white;color:#36574c;border:1px solid #dce6e0;padding:9px 15px;border-radius:8px;font-size:15px}
.scenes button[aria-pressed=true]{background:#12594e;color:white;border-color:#12594e}
.question{margin:22px 0 14px}
h3{margin-right:auto;font-size:clamp(19px,1.8vw,28px);color:#103d33}
.context{padding:12px 16px;background:#f4f6f5;border-radius:8px;line-height:1.6}
.context b{color:#98411e}
.context strong{margin-left:auto}
.results{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px;margin-top:16px}
.method{padding:20px;border-radius:10px;overflow-wrap:anywhere}
.method p{font-size:24px;font-weight:650;margin:16px 0}
.method small{display:block;margin-top:10px}
.correct{background:#e6f6ee;color:#105746}
.wrong{background:#fff0ec;color:#982c1c}
.failed{background:#f1f2f6;color:#525966}
.summary-row{display:grid;grid-template-columns:150px 1fr;gap:10px;align-items:center;margin-bottom:10px}
.bar{display:flex;border-radius:6px;overflow:hidden;font-weight:600;text-align:center}
.bar span{padding:8px 0}
.totals p{margin:16px 0 8px;line-height:1.7}
@media(max-width:900px){.results,.summary-row{grid-template-columns:1fr}.bar{font-size:12px}.method p{margin:8px 0}.scenes button{padding:8px}}
</style>

<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue'
import { experiments, methods, scenes, type Result, type Run, type Sample } from '@/api/admin/experiments'
import { errorText } from '@/api/request'
import { formatTime } from '@/utils/format'

const props = defineProps<{result:Result; runs:Run[]; compare:boolean}>()
const run = props.result.run
const others = computed(() => props.runs.filter(r => r.status==='succeeded' && r.id!==run.id))
const ids = ref<string[]>([])
const extra = shallowRef<Result[]>([])
const error = ref(''), busy = ref(false)
let revision = 0
watch(ids, async values => {
  const key = ++revision
  busy.value=true
  error.value=''
  extra.value=[]
  try {
    const data=await Promise.all(values.map(id=>experiments.detail(id)))
    if (key===revision) extra.value=data
  } catch(e) { if (key===revision) error.value=errorText(e) }
  finally { if (key===revision) busy.value=false }
}, {deep:true})
const all = computed(()=>[props.result,...extra.value])
const common = computed(()=>run.config.scenes.filter(s=>all.value.every(r=>r.run.config.scenes.includes(s))))
const groups = computed(()=>run.config.groups.filter(g=>all.value.every(r=>r.run.config.groups.includes(g))))
const different = computed(()=>extra.value.some(({run:r})=>{
  const { name, ...a }=run.config
  const { name: ignored, ...b }=r.config
  return JSON.stringify(a)!==JSON.stringify(b)
}))
function pct(n:number, total:number) { return total ? (100*n/total).toFixed(1)+'%' : '—' }
function stats(rows:Sample[]) {
  const valid=rows.filter(s=>!s.error)
  const bad=rows.filter(s=>['file','chunk','file_trust','chunk_trust'].includes(s.scene))
  const sum=(items:Sample[],value:(s:Sample)=>number)=>items.reduce((a,s)=>a+value(s),0)
  const correct=valid.filter(s=>s.correct).length
  return {
    total:rows.length, correct, rate:pct(correct,rows.length),
    failed:rows.length-valid.length, failure:pct(rows.length-valid.length,rows.length),
    invalid:pct(sum(valid,s=>s.invalid_citations),sum(valid,s=>s.citations.length)),
    detection:pct(sum(bad,s=>s.detected_bad),sum(bad,s=>s.checked_bad)),
    mean:valid.length?Math.round(sum(valid,s=>s.elapsed_ms)/valid.length):null
  }
}
const lines=computed(()=>groups.value.flatMap(group=>all.value.map(data=>({
  group, run:data.run, ...stats(data.samples.filter(s=>s.group===group && common.value.includes(s.scene)))
}))))
const matrix=computed(()=>common.value.map(scene=>({scene,cells:groups.value.map(group=>
  stats(props.result.samples.filter(s=>s.scene===scene && s.group===group)))})))
const duration=run.finished_at ? Math.max(0,Math.round((Date.parse(run.finished_at)-Date.parse(run.created_at))/1000)) : null
</script>

<template>
  <section v-if="compare" class="admin-card">
    <h2>批次对比</h2>
    <p>以上方批次为基准，另选最多三个已完成批次。仅统计共同场景和共同方法。</p>
    <el-select v-if="others.length" v-model="ids" multiple :multiple-limit="3" placeholder="选择对比批次" aria-label="选择对比批次">
      <el-option v-for="r in others" :key="r.id" :value="r.id" :label="(r.config.name||r.id)+' · '+r.model+' · '+formatTime(r.created_at)" />
    </el-select>
    <p v-else class="notice">至少需要两个已完成批次。可以复用参数，在切换模型后重新运行。</p>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="busy">正在读取批次…</p>
    <template v-if="extra.length">
      <p v-if="different" class="notice warning">题库、场景或参数存在差异，结果不能单独归因于模型。各批次按各自实测轮数统计。</p>
      <p v-for="{run:r} in all" :key="r.id">{{r.config.name||r.id}} · {{r.model}} · {{r.config.dataset_id}} · {{r.config.repeats}} 轮 · Top K {{r.config.top_k}} · 种子 {{r.config.seed}} · 预热 {{r.config.warmup}} · 超时 {{r.config.timeout_ms||'默认'}}</p>
      <p v-if="!lines.length">没有共同场景或共同方法，无法比较。</p>
      <template v-else>
        <p>共同场景 · {{common.map(s=>scenes[s]).join('、')}}</p>
        <div class="scroll"><table>
          <thead><tr><th>方法</th><th>批次 / 模型</th><th>正确率</th><th>篡改检出率</th><th>无效引用率</th><th>失败率</th><th>平均耗时</th></tr></thead>
          <tbody><tr v-for="r in lines" :key="r.run.id+r.group">
            <td>{{methods[r.group]}}</td><td>{{r.run.config.name||r.run.id}}<br>{{r.run.model}}</td>
            <td>{{r.rate}} · {{r.correct}}/{{r.total}}</td><td>{{r.detection}}</td><td>{{r.invalid}}</td><td>{{r.failure}}</td><td>{{r.mean===null?'—':r.mean+' ms'}}</td>
          </tr></tbody>
        </table></div>
      </template>
    </template>
  </section>
  <template v-else>
    <div class="cards">
      <article v-for="r in lines" :key="r.group" class="admin-card">
        <b>{{methods[r.group]}}</b>
        <strong>{{r.rate}}</strong>
        <p>正确 {{r.correct}} / {{r.total}} · 运行失败 {{r.failed}}</p>
        <p>篡改检出率 {{r.detection}} · 无效引用率 {{r.invalid}}</p>
        <p>平均耗时 {{r.mean===null?'—':r.mean+' ms'}}</p>
      </article>
    </div>
    <section class="admin-card">
      <h2>各场景正确率</h2>
      <p>{{result.samples.length}} 条评测 · 批次耗时 {{duration===null?'—':duration+' 秒'}} · {{run.model}}</p>
      <div class="scroll"><table>
        <thead><tr><th>实验场景</th><th v-for="g in groups" :key="g">{{methods[g]}}</th></tr></thead>
        <tbody><tr v-for="row in matrix" :key="row.scene"><td>{{scenes[row.scene]}}</td>
          <td v-for="(cell,i) in row.cells" :key="i">{{cell.rate}} · {{cell.correct}}/{{cell.total}}
            <div class="track"><div :style="{width:cell.rate}"/></div>
          </td>
        </tr></tbody>
      </table></div>
    </section>
  </template>
  <p class="guide">正确率包含运行失败的样本。平均耗时不含失败记录。篡改检出率仅统计四种篡改场景中实际校验的异常候选，无效引用率按引用条数计算。无可用分母时显示「—」。</p>
</template>

<style scoped>
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:16px;margin-bottom:16px}
article{border-top:3px solid #368875}
strong{display:block;font-size:32px;margin:14px 0;color:#126958}
p{font-size:13px;line-height:1.7;color:#536a64;overflow-wrap:anywhere}
.guide{margin:16px 0}
.scroll{overflow:auto}
table{border-collapse:collapse;width:100%;text-align:left;font-size:14px;white-space:nowrap}
td,th{padding:13px 16px;border-bottom:1px solid #e1ebe7}
th{background:#f1f7f5;color:#375d55}
.track{height:6px;background:#edf1f0;border-radius:6px;margin-top:8px}
.track div{background:#238272;height:100%;border-radius:6px}
</style>

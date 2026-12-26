<script setup lang="ts">
import { methods, scenes, type Result } from '@/api/admin/experiments'
const props = defineProps<{ result: Result }>()
function saveReport(content:string, name:string, type:string) {
  const a = document.createElement('a')
  a.href = URL.createObjectURL(new Blob(['\uFEFF'+content],{type}))
  a.download = name
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 1000)
}
function exportSummary() {
  const lines = ['场景,方法,样本数,正确,错误,运行失败,拒答,平均耗时(ms)']
  for (const m of props.result.metrics) {
    lines.push([scenes[m.scene],methods[m.group],m.evaluated+m.errors,m.correct,m.evaluated-m.correct,m.errors,m.refused,m.mean_ms].join(','))
  }
  saveReport(lines.join('\r\n'),props.result.run.id+'-场景.csv','text/csv;charset=utf-8')
}
function exportReport() {
  const { run, metrics } = props.result
  const lines = ['# '+(run.config.name || run.id), '', run.model+' · '+run.id+' · '+run.config.dataset_id,
    '', '| 场景 | 方法 | 正确 / 总数 | 运行失败 | 平均耗时 (ms) |', '|---|---|---|---|---|']
  for (const m of metrics) {
    lines.push('| '+[scenes[m.scene],methods[m.group],m.correct+' / '+(m.evaluated+m.errors),m.errors,m.mean_ms??'—'].join(' | ')+' |')
  }
  lines.push('', '正确率分母包含失败样本，平均耗时仅统计成功运行的样本。')
  saveReport(lines.join('\n'),run.id+'-报告.md','text/markdown;charset=utf-8')
}
</script>
<template>
  <el-button @click="exportReport">导出分析报告</el-button>
  <el-button @click="exportSummary">导出场景 CSV</el-button>
</template>

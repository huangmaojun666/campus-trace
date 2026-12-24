<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { compareVersions, type LineChange } from '@/api/admin/documents'
import { useAsync } from '@/composables/useAsync'
import AsyncState from '@/components/common/AsyncState.vue'
const props = defineProps<{ id:string; from:number; to:number }>()
const { data, loading, error, run } = useAsync(() => compareVersions(props.id, props.from, props.to))
const size = 10, page = ref(1)
watch(() => [props.id, props.from, props.to], () => { page.value = 1; run() }, { immediate:true })
// 只在服务端返回的变更行内标出不同部分，数字与百分号作为整体，保留原文空白。
function highlight({ before, after, line }: LineChange) {
  const tokens = (text: string) => text.length > 32000 ? [text] : text.match(/\d+(?:\.\d+)?[%％]?|./gsu) || []
  const a = tokens(before), b = tokens(after)
  const limit = Math.min(a.length, b.length)
  let start = 0, end = 0
  while (start < limit && a[start] === b[start]) start++
  while (start + end < limit && a.at(-end - 1) === b.at(-end - 1)) end++
  return {
    line, kind: !before && !after ? '空行变化' : !before ? '新增' : !after ? '删除' : '修改',
    prefix: a.slice(0, start).join(''), suffix: a.slice(a.length - end).join(''),
    removed: a.slice(start, a.length - end).join(''), added: b.slice(start, b.length - end).join(''),
    before, after,
  }
}
const visible = computed(() => data.value?.slice((page.value - 1) * size, page.value * size).map(highlight))
</script>
<template>
      <AsyncState :loading="loading" :error="error" @retry="run">
        <p v-if="!data?.length" class="same" role="status">两版正文没有差异</p>
        <template v-else>
          <p class="summary" role="status">共 {{ data.length }} 处变化 · 文本按行对比，PDF 和 DOCX 按段落对比</p>
          <article v-for="(row, i) in visible" :key="i">
            <h3>第 {{ row.line }} 行 · {{ row.kind }}</h3>
            <div class="pair">
              <div>
                <strong>V{{ from }} · 基准</strong>
                <p v-if="row.before">{{ row.prefix }}<mark v-if="row.removed">{{ row.removed }}</mark>{{ row.suffix }}</p>
                <p v-else class="muted">无对应文字</p>
              </div>
              <div>
                <strong>V{{ to }} · 对照</strong>
                <p v-if="row.after">{{ row.prefix }}<mark v-if="row.added">{{ row.added }}</mark>{{ row.suffix }}</p>
                <p v-else class="muted">无对应文字</p>
              </div>
            </div>
          </article>
        </template>
      </AsyncState>
  <footer v-if="data && data.length > size">
      第 {{ page }} / {{ Math.ceil(data.length / size) }} 页
      <el-button :disabled="page === 1" @click="page--">上一页</el-button>
      <el-button :disabled="page * size >= data.length" @click="page++">下一页</el-button>
  </footer>
</template>
<style scoped>
footer{margin-top:16px;text-align:right}
.summary { font-size:13px }
.same { text-align:center; background:var(--color-background); padding:24px; border-radius:var(--radius-sm) }
article { margin-top:12px; border:1px solid var(--color-border); border-radius:var(--radius-sm); overflow:hidden }
h3 { background:var(--color-background); font-size:13px; padding:8px 14px; border-bottom:1px solid var(--color-border) }
.pair { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)) }
.pair > div { padding:12px 14px }
.pair > div + div { border-left:1px solid var(--color-border) }
strong { font-size:12px }
.pair p { white-space:pre-wrap; color:var(--color-text); margin-top:4px; line-height:1.9 }
.pair .muted { color:var(--color-muted) }
mark { background:#fce5df; color:#963629; font-weight:650; border-radius:3px }
.pair > div + div mark { color:var(--color-primary-hover); background:#d4f1e4 }
@media (max-width:600px) {
  .pair { grid-template-columns:1fr }
  .pair > div + div { border-left:0; border-top:1px solid var(--color-border) }
}
</style>

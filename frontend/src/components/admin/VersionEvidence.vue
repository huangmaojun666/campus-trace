<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ElInputNumber } from 'element-plus'
import { preview } from '@/api/admin/documents'
import { proof, verify } from '@/api/admin/verification'
import { useAsync } from '@/composables/useAsync'
import type { Version } from '@/types/api'
import { formatTime, reasonLabels } from '@/utils/format'
import { verifiedNow } from '@/utils/verification'
import AsyncState from '@/components/common/AsyncState.vue'
import ProofPath from '@/components/common/ProofPath.vue'
import HashValue from '@/components/common/HashValue.vue'
import VersionBadge from './VersionBadge.vue'

const props = defineProps<{ version: Version }>()
defineEmits<{ close: []; receipt: [hash: string] }>()
const chunk = ref(1)
const { data, loading, error, run } = useAsync(async () => {
  const item = props.version
  const [doc, check] = await Promise.all([preview(item.doc_id, item.v), verify(item)])
  if ([doc.version, check].some(r => r.doc_id !== item.doc_id || r.v !== item.v) ||
      doc.version.status !== check.status) throw new Error('正文与核验结果的版本或状态不一致，请刷新后重试。')
  return { doc, check }
})
const { data: path, loading: pending, error: fault, run: loadProof } = useAsync(async () => {
  const item = props.version, n = chunk.value
  const result = await proof(item, n)
  if (result.doc_id !== item.doc_id || result.v !== item.v || result.chunk !== n)
    throw new Error('返回的证明与所选版本或片段不一致，请重试。')
  return result
})
watch([data, chunk], ([result]) => {
  if (result?.doc.chunk_count) loadProof()
})
const checks = computed(() => data.value ? [
  ['原文件摘要', data.value.check.file_ok], ['分块 Merkle 根', data.value.check.root_ok],
  ['发布信息摘要', data.value.check.metadata_ok], ['发布方身份', data.value.check.issuer_ok],
  ['独立审核', data.value.check.approved],
] as const : [])
const proofValid = computed(() => !!path.value?.proof_ok && path.value.root === data.value?.doc.version.merkle_root)
const passed = computed(() => verifiedNow(data.value?.check) && data.value?.doc.version.sync === 'confirmed' && proofValid.value)
const reasons = computed(() => data.value?.check.reasons.map(reason => {
  if (reason === 'unapproved') return '未通过独立审核'
  if (reason === 'inactive' && data.value?.check.status === 'pending') return '版本尚未生效'
  if (reason === 'inactive' && data.value?.check.status === 'active') return '请核对知识库、机构和登记状态'
  return reasonLabels[reason] || reason
}).join('，'))
run()
</script>
<template>
  <el-drawer :model-value="true" :title="'版本核验 · V' + version.v" size="min(580px, 100vw)"
    class="source-drawer" @close="$emit('close')">
    <AsyncState :loading="loading" :error="error && '暂不可核验。' + error" @retry="run">
      <article v-if="data" class="evidence">
        <h2>{{ data.doc.version.title }}</h2>
        <div class="line">
          <div><VersionBadge :version="data.doc.version" /> · {{ data.check.ledger === 'fisco' ? 'FISCO BCOS' : '本地模拟账本' }}</div>
          <el-button size="small" @click="run">重新核验</el-button>
        </div>
        <div role="status" class="summary" :class="{ passed }">
          <strong>{{ pending ? '正在核验片段' : fault ? '暂不可核验' : passed ? '当前可引用' : '当前不可作为可信依据' }}</strong>
          <small>{{ formatTime(data.check.checked_at) }}</small>
          <p v-if="reasons">{{ reasons }}</p>
          <p v-if="data.doc.version.sync !== 'confirmed'">登记尚未确认，请联系管理员核对。</p>
        </div>
        <ul>
          <li v-for="[name, ok] in checks" :key="name" class="line">
            {{ name }}<strong :class="ok ? 'text-success' : 'text-warning'">{{ ok ? '通过' : '未通过' }}</strong>
          </li>
        </ul>
        <details>
          <summary>查看登记摘要</summary>
          <HashValue label="原文件 SHA-256" :value="data.doc.version.file_hash" />
          <HashValue label="登记 Merkle 根" :value="data.doc.version.merkle_root" />
          <HashValue label="发布信息摘要" :value="data.doc.version.meta_hash" />
        </details>
        <el-button v-if="data.check.ledger === 'fisco' && data.doc.version.sync === 'confirmed' && data.check.tx_hash"
          link type="primary" @click="$emit('receipt', data.check.tx_hash)">查看本次核验的交易回执</el-button>
        <div class="line">
          <h3>Merkle 片段证明</h3>
          <div v-if="data.doc.chunk_count">
            <ElInputNumber :model-value="chunk" :min="1" :max="data.doc.chunk_count" size="small" :precision="0"
              aria-label="片段序号" @change="n => chunk = n || 1" /> / {{ data.doc.chunk_count }} 段
          </div>
        </div>
        <p v-if="!data.doc.chunk_count">没有可核验的片段。</p>
        <template v-else>
          <blockquote>{{ data.doc.text.split('\n')[chunk - 1] }}</blockquote>
          <AsyncState :loading="pending" :error="fault" @retry="loadProof">
            <template v-if="path">
              <strong v-if="proofValid" class="text-success">第 {{ path.chunk }} 段证明通过</strong>
              <strong v-else class="text-warning">第 {{ path.chunk }} 段证明未通过</strong>

              <ProofPath :proof="path" :registered="data.doc.version.merkle_root" />
              <HashValue :value="path.leaf" label="片段叶哈希" />
              <HashValue v-for="(step, i) in path.path" :key="i" :value="step.hash"
                :label="'第 ' + (i + 1) + ' 层 · ' + (step.side === 'left' ? '左' : '右') + '兄弟节点'" />
              <HashValue :value="path.root" label="证明根" />
            </template>
          </AsyncState>
        </template>
      </article>
    </AsyncState>
  </el-drawer>
</template>
<style scoped>
.evidence { overflow-wrap:anywhere; font-size:14px; line-height:1.6 }
h2, h3 { margin:0; font-size:17px }
h3 { font-size:15px }
.line, .summary { display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:8px; margin:12px 0 }
.summary, blockquote { padding:12px 16px; border-radius:var(--radius-sm) }
.summary { color:#86521d; background:#fbf4e5 }
.summary.passed { color:var(--color-primary); background:var(--color-primary-soft) }
.summary p { width:100%; font-size:13px }
ul { list-style:none; padding:0 }
li.line { border-bottom:1px solid var(--color-border); padding:6px 0; margin:0; font-size:13px }
summary { cursor:pointer; color:var(--color-primary); font-size:13px }
details { margin-bottom:14px }
blockquote { margin:0 0 12px; background:var(--color-background); border-left:3px solid var(--color-primary) }
.evidence :deep(.hash-row .muted), .evidence :deep(.hash-text code) { font-size:12px; color:#52645c }
</style>

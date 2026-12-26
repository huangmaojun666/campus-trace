<script setup lang="ts">
import { computed, watch, ref, nextTick } from 'vue'
import { useAsync } from '@/composables/useAsync'
import { getSourceDetail, downloadSource } from '@/api/student'
import { errorText } from '@/api/request'
import { formatTime, reasonLabels } from '@/utils/format'
import { verifiedNow } from '@/utils/verification'
import { ElMessage } from 'element-plus'
import type { SourceRef } from '@/types/api'
import AsyncState from '@/components/common/AsyncState.vue'
import ProofPath from '@/components/common/ProofPath.vue'
import HashValue from '@/components/common/HashValue.vue'
import VersionBadge from '@/components/admin/VersionBadge.vue'
import TxDetail from '@/components/admin/TxDetail.vue'
import AppIcon from '@/components/common/AppIcon.vue'

const props = defineProps<{ source: SourceRef; historical?: boolean }>()
const state = useAsync(() => getSourceDetail(props.source))
const { data, loading, error, run } = state
const sourceText = ref<HTMLElement | null>(null)
watch(data, async () => { await nextTick(); sourceText.value?.querySelector('.highlight-chunk')?.scrollIntoView({ block: 'nearest' }) })
watch(() => [props.source.doc_id, props.source.v, props.source.chunk], run, { immediate: true })
const passed = computed(() => {
  const { check, preview, proof } = data.value || {}
  const version = preview?.version
  const matches = (v?: SourceRef) => v?.doc_id === props.source.doc_id && v.v === props.source.v
  return matches(check || undefined) && matches(version) && verifiedNow(check) && version?.sync === 'confirmed'
    && version.status === 'active' && (!!proof && matches(proof) && proof.chunk === (props.source.chunk || 1)
      && proof.proof_ok && proof.root === version.merkle_root)
})
const canShowText = computed(() => data.value?.preview?.version.status === 'active' && data.value.preview.version.sync === 'confirmed' && (data.value.check ? passed.value : !props.historical))
const checks = computed(() => data.value?.check ? [
  { label: '原文件摘要', ok: data.value.check.file_ok }, { label: '知识片段完整性', ok: data.value.check.root_ok },
  { label: '发布信息摘要', ok: data.value.check.metadata_ok }, { label: '发布方身份', ok: data.value.check.issuer_ok },
  { label: '审核与版本有效性', ok: data.value.check.approved && data.value.check.status === 'active' },
] : [])
async function download() { try { await downloadSource(props.source) } catch (reason) { ElMessage.error(errorText(reason)) } }
</script>
<template>
  <AsyncState :loading="loading" :error="error" @retry="run">
    <template v-if="data">
      <div v-if="historical" class="notice">这是历史引用。以下核验结果来自本次刷新，原回答不代表当前制度。</div>
      <div class="verification-hero" :class="passed ? 'passed' : 'uncertain'" role="status">
        <AppIcon :name="passed ? 'shield' : 'warning'" :size="30" />
        <div><strong>{{ passed ? (data.check?.ledger === 'local' ? '本地校验通过' : '当前核验通过') : '暂不可作为当前可信依据' }}</strong><p>{{ data.check ? '核验于 ' + formatTime(data.check.checked_at) : '暂不可核验，请恢复服务后重试。' }}</p></div>
      </div>
      <div class="evidence-title"><div><span class="eyebrow">DOCUMENT SOURCE</span><h2>{{ data.preview?.version.title || source.doc_id }}</h2></div><VersionBadge v-if="data.preview" :version="data.preview.version" /></div>
      <div class="meta-line">{{ data.preview?.version.org_name || '机构信息暂不可用' }}<span>V{{ source.v }}</span><span>第 {{ source.chunk || 1 }} 段</span><span>{{ data.check?.ledger === 'fisco' ? 'FISCO BCOS' : data.check?.ledger === 'local' ? '本地模拟' : '账本状态未知' }}</span></div>
      <div v-if="data.check?.reasons.length" class="notice warning">{{ data.check.reasons.map(r => reasonLabels[r] || r).join('；') }}</div>
      <div class="evidence-layout">
        <div>
      <section class="evidence-section"><h3><AppIcon name="file" :size="18" />原文与定位</h3>
        <template v-if="canShowText && data.preview"><p v-if="!data.check" class="notice warning">核验服务不可用。以下为有权读取的正文，当前不能确认其完整性。</p><div ref="sourceText" class="source-text"><p v-for="(line, index) in data.preview.text.split('\n')" :key="index" :class="{ 'highlight-chunk': index + 1 === (source.chunk || 1) }"><span class="line-number">{{ String(index + 1).padStart(2, '0') }}</span>{{ line }}</p></div><p class="muted small">共 {{ data.preview.chunk_count }} 段 · 来源版本 V{{ source.v }}</p><el-button size="small" @click="download">下载原文件</el-button></template>
        <p v-else class="notice">此版本正文当前不可展示。请返回问答重新查询当前生效依据。</p>
      </section>
      <section class="evidence-section"><h3><AppIcon name="shield" :size="18" />来源与版本核验</h3><ul v-if="data.check" class="check-list"><li v-for="item in checks" :key="item.label"><span>{{ item.label }}</span><strong :class="item.ok === true ? 'text-success' : 'text-warning'">{{ item.ok === true ? '通过' : item.ok === false ? '未通过' : '接口未提供' }}</strong></li></ul><p v-else class="muted">当前核验失败，未将历史校验结果作为当前结果。</p>
        <details v-if="data.preview"><summary>查看登记摘要与哈希值</summary><HashValue :value="data.preview.version.file_hash" label="登记文件 SHA-256" /><HashValue :value="data.preview.version.merkle_root" label="登记 Merkle Root" /><HashValue :value="data.preview.version.meta_hash" label="登记发布信息摘要" /></details>
      </section>
        </div>
        <div>
      <section class="evidence-section"><h3><AppIcon name="layers" :size="18" />Merkle 证明路径</h3><template v-if="data.proof"><p :class="data.proof.proof_ok ? 'text-success' : 'text-warning'">{{ data.proof.proof_ok ? '接口报告证明路径通过' : '证明路径未通过' }}</p><details :open="!data.proof.proof_ok"><summary>展开技术凭证与证明路径</summary><ProofPath :proof="data.proof" :registered="data.preview?.version.merkle_root" />
              <HashValue :value="data.proof.leaf" label="片段叶哈希" /><HashValue v-for="(step, i) in data.proof.path" :key="i" :value="step.hash" :label="`第 ${i + 1} 层 · ${step.side === 'left' ? '左' : '右'}兄弟节点`" /><HashValue :value="data.proof.root" label="证明根" /></details></template><p v-else class="muted">暂未取得证明路径。</p></section>
      <section class="evidence-section"><h3><AppIcon name="network" :size="18" />登记事件与交易</h3><div v-for="(event, index) in data.events" :key="index" class="timeline-item"><span class="timeline-dot" /><div><strong>{{ event.action }}</strong><p>{{ event.actor }} · V{{ event.v }}</p><p class="muted small">{{ formatTime(event.occurred_at) }} · {{ event.ledger === 'local' ? '本地模拟' : '联盟链' }}</p></div></div><TxDetail v-if="data.check" :ledger="data.check.ledger" :tx-hash="data.check.tx_hash || data.preview?.version.tx_hash" /><p v-else class="notice">当前账本状态未知，暂不可核对交易回执。</p></section>
        </div>
      </div>
      <div v-for="notice in data.notices" :key="notice" class="notice warning">{{ notice }}</div>
      <div class="evidence-footer"><p class="muted small">校验只说明内容与登记记录一致，不能证明制度内容或 AI 回答本身正确。</p><el-button @click="run"><AppIcon name="refresh" :size="15" />重新核验</el-button></div>
    </template>
  </AsyncState>
</template>

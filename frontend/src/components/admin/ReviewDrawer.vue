<script setup lang="ts">
import { ref } from 'vue'
import { ElButtonGroup, ElMessageBox } from 'element-plus'
import { preview, review, type Action } from '@/api/admin/documents'
import { ApiError, errorText } from '@/api/request'
import { useAsync } from '@/composables/useAsync'
import AsyncState from '@/components/common/AsyncState.vue'
import VersionBadge from './VersionBadge.vue'
import ChangeList from './ChangeList.vue'
import OriginalDownload from './OriginalDownload.vue'
import type { Version } from '@/types/api'

const props = defineProps<{ version: Version; active?:Version }>()
const emit = defineEmits<{ close: []; saved: [value: Version]; blocked: [error: ApiError] }>()
const comment = ref(''), busy = ref(false), failure = ref('')
const { data, loading, error, run } = useAsync(() => preview(props.version.doc_id, props.version.v))
run()
async function decide(action: Action) {
  if (busy.value || !comment.value.trim()) return
  busy.value = true
  try {
    if (action !== 'revoke') {
      const label = action === 'approve' ? '通过' : '驳回'
      const consequence = action === 'approve'
        ? '登记确认后，学生将使用 V'+props.version.v+'。'+(props.active ? '当前 V'+props.active.v+' 将失效。' : '')
        : '此版本将不能用于问答，现有生效状态不变。'
      const ok = await ElMessageBox.confirm('《'+props.version.title+'》V'+props.version.v+'。'+consequence,
        '确认'+label+'审核？', { confirmButtonText:'确认'+label, cancelButtonText:'返回核对', type:'warning' }).catch(() => false)
      if (!ok) return
    } else {
      const confirmed = await ElMessageBox.confirm('废止后该文档将没有生效版本，旧版不会自动恢复。', '确认废止', {
        confirmButtonText: '确认废止', cancelButtonText: '取消', type: 'warning',
      }).catch(() => false)
      if (!confirmed) return
    }
    failure.value = ''
    emit('saved', await review(props.version, action, comment.value))
  } catch (e) {
    if (e instanceof ApiError && [403, 404, 409].includes(e.status)) emit('blocked', e)
    else failure.value = errorText(e)
  } finally { busy.value = false }
}
</script>
<template>
  <el-drawer :model-value="true" :title="version.title" size="min(1140px, 100vw)" :show-close="!busy"
    :close-on-click-modal="!busy" :close-on-press-escape="!busy" @close="emit('close')">
    <AsyncState :loading="loading" :error="error" @retry="run">
      <template v-if="data">
        <div class="review-grid"><div>
        <VersionBadge :version="data.version" /> · 提交人 {{ data.version.author_id || '历史记录未提供' }}
        <div class="original"><OriginalDownload :version="data.version" /></div>
        <section v-if="active && version.status === 'pending'" class="changes">
          <h3>现行 V{{ active.v }} → 待审 V{{ version.v }}</h3>
          <ChangeList :id="version.doc_id" :from="active.v" :to="version.v" />
        </section>
        <h3>送审正文 · V{{ version.v }}</h3>
        <p class="text">{{ data.text }}</p>
        </div><aside>
        <h3>{{version.status==='active'?'废止核对':'独立审核'}}</h3>
        <p>{{data.version.org_name}} · V{{data.version.v}} · {{data.chunk_count}} 个片段</p>
        <p>{{data.version.sync==='confirmed'?'登记已确认':'登记未确认'}}</p>
        <p v-if="version.status==='active'" class="notice warning">废止后学生将无法再引用该制度，旧版本不会自动恢复。</p>
        <p v-else class="notice">通过后将启用 V{{version.v}}。{{active?'现行 V'+active.v+' 将被替换。':'这是首个待生效版本。'}}</p>
        <p v-if="data.version.status !== version.status || data.version.sync !== 'confirmed' || data.version.author_id !== version.author_id" role="alert">版本信息已变化，请关闭并刷新列表。</p>
        <template v-else-if="data.text.trim()">
          <div class="review-actions">
          <el-input v-model="comment" type="textarea" :rows="5" maxlength="2000" :disabled="busy" aria-label="审核意见" placeholder="填写审核意见或废止理由（必填）" />
          <p v-if="failure" role="alert">{{ failure }}</p>
          <el-button-group>
            <el-button v-if="version.status === 'active'" :disabled="busy || !comment.trim()" type="danger" @click="decide('revoke')">废止</el-button>
            <template v-else>
              <el-button :disabled="busy || !comment.trim()" type="primary" @click="decide('approve')">通过</el-button>
              <el-button :disabled="busy || !comment.trim()" @click="decide('reject')">驳回</el-button>
            </template>
          </el-button-group>
          </div>
        </template>
        <p v-else>无可审核正文。</p>
        </aside></div>
      </template>
    </AsyncState>
  </el-drawer>
</template>
<style scoped>
h3 {font-size:16px;margin:18px 0 8px;color:#15493e}
.changes{margin:16px 0;line-height:1.7;overflow-wrap:anywhere}
.text { background:#f5f8f6;padding:16px;border-radius:8px;margin-bottom:16px;white-space:pre-wrap; overflow-wrap:anywhere; line-height:1.9 }
.original { margin-top:12px }
.review-grid{display:grid;grid-template-columns:minmax(0,1fr) 310px;gap:22px;align-items:start}
.review-grid aside{position:sticky;top:0;background:#f4f8f6;padding:16px;border-radius:14px;line-height:1.75}
.review-actions{display:grid;gap:12px;margin-top:16px}
@media(max-width:840px){.review-grid{grid-template-columns:1fr}.review-grid aside{position:static}}
.el-button-group{flex:none}
@media(max-width:600px){.review-actions{display:grid;gap:8px}}
@media(max-height:480px){.review-actions{position:static}}
</style>

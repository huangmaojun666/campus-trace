<script setup lang="ts">
import { useRoute } from 'vue-router'
import { useLiveRefresh } from '@/composables/useLiveRefresh'
import { ref } from 'vue'
import { ElTimeline, ElTimelineItem } from 'element-plus'
import { versions } from '@/api/admin/documents'
import { events } from '@/api/admin/verification'
import type { Version } from '@/types/api'
import { useAsync } from '@/composables/useAsync'
import { formatTime } from '@/utils/format'
import AsyncState from '@/components/common/AsyncState.vue'
import VersionBadge from '@/components/admin/VersionBadge.vue'
import TxDetail from '@/components/admin/TxDetail.vue'
import VersionEvidence from '@/components/admin/VersionEvidence.vue'
import OriginalDownload from '@/components/admin/OriginalDownload.vue'
import VersionDiff from '@/components/admin/VersionDiff.vue'

const route = useRoute()
const props = defineProps<{ id: string }>()
const { data, loading, error, run, refresh: updateVersions } = useAsync(async () => (await versions(props.id)).sort((a, b) => b.v - a.v))
const { data: history, loading: waiting, error: fault, run: loadEvents, refresh:updateEvents } = useAsync(() => events(props.id))
const selected = ref<Version>()
const comparing = ref(false)
const tx = ref('')
function refresh() {
  run()
  loadEvents()
}
refresh()
useLiveRefresh(() => {
  if (!loading.value && !waiting.value && !comparing.value && !selected.value && !tx.value) {
    void updateVersions()
    void updateEvents()
  }
})
</script>
<template>
  <header class="admin-head">
    <h1>版本历史</h1>
    <div><RouterLink v-if="route.query.from==='reviews'" :to="{path:'/admin/reviews',query:{status:route.query.status}}">返回文档审核</RouterLink><RouterLink v-else to="/admin/documents">返回文档管理</RouterLink>
      <el-button :loading="loading || waiting" @click="refresh">刷新记录</el-button>
    </div>
  </header>
  <div class="columns">
    <section class="admin-card">
      <AsyncState :loading="loading" :error="error" :empty="!data?.length" @retry="run">
        <div class="title">
          <h2>{{ data?.[0]?.title }}</h2>
          <el-button v-if="data && data.length > 1" type="primary" @click="comparing = true">版本对比</el-button>
          <small v-else>有两个版本后可对比正文</small>
        </div>
        <el-timeline>
          <el-timeline-item v-for="item in data" :key="item.v" :timestamp="formatTime(item.created_at)" placement="top">
            <VersionBadge :version="item" />
            <p>{{ item.org_name }} · 提交人 {{ item.author_id || '未记录' }}</p>
            <p v-if="item.reviewer_id">审核人 {{ item.reviewer_id }} · {{ formatTime(item.reviewed_at) }}</p>
            <p v-if="item.comment">{{ item.comment }}</p>
            <div class="actions">
              <el-button type="primary" plain size="small" @click="selected = item">核验 V{{ item.v }}</el-button>
              <OriginalDownload :version="item" />
              <el-button v-if="item.sync === 'confirmed' && item.tx_hash" link type="primary"
                @click="tx = item.tx_hash">查看交易回执</el-button>
            </div>
          </el-timeline-item>
        </el-timeline>
      </AsyncState>
    </section>
    <section class="admin-card" aria-label="版本事件">
      <h2>版本事件</h2>
      <AsyncState :loading="waiting" :error="fault" :empty="!history?.length" empty-title="暂无事件记录"
        empty-text="早期版本可能未记录操作时间。" @retry="loadEvents">
        <ol>
          <li v-for="(event, i) in history" :key="i">
            <strong>V{{ event.v }} · {{ event.action }}</strong>
            <span>{{ event.ledger === 'local' ? '本地模拟' : '联盟链' }}</span>
            <p>{{ event.actor }}<time :datetime="event.occurred_at">{{ formatTime(event.occurred_at) }}</time></p>
            <el-button v-if="event.ledger === 'fisco' && event.tx_hash" link type="primary" @click="tx = event.tx_hash">
              查看交易回执 <template v-if="event.block_number != null"> · 区块 #{{ event.block_number }}</template>
            </el-button>
          </li>
        </ol>
      </AsyncState>
    </section>
  </div>
  <VersionDiff v-if="comparing && data && data.length > 1" :versions="data" @close="comparing = false" />
  <VersionEvidence v-if="selected" :version="selected" @close="selected = undefined" @receipt="tx = $event" />
  <el-dialog :model-value="!!tx" title="交易回执" width="min(620px, 94vw)" @close="tx = ''">
    <TxDetail v-if="tx" ledger="fisco" :tx-hash="tx" />
  </el-dialog>
</template>
<style scoped>
header a { margin-right:16px }
.title, .actions { display:flex; flex-wrap:wrap; align-items:center; gap:12px }
.title { justify-content:space-between }
.title small { color:#52645c }
.columns { display:grid; grid-template-columns:1.25fr 1fr; gap:18px; align-items:start }
.el-timeline { margin-top:24px; padding-left:6px }
.admin-card { overflow-wrap:anywhere }
p { line-height:1.6; margin:7px 0; color:#52645c; font-size:13px }
ol { margin:8px 0 0; padding:0; list-style:none }
li { padding-top:16px }
li + li { margin-top:12px; border-top:1px solid var(--color-border) }
li span { font-size:12px; color:var(--color-primary); margin-left:12px }
time { display:block; font-size:12px; margin-top:4px }
@media(max-width:980px) { .columns { grid-template-columns:minmax(0,1fr) } }
</style>

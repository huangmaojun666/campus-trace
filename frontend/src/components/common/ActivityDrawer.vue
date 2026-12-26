<script setup lang="ts">
import { ref } from 'vue'
import { Bell } from 'lucide-vue-next'
import { request } from '@/api/request'
import { useAsync } from '@/composables/useAsync'
import type { Document, Page, Role } from '@/types/api'
import AsyncState from './AsyncState.vue'
import StatusPill from './StatusPill.vue'

const props = defineProps<{role:Role}>()
const open = ref(false)
const titles = {admin:'近期文档动态', student:'近期生效制度', publisher:'本机构发布动态', reviewer:'本机构待审任务'}
const {data,error,loading,run} = useAsync(() => request<Page<Document>>('/documents', {
  query:{page:1,size:8,summary:props.role!=='student',status:props.role==='reviewer'?'pending':props.role==='student'?'active':undefined}
}))
function target(doc:Document) {
  if (props.role==='student') return {path:'/library',query:{document:doc.id}}
  return {path:'/admin/versions/'+encodeURIComponent(doc.id)}
}
</script>
<template>
  <button class="text-link small activity" @click="open=true;run()"><Bell :size="14"/>动态</button>
  <el-drawer v-model="open" append-to-body :title="titles[role]" size="min(420px,100vw)">
    <AsyncState :loading="loading" :error="error" :empty="!data?.items.length" empty-title="暂无相关记录" empty-text="有新记录时可在这里查看。" @retry="run">
      <p class="muted small">按文档提交时间排序 · 最近 {{data?.items.length}} 份</p>
      <RouterLink v-for="doc in data?.items" :key="doc.id" :to="target(doc)" class="activity-row" @click="open=false">
        <strong>{{doc.title}}</strong>
        <span v-if="role==='student'">V{{doc.active_v}} · 查看现行原文 →</span>
        <template v-for="v in doc.summary" :key="v.v">
          <span v-if="role==='reviewer'?v.status==='pending':v.v===doc.latest_v">
            V{{v.v}} · <StatusPill :status="v.status" :sync="v.sync"/>
          </span>
        </template>
      </RouterLink>
    </AsyncState>
    <RouterLink v-if="role==='reviewer'" class="text-link" to="/admin/reviews?status=pending" @click="open=false">前往审核工作台 →</RouterLink>
  </el-drawer>
</template>
<style scoped>
.activity{display:inline-flex;gap:4px;align-items:center}
.activity-row{display:grid;gap:9px;padding:18px 0;border-bottom:1px solid var(--color-border);overflow-wrap:anywhere;line-height:1.5}
.activity-row span{font-size:13px;color:#246c5b}
</style>

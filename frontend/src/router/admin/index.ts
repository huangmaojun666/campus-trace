import type { RouteRecordRaw } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { landing } from '../access'

export const adminRoutes: RouteRecordRaw[] = [
  { path: '', component: () => import('@/views/admin/AdminLayout.vue'), beforeEnter: () => landing(useAuthStore().user?.role) },
  { path: 'overview', component: () => import('@/views/admin/OverviewView.vue'), meta: { title: '管理概览', roles: ['admin'] } },
  { path: 'chain', component: () => import('@/views/admin/ChainView.vue'), meta: { title: '链浏览器', roles: ['publisher','reviewer','admin'] } },
  { path: 'nodes', component: () => import('@/views/admin/NodesView.vue'), meta: { title: '节点状态', roles: ['admin'] } },
  { path: 'experiments', component: () => import('@/views/admin/ExperimentsView.vue'), meta: { title: '实验对比', roles: ['admin'] } },
  { path: 'users', component: () => import('@/views/admin/UsersView.vue'), meta: { title: '账号与机构', roles: ['admin'] } },
  { path: 'audit-logs', component: () => import('@/views/admin/AuditView.vue'), meta: { title: '审计日志', roles: ['admin'] } },
  { path: 'kb', component: () => import('@/views/admin/KnowledgeBasesView.vue'), meta: { title: '知识库管理', roles: ['publisher','admin'] } },
  { path: 'documents', component: () => import('@/views/admin/DocumentsView.vue'), meta: { title: '文档管理', roles: ['publisher','reviewer','admin'] } },
  { path: 'reviews', component: () => import('@/views/admin/DocumentsView.vue'), props: { reviewing: true }, meta: { title: '文档审核', roles: ['reviewer'] } },
  { path: 'versions/:id', component: () => import('@/views/admin/VersionsView.vue'), props: true, meta: { title: '版本历史', roles: ['publisher','reviewer','admin'] } },
]

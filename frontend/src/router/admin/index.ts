import type { RouteRecordRaw } from 'vue-router'
// 7 号在本目录维护子路由。共享入口已挂载 /admin，子路径不要再次写 /admin。
const placeholder = () => import('@/views/admin/IntegrationView.vue')
export const adminRoutes: RouteRecordRaw[] = [
  { path: '', redirect: () => '/admin/documents' },
  { path: 'overview', component: placeholder, meta: { title: '管理概览', roles: ['admin'] } },
  { path: 'documents', component: placeholder, meta: { title: '文档管理' } },
]

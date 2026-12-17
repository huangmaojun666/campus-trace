import { createRouter, createWebHashHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { landing } from './access'
import { adminRoutes } from './admin'
import type { Role } from '@/types/api'
declare module 'vue-router' { interface RouteMeta { title?: string; public?: boolean; roles?: Role[] } }

export const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/login', component: () => import('@/views/student/LoginView.vue'), meta: { public: true, title: '登录' } },
    { path: '/', component: () => import('@/layouts/StudentLayout.vue'), children: [
      { path: '', redirect: '/ask' },
      { path: 'ask', component: () => import('@/views/student/AskView.vue'), meta: { title: '智能问答' } },
      { path: 'chats', component: () => import('@/views/student/ChatsView.vue'), meta: { title: '历史会话' } },
      { path: 'library', component: () => import('@/views/student/LibraryView.vue'), meta: { title: '知识库浏览' } },
      { path: 'sources/:id/:v', component: () => import('@/views/student/SourceView.vue'), meta: { title: '来源详情' } },
      { path: 'forbidden', component: () => import('@/views/MessageView.vue'), props: { kind: 'forbidden' }, meta: { title: '无访问权限' } },
    ] },
    { path: '/admin', component: () => import('@/views/admin/AdminLayout.vue'), meta: { roles: ['admin','publisher','reviewer'], title: '管理工作台' }, children: adminRoutes },
    { path: '/:pathMatch(.*)*', component: () => import('@/views/MessageView.vue'), props: { kind: 'missing' }, meta: { title: '页面不存在' } },
  ],
})
router.beforeEach(async to => {
  const auth = useAuthStore()
  if (to.meta.public) return true
  try { await auth.restore() } catch { return { path: '/login', query: { redirect: to.fullPath, service: 'unavailable' } } }
  if (!auth.isAuthenticated) return { path: '/login', query: { redirect: to.fullPath } }
  if (to.meta.roles && !auth.hasRole(to.meta.roles)) return '/forbidden'
})
router.afterEach((to, from, failure) => {
  if (failure) return
  document.title = `${to.meta.title || '知源'} · 校园可信知识库`
  if (to.path === '/ask' && from.path.startsWith('/admin/')) {
    sessionStorage.setItem('zhiyuan.preview.from', from.fullPath)
  } else if (to.path === '/login' || to.path.startsWith('/admin/')) {
    sessionStorage.removeItem('zhiyuan.preview.from')
  }
})

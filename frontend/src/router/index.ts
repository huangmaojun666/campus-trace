import AdminLayout from '@/views/admin/AdminLayout.vue'
import AskView from '@/views/student/AskView.vue'
import StudentLayout from '@/layouts/StudentLayout.vue'
import LoginView from '@/views/student/LoginView.vue'
import { ElMessage } from 'element-plus'
import { createRouter, createWebHashHistory } from 'vue-router'
import { useAuthStore } from '@/stores/auth'
import { landing, safeRedirect } from './access'
import { token } from '@/api/request'
import { adminRoutes } from './admin'
import type { Role } from '@/types/api'
declare module 'vue-router' { interface RouteMeta { title?: string; public?: boolean; roles?: Role[] } }

export const router = createRouter({
  history: createWebHashHistory(),
  scrollBehavior: () => ({ top: 0 }),
  routes: [
    { path: '/login', component: LoginView, meta: { public: true, title: '登录' } },
    { path: '/', component: StudentLayout, children: [
      { path: '', redirect: '/ask' },
      { path: 'ask', component: AskView, meta: { title: '智能问答' } },
      { path: 'chats', component: () => import('@/views/student/ChatsView.vue'), meta: { title: '历史会话' } },
      { path: 'library', component: () => import('@/views/student/LibraryView.vue'), meta: { title: '知识库浏览' } },
      { path: 'sources/:id/:v', component: () => import('@/views/student/SourceView.vue'), meta: { title: '来源详情' } },
      { path: 'forbidden', component: () => import('@/views/MessageView.vue'), props: { kind: 'forbidden' }, meta: { title: '无访问权限' } },
    ] },
    { path: '/admin', component: AdminLayout, meta: { roles: ['admin','publisher','reviewer'], title: '管理工作台' }, children: adminRoutes },
    { path: '/:pathMatch(.*)*', component: () => import('@/views/MessageView.vue'), props: { kind: 'missing' }, meta: { title: '页面不存在' } },
  ],
})
// A tab opened before deployment may still reference an old lazy route.
const retryKey = 'zhiyuan.routeRetry'
router.onError((error, to) => {
  if (!/dynamically imported module|loading chunk|module script|preload css/i.test(String(error))) return
  const url = new URL(window.location.href)
  url.hash = to.fullPath
  if (navigator.onLine && sessionStorage.getItem(retryKey) !== to.fullPath) {
    sessionStorage.setItem(retryKey, to.fullPath)
    window.history.replaceState(null, '', url)
    window.location.reload()
    return
  }
  ElMessage.error('工作台资源加载失败，请检查服务连接并刷新页面。')
})
router.beforeEach(async to => {
  const auth = useAuthStore()
  if (to.meta.public) {
    // A previous build may have completed authentication before its layout failed.
    if (to.path === '/login' && !to.query.expired && !to.query.service && token()) {
      try { await auth.restore() } catch { return true }
      if (auth.user) return safeRedirect(to.query.redirect, landing(auth.user.role))
    }
    return true
  }
  const fromHome = to.redirectedFrom?.fullPath === '/' && to.path === '/ask'
  const redirect = fromHome ? undefined : to.fullPath
  try { await auth.restore() } catch { return { path: '/login', query: { redirect, service: 'unavailable' } } }
  if (!auth.isAuthenticated) return { path: '/login', query: { redirect } }
  if (fromHome && auth.user?.role !== 'student') return landing(auth.user?.role)
  if (to.meta.roles && !auth.hasRole(to.meta.roles)) return '/forbidden'
})
router.afterEach((to, from, failure) => {
  if (failure) return
  sessionStorage.removeItem(retryKey)
  document.title = `${to.meta.title || '知源'} · 校园可信知识库`
  if (to.path === '/ask' && from.path.startsWith('/admin/')) {
    sessionStorage.setItem('zhiyuan.preview.from', from.fullPath)
  } else if (to.path === '/login' || to.path.startsWith('/admin/')) {
    sessionStorage.removeItem('zhiyuan.preview.from')
  }
})

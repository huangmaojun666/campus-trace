import type { Role } from '@/types/api'
export function landing(role?: Role) { return role === 'student' ? '/ask' : role === 'admin' ? '/admin/overview' : role === 'reviewer' ? '/admin/reviews' : '/admin/documents' }
export function safeRedirect(value: unknown, fallback: string) {
  return typeof value === 'string' && /^\/(?!\/)/.test(value) && !/[\\\r\n]/.test(value) && !value.startsWith('/login') ? value : fallback
}

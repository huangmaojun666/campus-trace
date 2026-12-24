import { request } from './request'
import { allPages } from './student'
import type { Chat, Turn } from '@/types/api'

export const historyLocation = '服务器会话'
export function listChats(q = '') {
  return allPages<Chat>('/chats', { q })
}
export function createChat(title: string, kb_ids: string[]) {
  return request<Chat>('/chats', { method: 'POST', body: { title, kb_ids } })
}
export function getTurns(id: string) {
  return allPages<Turn>(`/chats/${encodeURIComponent(id)}/turns`)
}
export function deleteChat(id: string) {
  return request(`/chats/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

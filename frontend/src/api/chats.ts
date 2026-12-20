import { isLegacy, isMock } from '@/config'
import { request } from './request'
import { allPages } from './student'
import type { Answer, Chat, Turn } from '@/types/api'

export const historyLocation = isLegacy ? '本机历史 · 仅保存在此浏览器，未同步服务器' : '服务器会话'
type LocalChat = Chat & { turns: Turn[] }
function key(userId: string) { return `zhiyuan.chats.${isMock ? 'mock' : 'real'}.${userId}` }
function read(userId: string): LocalChat[] {
  try {
    const raw = JSON.parse(localStorage.getItem(key(userId)) || '[]')
    if (!Array.isArray(raw)) throw new Error()
    return raw
  } catch { throw new Error('本机历史损坏或浏览器禁止存储，请检查浏览器设置') }
}
function save(userId: string, value: LocalChat[]) {
  try { localStorage.setItem(key(userId), JSON.stringify(value)) }
  catch { throw new Error('本机历史保存失败，浏览器空间不足或存储被禁用') }
}
export async function listChats(userId: string, q = ''): Promise<Chat[]> {
  return isLegacy ? read(userId).filter(c => c.title.includes(q)) : allPages<Chat>('/chats', { q })
}
export async function createChat(userId: string, title: string, kb_ids: string[], signal?: AbortSignal): Promise<Chat> {
  if (!isLegacy) return request<Chat>('/chats', { method: 'POST', body: { title, kb_ids }, signal })
  const chat: LocalChat = { id: crypto.randomUUID(), title, kb_ids, updated_at: new Date().toISOString(), turns: [] }
  save(userId, [chat, ...read(userId)])
  return chat
}
export async function getTurns(userId: string, id: string): Promise<Turn[]> {
  if (!isLegacy) return allPages<Turn>(`/chats/${encodeURIComponent(id)}/turns`)
  const chat = read(userId).find(c => c.id === id)
  if (!chat) throw new Error('会话不存在或已删除')
  return chat.turns
}
export async function deleteChat(userId: string, id: string) {
  if (!isLegacy) await request(`/chats/${encodeURIComponent(id)}`, { method: 'DELETE' })
  else save(userId, read(userId).filter(c => c.id !== id))
}
export function appendLocalTurn(userId: string, id: string, question: string, result: Answer) {
  if (!isLegacy) return
  const chats = read(userId)
  const chat = chats.find(c => c.id === id)
  if (!chat) throw new Error('会话已被删除，回答未保存')
  chat.turns.push({ question, result, created_at: new Date().toISOString() }); chat.updated_at = new Date().toISOString()
  save(userId, chats)
}

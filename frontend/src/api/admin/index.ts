import { request } from '@/api/request'
import type { User, Page, Role } from '@/types/api'

export interface Org { id: string; name: string; enabled: boolean }
export interface Audit {
  id: string; actor_id: string; action: string; target: string
  result: string; request_id: string; created_at: string
}
export interface Stats {
  documents: number; chunks: number; questions: number; checks: number; verified: number; blocked: number
  by_org: { org_name: string; count: number }[]
  daily: { date: string; questions: number; blocked: number; documents: number }[]
}
interface ChainNode { id: string; org_name: string; height: number; online: boolean }
interface Tx { hash: string; block_number: number; contract: string; actor: string; success: boolean; events: unknown[] }
type UserFields = Pick<User, 'display_name' | 'role' | 'org_id'>
export const dashboard = (days: number) => request<Stats>('/dashboard', { query: { days } })
export const nodes = () => request<Page<ChainNode>>('/chain/nodes', { query: { size: 5 } })
export const transaction = (hash: string) => request<Tx>('/chain/transactions/' + encodeURIComponent(hash))
export const users = (query: { page: number; size: number; q?: string; role?: Role; org_id?: string }) =>
  request<Page<User>>('/users', { query })
export const logs = (query: { page: number; size: number; actor_id: string; target: string; since?: string; until?: string }) =>
  request<Page<Audit>>('/audit-logs', { query })
export const createUser = (body: UserFields & { username: string; password: string }) =>
  request<User>('/users', { method: 'POST', body })
export const editUser = (id: string, body: Partial<UserFields & { enabled: boolean }>) =>
  request<User>('/users/' + encodeURIComponent(id), { method: 'PATCH', body })
export const createOrg = (name: string) => request<Org>('/orgs', { method: 'POST', body: { name } })
export const editOrg = (id: string, body: Partial<Pick<Org, 'name' | 'enabled'>>) =>
  request<Org>('/orgs/' + encodeURIComponent(id), { method: 'PATCH', body })

// 机构同时用于账号筛选和绑定，不能只取第一页。
export async function organizations() {
  const result: Org[] = []
  for (let page = 1; ; page++) {
    const { items, total } = await request<Page<Org>>('/orgs', { query: { page, size: 100 } })
    result.push(...items)
    if (!items.length || result.length >= total) return result
  }
}

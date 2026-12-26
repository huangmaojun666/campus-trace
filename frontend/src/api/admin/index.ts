import { ApiError, request } from '@/api/request'
import type { User, Page, Role, Ledger, Tx } from '@/types/api'

export interface Org { id: string; name: string; enabled: boolean }
export interface Audit {
  final_result?: string; document_title?: string; block_number?: number
  id: string; actor_id: string; action: string; target: string
  result: string; request_id: string; created_at: string
}
export interface Stats {
  timezone?: string
  diagnostics?: {outcome:string;failure:string|null;n:number;avg_ms:number|null;latest:string}[]
  quality?: { timed?:number; retrieval_ms?:number; verification_ms?:number; response_ms?:number; answered:number; refused:number; failed:number; cancelled:number; fallback:number; model_errors:number
    verification_errors:number; avg_ms:number; p95_ms:number; sync_failed:number; processing:number }
  documents: number; chunks: number; questions: number; checks: number; verified: number; blocked: number
  by_org: { org_name: string; count: number }[]
  daily: { date: string; questions: number; blocked: number; documents: number }[]
}
export interface ChainNode { id: string; org_name: string; height: number; online: boolean; peers: string[] }
interface Network {
  ledger: Ledger; chain_id: string; group_id: string; height: number
  contract: string; nodes_online: number; tx_count: number
}
interface Block { business?: {doc_id:string;title:string;org:string;v:number;action:string;tx_hash:string}[]; number: number; hash: string; timestamp: string; tx_hashes: string[] }
export async function network() {
  try { return await request<Network>('/chain/overview') }
  catch (error) {
    if (error instanceof ApiError && error.code === 'CHAIN_DISABLED') {
      throw new ApiError(error.status, error.code, '本地模式未启用真实链，无法查询区块和交易回执', error.request_id)
    }
    throw error
  }
}
export const blocks = (page: number, size: number, number?: number) =>
  request<Page<Block>>('/chain/blocks', { query: { page, size, number } })
export type UserFields = Pick<User, 'display_name' | 'role' | 'org_id' | 'account'>
export const dashboard = (days: number) => request<Stats>('/dashboard', { query: { days } })
export const nodes = (page = 1, size = 5) => request<Page<ChainNode>>('/chain/nodes', { query: { page, size } })
export async function transaction(hash: string) {
  const tx = await request<Tx>('/chain/transactions/' + encodeURIComponent(hash))
  // 换版回执可包含多条事件，均须归属本次查询的交易和区块。
  const expected = hash.toLowerCase()
  if (tx && (tx.hash.toLowerCase() !== expected || tx.events.some(event =>
    (event.tx_hash != null && event.tx_hash.toLowerCase() !== expected) ||
    (event.block_number != null && event.block_number !== tx.block_number)))) {
    throw new Error('回执与查询的交易或区块不一致，暂不可核验。')
  }
  return tx
}
export const users = (query: { page: number; size: number; q?: string; bound?:boolean; role?: Role; org_id?: string }) =>
  request<Page<User>>('/users', { query })
export const logs = (query: { page: number; size: number; actor_id: string; result?:string; action?: string; target: string; since?: string; until?: string }) =>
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

import { request } from '@/api/request'
import type { KB, Page } from '@/types/api'

const path = '/knowledge-bases'
const detail = (id: string) => path + '/' + encodeURIComponent(id)
export const bases = (query: { page: number; size: number; q: string; category: string; org_id: string; enabled?: boolean }) =>
  request<Page<KB>>(path, { query: {...query, stats:true} })
export const getBase = (id: string) => request<KB>(detail(id))
export const createBase = (body: Pick<KB, 'name' | 'category' | 'org_id'>) =>
  request<KB>(path, { method: 'POST', body })
export const editBase = (id: string, body: Partial<Pick<KB, 'name' | 'category' | 'enabled'>>) =>
  request<KB>(detail(id), { method: 'PATCH', body })
export const deleteBase = (id: string) => request<{ ok: boolean }>(detail(id), { method: 'DELETE' })

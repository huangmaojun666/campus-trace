import { request } from '@/api/request'
import { allPages } from '@/api/student'
import type { ChainEvent, Check, Proof, Version } from '@/types/api'

const documentPath = (id: string) => '/documents/' + encodeURIComponent(id)
const versionPath = (item: Version) => documentPath(item.doc_id) + '/versions/' + item.v

export const events = (id: string) => allPages<ChainEvent>(documentPath(id) + '/events')
export const verify = (item: Version) => request<Check>(versionPath(item) + '/verification')
export const proof = (item: Version, chunk: number) =>
  request<Proof>(versionPath(item) + '/chunks/' + chunk + '/proof')

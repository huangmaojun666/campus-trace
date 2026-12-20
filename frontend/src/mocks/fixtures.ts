import type { Source, Preview, Check, KB, Chat, Turn } from '@/types/api'
export type Scenario = 'normal' | 'revised' | 'refused' | 'unavailable' | 'empty' | 'error' | 'processing' | 'stream-error'
export const scenarioOptions: { value: Scenario; label: string }[] = [
  { value: 'normal', label: '正常 · V1 生效' }, { value: 'revised', label: '换版 · V2 生效' },
  { value: 'refused', label: '无依据 · 拒答' }, { value: 'unavailable', label: '断链 · 暂不可核验' },
  { value: 'empty', label: '空数据' }, { value: 'error', label: '服务失败' }, { value: 'processing', label: '待确认' },
]
export function scenario(): Scenario { return (sessionStorage.getItem('zhiyuan.mock.scenario') || 'normal') as Scenario }
export const hashes = { file: 'a1'.repeat(32), root: 'b2'.repeat(32), meta: 'c3'.repeat(32), leaf: 'd4'.repeat(32) }
export const kbs: KB[] = [
  { id: 'kb-student', name: '学生事务', category: '学生服务', org_id: 'student-office', enabled: true, document_count: 1 },
  { id: 'kb-academic', name: '教学管理', category: '教务制度', org_id: 'academic', enabled: true, document_count: 1 },
  { id: 'kb-campus', name: '校园服务', category: '校园生活', org_id: 'cs', enabled: true, document_count: 1 },
]
export function activeVersion() { return scenario() === 'revised' ? 2 : 1 }
export function preview(id: string, v: number): Preview {
  const scholarship = id === 'd1'
  const text = scholarship ? `校级奖学金申请条件包括学年成绩排名位于专业前 ${v === 2 ? '8' : '10'}%，且本学年无纪律处分。\n奖学金申请材料包括申请表和成绩单，由学院初审后提交学生处。` : id === 'd2' ? '学生请假超过 3 天，须经所在学院审批。\n请提前在教务系统填写请假申请。' : '实验室开放时间为工作日 8:30 至 17:30，进入实验室需携带校园卡。'
  return { text, chunk_count: text.split('\n').length, version: {
    doc_id: id, v, title: scholarship ? '校级奖学金评审办法' : id === 'd2' ? '本科生请假规定' : '实验室开放管理办法',
    kb_id: scholarship ? 'kb-student' : id === 'd2' ? 'kb-academic' : 'kb-campus', org_id: scholarship ? 'student-office' : id === 'd2' ? 'academic' : 'cs', org_name: scholarship ? '学生处' : id === 'd2' ? '教务处' : '计算机学院',
    author_id: 'mock-publisher', reviewer_id: 'mock-reviewer', status: scholarship && v !== activeVersion() ? v === 2 ? 'pending' : 'expired' : 'active', sync: scenario() === 'processing' ? 'processing' : 'confirmed',
    file_hash: hashes.file, merkle_root: hashes.root, meta_hash: hashes.meta,
    created_at: v === 1 ? '2026-12-01T01:00:00Z' : '2026-12-10T02:00:00Z', reviewed_at: '2026-12-01T03:00:00Z',
  } }
}
export function source(id = 'd1', v = activeVersion()): Source {
  const p = preview(id, v)
  return { doc_id: id, v, chunk: 1, title: p.version.title, org_name: p.version.org_name, text: p.text.split('\n')[0], score: 0.87, verified: true, ledger: 'local' }
}
export function check(id: string, v: number): Check {
  const p = preview(id, v)
  const eligible = p.version.status === 'active' && p.version.sync === 'confirmed'
  return { doc_id: id, v, ledger: 'local', status: p.version.status, eligible, file_ok: true, root_ok: true, metadata_ok: true, issuer_ok: true, approved: p.version.status !== 'pending', checked_at: new Date().toISOString(), reasons: eligible ? [] : ['inactive'] }
}
export const seedChat: Chat = { id: 'chat-history', title: '奖学金申请与材料', kb_ids: ['kb-student'], updated_at: '2026-12-12T08:30:00Z' }
export const seedTurns: Turn[] = [{ question: '奖学金申请条件是什么？', created_at: seedChat.updated_at, result: { answer_id: 'a-history', mode: 'extract', answer: '历史摘录：申请条件为专业前 10%，且本学年无纪律处分。[1]', sources: [source('d1', 1)], elapsed_ms: 420 } }]

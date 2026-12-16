export type Role = 'student' | 'publisher' | 'reviewer' | 'admin'
export type Status = 'pending' | 'active' | 'expired' | 'rejected' | 'revoked'
export type Ledger = 'local' | 'fisco'
export interface Page<T> { items: T[]; page: number; size: number; total: number }
export interface LoginInput { username: string; password: string }
export type RegisterInput = LoginInput
export interface User { id: string; username: string; display_name: string; role: Role; org_id: string; enabled: boolean; account?: string }
export interface Session { access_token: string; token_type: string; expires_in: number; user: User }
export interface KB { id: string; name: string; category: string; org_id: string; enabled: boolean; document_count: number }
export interface Document { id: string; kb_id: string; title: string; org_id: string; latest_v: number; active_v?: number }
export interface Version {
  doc_id: string; v: number; title: string; kb_id: string; org_id: string; org_name: string;
  author_id: string; status: Status; sync: 'confirmed' | 'processing' | 'failed';
  file_hash: string; merkle_root: string; meta_hash: string; created_at: string;
  reviewer_id?: string; reviewed_at?: string; comment?: string; tx_hash?: string
}
export interface Preview { version: Version; text: string; chunk_count: number }
export interface Source { doc_id: string; v: number; chunk: number; title: string; org_name: string; text: string; score: number; verified: boolean; ledger: Ledger; tx_hash?: string }
export interface Answer { answer_id: string; mode: 'extract' | 'generated' | 'refused'; answer: string; sources: Source[]; elapsed_ms: number }
export interface Chat { id: string; title: string; kb_ids: string[]; updated_at: string }
export interface Turn { question: string; result: Answer; created_at: string }
export interface Check {
  doc_id: string; v: number; ledger: Ledger; status: Status; eligible: boolean;
  file_ok: boolean; root_ok: boolean; metadata_ok: boolean; issuer_ok: boolean;
  approved: boolean; checked_at: string; reasons: string[]; tx_hash?: string
}
export interface Proof { doc_id: string; v: number; chunk: number; leaf: string; path: { side: 'left' | 'right'; hash: string }[]; root: string; proof_ok: boolean }
export interface ChainEvent { action: string; actor: string; occurred_at: string; v: number; ledger: Ledger; tx_hash?: string; block_number?: number }
export interface Tx { hash: string; block_number: number; contract: string; actor: string; success: boolean; events: ChainEvent[] }
export interface SourceDetail { preview: Preview | null; check: Check | null; proof: Proof | null; events: ChainEvent[]; tx: Tx | null; notices: string[] }
export interface SourceRef { doc_id: string; v: number; chunk?: number }
export interface AskInput { question: string; kb_ids: string[]; chat_id?: string }
export interface LegacyRecord {
  id: string; v: number; title: string; org: string; author: string; created: string; status: Status;
  reviewer: string | null; file_hash: string; merkle: string; meta_hash: string; actual_hash: string;
  actual_root: string; valid: boolean; preview?: string; chunk?: number; text?: string; score?: number
}

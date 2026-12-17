import type { Check } from '@/types/api'
export function verifiedNow(check: Check | null | undefined) {
  return !!check && check.eligible && check.status === 'active' && check.file_ok && check.root_ok && check.metadata_ok && check.issuer_ok && check.approved
}

export function formatTime(value?: string) {
  if (!value) return '暂无时间'
  return new Intl.DateTimeFormat('zh-CN', { timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(value)) + ' UTC+8'
}
export const roleLabels = { student: '学生', publisher: '发布员', reviewer: '审核员', admin: '管理员' }
export const reasonLabels: Record<string, string> = { file_mismatch: '文件摘要不一致', chunk_mismatch: '片段根摘要不一致', metadata_mismatch: '发布信息不一致', inactive: '版本已失效', unapproved: '尚未审核', issuer_mismatch: '发布方身份不一致', missing: '记录不存在', chain_unavailable: '链服务暂不可用' }

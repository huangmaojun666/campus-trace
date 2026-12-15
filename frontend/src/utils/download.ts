export function downloadFilename(disposition: string | null, fallback: string) {
  const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  const plain = disposition?.match(/filename="([^"]+)"/i)?.[1] || disposition?.match(/filename=([^;]+)/i)?.[1]
  let filename = plain?.trim() || fallback
  if (encoded) { try { filename = decodeURIComponent(encoded) } catch { /* retain plain fallback */ } }
  return filename.replace(/[\\/:*?"<>|\x00-\x1f]/g, '_').replace(/^[.\s]+|[.\s]+$/g, '') || 'document'
}

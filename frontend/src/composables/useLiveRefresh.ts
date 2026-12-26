import { onMounted, onUnmounted } from 'vue'

// Only broadcast invalidations. Each tab re-fetches with its own credentials.
export function notifyDocuments() {
  try { localStorage.setItem('zhiyuan.documents.updated', String(Date.now())) }
  catch { /* Focus and timer refresh remain available when storage is disabled. */ }
}
export function useLiveRefresh(refresh: () => void, interval = 30000) {
  let timer: number | undefined
  let last = 0
  function sync() {
    if (document.hidden || Date.now() - last < 500) return
    last = Date.now()
    refresh()
  }
  function changed(e: StorageEvent) {
    if (e.key === 'zhiyuan.documents.updated') sync()
  }
  onMounted(() => {
    window.addEventListener('focus', sync)
    window.addEventListener('storage', changed)
    document.addEventListener('visibilitychange', sync)
    if (interval) timer = window.setInterval(sync, interval)
  })
  onUnmounted(() => {
    window.removeEventListener('focus', sync)
    window.removeEventListener('storage', changed)
    document.removeEventListener('visibilitychange', sync)
    window.clearInterval(timer)
  })
}

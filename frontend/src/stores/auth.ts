import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { request, ApiError } from '@/api/request'
import { sessionKey } from '@/config'
import type { LoginInput, Session, User, Role } from '@/types/api'

export const useAuthStore = defineStore('auth', () => {
  const user = ref<User | null>(null)
  const restored = ref(false)
  let restoring: Promise<void> | null = null
  const isAuthenticated = computed(() => !!user.value)
  function clear() { user.value = null; restored.value = true; sessionStorage.removeItem(sessionKey) }
  function accept(value: Session) {
    sessionStorage.setItem(sessionKey, JSON.stringify({ access_token: value.access_token, expires_at: Date.now() + value.expires_in * 1000 }))
    user.value = value.user; restored.value = true
  }
  async function login(input: LoginInput, register = false) {
    accept(await request<Session>(register ? '/auth/register' : '/auth/login', { method: 'POST', body: input }))
  }
  async function restore() {
    if (restored.value) return
    if (restoring) return restoring
    restoring = (async () => {
      if (!sessionStorage.getItem(sessionKey)) { restored.value = true; return }
      try { user.value = await request<User>('/auth/me'); restored.value = true }
      catch (error) { if (error instanceof ApiError && error.status === 401) clear(); else throw error }
    })().finally(() => { restoring = null })
    return restoring
  }
  async function logout() {
    try { await request('/auth/logout', { method: 'POST' }) } finally { clear() }
  }
  function hasRole(roles: Role[]) { return !!user.value && roles.includes(user.value.role) }
  return { user, restored, isAuthenticated, login, restore, logout, clear, hasRole }
})

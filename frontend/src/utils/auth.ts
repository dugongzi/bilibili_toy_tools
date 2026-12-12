import { computed, ref } from 'vue'
import { ApiError, request, setUnauthorizedHandler, type ApiUser } from './api'

const userState = ref<ApiUser | null>(null)
setUnauthorizedHandler(() => { userState.value = null })
export const currentUser = computed(() => userState.value ?? { id: '', name: '', email: '', enabled: false, is_admin: false })
export const currentAccount = computed(() => currentUser.value.email)
export function getAccount() { return currentAccount.value }
export function isLoggedIn() { return userState.value !== null }

export async function restoreSession() {
  try {
    userState.value = await request<ApiUser>('/auth/me')
    return true
  } catch (error) {
    userState.value = null
    if (error instanceof ApiError && error.status === 401) return false
    throw error
  }
}
export async function login(email: string, password: string, remember: boolean) {
  userState.value = await request<ApiUser>('/auth/login', 'POST', { email: email.trim(), password, remember })
}
export async function clearSession() {
  try { await request('/auth/logout', 'POST') } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) throw error
  }
  userState.value = null
}

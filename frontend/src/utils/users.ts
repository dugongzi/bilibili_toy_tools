import { computed, ref, watch } from 'vue'
import { request, type ApiUser } from './api'
import { currentUser } from './auth'

export interface ManagedUser extends ApiUser { createdAt: string; updatedAt: string }
export const canManageUsers = computed(() => currentUser.value.is_admin)
interface WireUser extends ApiUser { created_at: string; updated_at: string }
export const users = ref<ManagedUser[]>([])
watch(() => currentUser.value.id, () => { users.value = [] }, { flush: 'sync' })
export async function loadUsers() {
  const owner = currentUser.value.id
  const rows: ManagedUser[] = []
  let page = 1
  let total = 0
  do {
    const result = await request<{ items: WireUser[]; total: number }>(`/users?page=${page}&page_size=100`)
    rows.push(...result.items.map(row => ({ id: row.id, name: row.name, email: row.email, enabled: row.enabled, is_admin: row.is_admin, createdAt: row.created_at, updatedAt: row.updated_at })))
    total = result.total
    page++
  } while (rows.length < total)
  if (currentUser.value.id === owner) users.value = rows
}
export async function saveUserRecord(values: { name: string; email: string; enabled: boolean; password?: string }, existing?: ManagedUser) {
  return request<WireUser>(existing ? `/users/${existing.id}` : '/users', existing ? 'PUT' : 'POST', {
    ...values, ...(existing ? { updated_at: existing.updatedAt } : {}),
  })
}

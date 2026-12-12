<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { users, loadUsers, saveUserRecord, canManageUsers, type ManagedUser } from '../utils/users'
import { currentUser, restoreSession } from '../utils/auth'
import { errorMessage } from '../utils/demo'

const busy = ref(false)
const loading = ref(false)
const notice = ref('')
const editingUser = ref<ManagedUser | undefined>()
async function refresh() {
  loading.value = true
  error.value = ''
  dialogOpen.value = false
  try { await loadUsers() } catch (cause) { users.value = []; error.value = errorMessage(cause) }
  finally { loading.value = false }
}
onMounted(() => { void refresh() })
const dialogOpen = ref(false)
const editingId = ref<string | null>(null)
const name = ref('')
const email = ref('')
const password = ref('')
const error = ref('')

function openDialog(user?: ManagedUser) {
  editingUser.value = user ? { ...user } : undefined
  editingId.value = user?.id ?? null
  name.value = user?.name ?? ''
  email.value = user?.email ?? ''
  password.value = ''
  error.value = ''
  dialogOpen.value = true
}

async function toggleEnabled(user: ManagedUser) {
  if (busy.value || loading.value) return
  if (user.enabled && user.id === currentUser.value.id && !window.confirm('停用当前账号后将立即退出登录，是否继续？')) return
  busy.value = true
  error.value = ''
  try {
    await saveUserRecord({ name: user.name, email: user.email, enabled: !user.enabled }, user)
    if (!await restoreSession()) return
    await loadUsers()
    notice.value = '用户状态已更新。'
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}

async function saveUser() {
  const cleanName = name.value.trim()
  const cleanEmail = email.value.trim()
  const normalizedEmail = cleanEmail.toLowerCase()
  const newPassword = password.value
  if (!cleanName || !cleanEmail || (!editingId.value && newPassword === '')) {
    error.value = '请填写所有必填字段'
    return
  }
  if (newPassword !== '' && !newPassword.trim()) {
    error.value = '密码不能只有空白字符'
    return
  }
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(cleanEmail)) {
    error.value = '请输入有效的邮箱地址'
    return
  }
  if (users.value.some((user) =>
    user.id !== editingId.value && user.email.trim().toLowerCase() === normalizedEmail,
  )) {
    error.value = '该邮箱已被使用'
    return
  }
  if (busy.value || loading.value) return
  busy.value = true
  error.value = ''
  try {
    await saveUserRecord({ name: cleanName, email: cleanEmail, enabled: editingUser.value?.enabled ?? true,
      ...(newPassword ? { password: newPassword } : {}) }, editingUser.value)
    password.value = ''
    dialogOpen.value = false
    if (!await restoreSession()) return
    await loadUsers()
    notice.value = '用户已保存。'
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
</script>

<template>
  <section class="users-page">
    <p v-if="!canManageUsers" class="error" role="alert">需要管理员权限才能管理用户。</p>
    <template v-else>
    <header class="page-header">
      <div>
        <h1>用户管理</h1>
        <p>管理服务端用户账号</p>
      </div>
      <button class="primary" type="button" :disabled="loading || busy" @click="openDialog()">＋ 新增用户</button>
    </header>

    <p v-if="loading || busy" class="notice" role="status">{{ busy ? '正在保存…' : '正在加载…' }}</p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <button :disabled="loading || busy" @click="refresh">刷新数据</button>
    <p v-if="!loading && !error && !users.length">暂无用户。</p>
    <fieldset :disabled="loading || busy" style="border: 0; padding: 0; margin: 0">
    <div class="user-list">
      <div class="list-heading"><h2>用户列表</h2><span>{{ users.length }} 个账号</span></div>

      <div v-for="user in users" :key="user.id" class="user-row">
        <div class="avatar">{{ user.name.slice(0, 1) }}</div>
        <div class="user-info"><strong>{{ user.name }}</strong><span>{{ user.email }}</span></div>
        <span class="badge" :class="{ active: user.enabled }">{{ user.enabled ? '已启用' : '已停用' }}</span>
        <div class="actions">
          <button type="button" @click="openDialog(user)">编辑</button>
          <button type="button" @click="toggleEnabled(user)">{{ user.enabled ? '停用' : '启用' }}</button>
        </div>
      </div>
    </div>

    <div v-if="dialogOpen" class="overlay" @click.self="dialogOpen = false">
      <div class="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
        <div class="dialog-heading">
          <h2 id="dialog-title">{{ editingId ? '编辑用户' : '新增用户' }}</h2>
          <button class="close" type="button" aria-label="关闭" @click="dialogOpen = false">×</button>
        </div>
        <form novalidate @submit.prevent="saveUser">
          <label>姓名<input v-model="name" type="text" placeholder="请输入姓名" /></label>
          <label>邮箱<input v-model="email" type="email" placeholder="请输入邮箱" autocomplete="off" /></label>
          <label>密码<input v-model="password" type="password" :placeholder="editingId ? '留空则保留原密码' : '请输入密码'" autocomplete="new-password" /></label>
          <p v-if="error" class="error" role="alert">{{ error }} <button type="button" @click="refresh">刷新数据并重新编辑</button></p>
          <div class="dialog-actions">
            <button class="secondary" type="button" @click="dialogOpen = false">取消</button>
            <button class="primary" type="submit">保存</button>
          </div>
        </form>
      </div>
    </div>
    </fieldset>
    </template>
  </section>
</template>

<style scoped>
.users-page { max-width: 1560px; margin: 0 auto; color: #18191c; }
.page-header, .list-heading, .user-row, .dialog-heading, .dialog-actions, .actions { display: flex; align-items: center; }
.page-header, .list-heading, .dialog-heading { justify-content: space-between; }
h1, h2, p { margin: 0; }
h1 { font-size: 24px; }
.page-header p { margin-top: 8px; color: #9499a0; font-size: 14px; }
button { font: inherit; cursor: pointer; }
.primary, .secondary { padding: 10px 18px; border-radius: 9px; font-size: 14px; font-weight: 600; }
.primary { border: 1px solid #fb7299; background: #fb7299; color: white; }
.primary:hover { background: #f25d85; }
.secondary { border: 1px solid #e3e5e7; background: white; color: #61666d; }
.notice { margin: 24px 0; padding: 14px 16px; border: 1px solid #ffd9e4; border-radius: 10px; background: #fff5f8; color: #b75370; font-size: 13px; line-height: 1.6; }
.user-list { border: 1px solid #e9eaec; border-radius: 12px; background: white; overflow: hidden; }
.list-heading { padding: 20px 24px; }
.list-heading h2 { font-size: 16px; }
.list-heading span { font-size: 13px; color: #9499a0; }
.user-row { gap: 14px; padding: 18px 24px; border-top: 1px solid #f0f1f3; }
.avatar { display: grid; place-items: center; flex: 0 0 40px; height: 40px; border-radius: 50%; background: #fff0f4; color: #f25d85; font-weight: 600; }
.user-info { display: grid; flex: 1; min-width: 0; gap: 5px; }
.user-info strong { font-size: 14px; }
.user-info span { overflow-wrap: anywhere; color: #9499a0; font-size: 13px; }
.badge { padding: 5px 9px; border-radius: 6px; background: #f3f4f5; color: #9499a0; font-size: 12px; white-space: nowrap; }
.badge.active { background: #fff0f4; color: #e75c84; }
.actions { gap: 12px; }
.actions button, .close { padding: 0; border: 0; background: transparent; color: #e75c84; }
.actions button { font-size: 13px; white-space: nowrap; }
.overlay { position: fixed; inset: 0; z-index: 100; display: grid; place-items: center; padding: 20px; background: rgba(24, 25, 28, .45); }
.dialog { width: min(100%, 440px); padding: 24px; border-radius: 14px; background: white; box-shadow: 0 16px 50px rgba(0, 0, 0, .14); }
.dialog-heading h2 { font-size: 18px; }
.close { color: #9499a0; font-size: 26px; line-height: 1; }
form { display: grid; gap: 16px; margin-top: 24px; }
label { display: grid; gap: 8px; color: #61666d; font-size: 13px; }
input { width: 100%; box-sizing: border-box; padding: 11px 12px; border: 1px solid #e3e5e7; border-radius: 8px; outline: none; font: inherit; color: #18191c; }
input:focus { border-color: #fb7299; box-shadow: 0 0 0 3px rgba(251, 114, 153, .12); }
.error { color: #e5484d; font-size: 13px; }
.dialog-actions { justify-content: flex-end; gap: 10px; margin-top: 4px; }
@media (max-width: 600px) {
  .users-page { padding: 0; }
  .page-header { gap: 12px; }
  h1 { font-size: 20px; }
  .user-row { flex-wrap: wrap; padding: 16px; }
  .list-heading { padding: 18px 16px; }
  .actions { width: 100%; justify-content: flex-end; }
}
</style>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
import { workspaces } from '../router'
import { clearSession, currentUser } from '../utils/auth'

const logoutError = ref('')
const loggingOut = ref(false)

const route = useRoute()
const router = useRouter()
const collapsed = ref(false)
const mobileOpen = ref(false)
const accountOpen = ref(false)
const currentWorkspace = computed(() => workspaces.find((item) => item.id === route.meta.workspace) ?? workspaces[0])
const activeModules = computed(() => currentWorkspace.value.modules.filter((item) => !['/users', '/runtime-logs'].includes(item.path) || currentUser.value.is_admin))
const groups = computed(() => [...new Set(activeModules.value.map((item) => item.group))])
function switchWorkspace(event: Event) {
  const workspace = workspaces.find((item) => item.id === (event.target as HTMLSelectElement).value)
  if (workspace) void router.push(workspace.dashboard)
}
const title = computed(() => String(route.meta.title ?? '数据概览'))
watch(() => route.path, () => { mobileOpen.value = false; accountOpen.value = false })
watch(() => currentUser.value.id, (id) => {
  if (!id) void router.replace('/login')
})
watch(() => currentUser.value.is_admin, (admin) => {
  if (!admin && route.path === '/runtime-logs') void router.replace('/dashboard')
})
async function logout() {
  if (loggingOut.value) return
  loggingOut.value = true
  logoutError.value = ''
  try {
    await clearSession()
    await router.replace('/login')
  } catch (cause) { logoutError.value = cause instanceof Error ? cause.message : '退出失败，请重试。' }
  finally { loggingOut.value = false }
}
</script>

<template>
  <div class="admin-shell" :class="{ 'is-collapsed': collapsed }" @keydown.esc="mobileOpen = false; accountOpen = false">
    <button v-if="mobileOpen" class="sidebar-backdrop" aria-label="关闭导航" @click="mobileOpen = false"></button>
    <aside class="sidebar" id="admin-navigation" :class="{ 'mobile-open': mobileOpen }" aria-label="主导航">
      <RouterLink :to="currentWorkspace.dashboard" class="brand" @click="mobileOpen = false" aria-label="BiliToy Tools 首页">
        <span class="brand-mark">B<span>·</span></span>
        <span class="brand-text">BiliToy <b>Tools</b><small>创作者管理后台</small></span>
      </RouterLink>
      <div class="workspace-switch">
        <select :value="currentWorkspace.id" aria-label="切换空间" :title="currentWorkspace.title" @change="switchWorkspace">
          <option v-for="workspace in workspaces" :key="workspace.id" :value="workspace.id">{{ workspace.title }}</option>
        </select>
      </div>
      <nav>
        <section v-for="group in groups" :key="group" class="nav-group">
          <p class="group-label">{{ group }}</p>
          <RouterLink v-for="item in activeModules.filter((entry) => entry.group === group)" :key="item.path" :to="item.path" class="nav-item" @click="mobileOpen = false" :title="item.title">
            <AppIcon :name="item.icon" /><span>{{ item.title }}</span>
          </RouterLink>
        </section>
      </nav>
      <div class="sidebar-bottom">
        <span class="local-dot"></span><span class="sidebar-note">服务端数据</span>
        <button class="collapse-button" :aria-label="collapsed ? '展开导航' : '收起导航'" :aria-expanded="!collapsed" @click="collapsed = !collapsed">{{ collapsed ? '»' : '«' }}</button>
      </div>
    </aside>

    <div class="workspace">
      <header class="topbar">
        <button aria-controls="admin-navigation" class="mobile-toggle icon-button" aria-label="打开导航" :aria-expanded="mobileOpen" @click="mobileOpen = !mobileOpen">☰</button>
        <div class="breadcrumb"><span>管理后台</span><span class="separator">/</span><strong>{{ title }}</strong></div>
        <div class="topbar-right">
          <span v-if="logoutError" class="demo-label" role="alert">{{ logoutError }}</span>
          <div class="account-area">
            <button class="account-button" :aria-expanded="accountOpen" @click="accountOpen = !accountOpen">
              <span class="account-avatar">{{ currentUser.name.slice(0, 1) || '用' }}</span><span class="account-name">{{ currentUser.name }}</span><span class="chevron">⌄</span>
            </button>
            <template v-if="accountOpen">
              <button class="menu-dismiss" aria-label="关闭账号菜单" @click="accountOpen = false"></button>
              <div class="account-menu"><strong>{{ currentUser.name }}</strong><p>{{ currentUser.email }}</p><button :disabled="loggingOut" @click="logout">{{ loggingOut ? '正在退出…' : '退出登录' }} <span>↗</span></button></div>
            </template>
          </div>
        </div>
      </header>
      <main class="page-content"><RouterView /></main>
      <footer class="page-footer"><span>© {{ new Date().getFullYear() }} BiliToy Tools</span><span>让每一份热爱都被领取</span></footer>
    </div>
  </div>
</template>

<style scoped>
.admin-shell { --accent: var(--accent-color); --muted: #9296a2; --border: #eceef2; --sidebar-width: 240px; min-height: 100vh; color: var(--ink); background: var(--paper); font-size: 14px; }
.admin-shell.is-collapsed { --sidebar-width: 84px; }
button, a { -webkit-tap-highlight-color: transparent; }
button { cursor: pointer; }
a { text-decoration: none; color: inherit; }
.sidebar { position: fixed; inset: 0 auto 0 0; width: var(--sidebar-width); background: white; border-right: var(--outline); padding: 30px 18px 16px; display: flex; flex-direction: column; z-index: 40; transition: width .2s; }
.brand { display: flex; align-items: center; gap: 11px; padding: 0 8px; white-space: nowrap; }
.brand-mark { display: grid; place-items: center; position: relative; width: 37px; height: 37px; flex: none; border-radius: 11px; background: var(--accent-color); color: var(--ink); border: var(--outline); box-shadow: var(--lift); transform: rotate(-5deg); font-size: 25px; font-weight: 800; }
.brand-mark span { position: absolute; right: 5px; bottom: 0; }
.brand-text { font-size: 19px; font-weight: 750; letter-spacing: -.6px; }
.brand-text b { color: var(--accent); }
.brand-text small { display: block; font-size: 10px; font-weight: 400; letter-spacing: 2px; color: #a0a3ad; margin-top: 2px; }
.workspace-switch { margin-top: 25px; }
.workspace-switch select { width: 100%; min-height: 38px; border: var(--outline); border-radius: 8px; padding: 0 8px; color: var(--ink); background: #e4f9ff; font: inherit; font-weight: 700; cursor: pointer; }
.workspace-switch select:focus-visible { outline: 2px solid #66ccec; outline-offset: 3px; }
.is-collapsed .workspace-switch select { padding: 0 2px; font-size: 10px; }
nav { overflow-y: auto; padding: 0 5px 4px 0; flex: 1; margin-top: 20px; }
.nav-group { margin-bottom: 19px; }
.group-label { margin: 0 12px 9px; font-size: 10px; color: #61666d; letter-spacing: 1px; }
.nav-item { display: flex; align-items: center; gap: 12px; height: 43px; margin: 4px 0; border-radius: 8px; padding: 0 13px; border: 2px solid transparent; color: #383838; font-weight: 600; white-space: nowrap; font-size: 13px; }
.nav-item .app-icon { font-size: 19px; }
.nav-item:hover { background: #f7f8fa; }
.nav-item.router-link-active { color: var(--ink); background: var(--yellow); border-color: var(--ink); box-shadow: var(--lift); font-weight: 800; }
.sidebar-bottom { display: flex; align-items: center; gap: 8px; border-top: 1px solid var(--border); padding: 17px 8px 0; font-size: 11px; color: #9a9eaa; white-space: nowrap; }
.local-dot { width: 6px; height: 6px; border-radius: 50%; background: #f0b36c; flex: none; }
.collapse-button { margin-left: auto; background: transparent; border: 0; color: #9296a2; font-size: 20px; }
.workspace { margin-left: var(--sidebar-width); min-height: 100vh; display: flex; flex-direction: column; transition: margin-left .2s; }
.topbar { height: 66px; padding: 0 36px; background: white; border-bottom: var(--outline); display: flex; align-items: center; justify-content: space-between; }
.breadcrumb { display: flex; align-items: center; gap: 16px; font-size: 12px; color: #9a9eaa; }
.breadcrumb strong { color: #484d5b; font-weight: 500; }
.separator { color: #d3d6df; }
.topbar-right { display: flex; align-items: center; gap: 24px; }
.demo-label { font-size: 10px; border: 1px solid #eee2d4; color: #b08b5a; border-radius: 4px; padding: 3px 8px; }
.account-area { position: relative; }
.account-button { background: none; border: 0; display: flex; align-items: center; gap: 10px; color: #666c79; font-size: 12px; }
.account-avatar { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; border: var(--outline); color: var(--ink); background: var(--accent-color); font-weight: 650; }
.chevron { color: #9b9fa9; }
.menu-dismiss { position: fixed; inset: 0; border: 0; background: transparent; z-index: 45; cursor: default; }
.account-menu { position: absolute; z-index: 46; right: 0; top: 47px; width: 270px; padding: 18px; background: white; box-shadow: var(--lift); border: var(--outline); overflow-wrap: anywhere; border-radius: 12px; }
.account-menu strong { font-size: 12px; }
.account-menu p { margin: 8px 0 18px; color: #9498a3; font-size: 12px; overflow-wrap: anywhere; }
.account-menu button { width: 100%; border: 0; border-top: 1px solid var(--border); padding: 14px 0 0; text-align: left; background: white; color: #68c9e7; font-size: 12px; }
.account-menu button span { float: right; }
.page-content { padding: 34px 36px; flex: 1; min-width: 0; }
.page-footer { display: flex; justify-content: space-between; padding: 10px 36px 24px; color: #555; font-size: 10px; }
.mobile-toggle { display: none; }
.is-collapsed .brand-text, .is-collapsed .group-label, .is-collapsed .nav-item span, .is-collapsed .sidebar-note, .is-collapsed .local-dot { display: none; }
.is-collapsed .brand { padding: 0 5px; }
.is-collapsed .nav-item { justify-content: center; padding: 0; }
.is-collapsed .collapse-button { margin: auto; }
.sidebar-backdrop { display: none; }
@media (max-width: 1100px) { .topbar { padding: 0 24px; } .page-content { padding: 28px 24px; } }
@media (max-width: 900px) {
  .admin-shell, .admin-shell.is-collapsed { --sidebar-width: 240px; }
  .sidebar { visibility: hidden; transform: translateX(-100%); transition: transform .2s, visibility .2s; }
  .sidebar.mobile-open { visibility: visible; transform: translateX(0); }
  .workspace { margin-left: 0; transition: none; }
  .sidebar-backdrop { display: block; position: fixed; inset: 0; background: #151c3955; border: 0; z-index: 39; }
  .mobile-toggle { display: grid; place-items: center; width: 42px; height: 42px; border: var(--outline); border-radius: 6px; background: var(--yellow); color: var(--ink); font-size: 20px; padding: 6px; margin-right: 12px; }
  .topbar { position: sticky; top: 0; z-index: 20; height: 64px; padding: 0 16px; }
  .breadcrumb { margin-right: auto; gap: 10px; }
  .breadcrumb > span { display: none; }
  .topbar-right { gap: 10px; }
  .account-name, .demo-label { display: none; }
  .page-content { padding: 24px 16px; }
  .page-footer { padding: 10px 16px 20px; }
  .page-footer span:last-child { display: none; }
  .is-collapsed .brand-text, .is-collapsed .group-label, .is-collapsed .nav-item span, .is-collapsed .sidebar-note, .is-collapsed .local-dot { display: revert; }
  .is-collapsed .nav-item { justify-content: flex-start; padding: 0 13px; }
  .collapse-button { display: none; }
  .is-collapsed .workspace-switch select { font-size: 14px; padding: 0 8px; }
  .sidebar { padding-block: 20px max(16px, env(safe-area-inset-bottom)); }

  :global(body:has(.sidebar.mobile-open)) { overflow: hidden; }
}
</style>

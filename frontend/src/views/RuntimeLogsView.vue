<script setup lang="ts">
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { request } from '../utils/api'
import { currentUser } from '../utils/auth'
import RuntimeLogDetails, { type RuntimeLog } from '../components/RuntimeLogDetails.vue'

const expanded = ref<string | null>(null)
const actionMenu = ref<HTMLElement | null>(null)
const logConfig = ref<{ detailed_logging: boolean } | null>(null)
const configLoading = ref(false)
const configSaving = ref(false)
const configError = ref('')
const configStatus = ref('')
let configRequest = 0
async function loadConfig() {
  if (!currentUser.value.is_admin || configSaving.value) return
  const sequence = ++configRequest
  configLoading.value = true
  configError.value = ''
  try {
    const result = await request<{ detailed_logging: boolean }>('/system/runtime-logs/config')
    if (sequence === configRequest) logConfig.value = result
  } catch (cause) {
    if (sequence === configRequest) {
      logConfig.value = null
      configError.value = `配置加载失败，${cause instanceof Error ? cause.message : '请稍后重试。'}`
    }
  } finally {
    if (sequence === configRequest) configLoading.value = false
  }
}
async function positionActionMenu(event: MouseEvent) {
  const rect = (event.currentTarget as HTMLElement).getBoundingClientRect()
  await nextTick()
  const menu = actionMenu.value
  if (!menu?.matches(':popover-open')) return
  menu.style.left = `${Math.max(8, Math.min(rect.right - menu.offsetWidth, window.innerWidth - menu.offsetWidth - 8))}px`
  menu.style.top = `${Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - menu.offsetHeight - 8))}px`
  void loadConfig()
}
async function toggleDetailedLogging() {
  if (!currentUser.value.is_admin || !logConfig.value || configLoading.value || configSaving.value) return
  const sequence = ++configRequest
  configSaving.value = true
  configError.value = ''
  configStatus.value = ''
  try {
    const result = await request<{ detailed_logging: boolean }>('/system/runtime-logs/config', 'PUT', {
      detailed_logging: !logConfig.value.detailed_logging,
    })
    if (sequence === configRequest) {
      logConfig.value = result
      configStatus.value = result.detailed_logging ? '已开启详细日志' : '已关闭详细日志'
    }
  } catch (cause) {
    if (sequence === configRequest) {
      logConfig.value = null
      configError.value = `配置保存失败，${cause instanceof Error ? cause.message : '请稍后重试。'} 请重新读取确认服务端状态。`
    }
  } finally {
    if (sequence === configRequest) configSaving.value = false
  }
}
interface RuntimeLogs {
  items: RuntimeLog[]; total: number; page: number; page_size: number
  capacity: number; retained: number; batch_bytes: number; max_batches: number; batch_count: number
  scan_bytes_limit: number; truncated: boolean; storage_available: boolean
}
const levels = ['DEBUG', 'INFO', 'WARNING', 'ERROR', 'CRITICAL'] as const
const logs = ref<RuntimeLogs | null>(null)
const logScroll = ref<HTMLElement | null>(null)
const terminal = ref<HTMLElement | null>(null)
const fullscreen = ref(false)
const fullscreenError = ref('')
function syncFullscreen() { fullscreen.value = document.fullscreenElement === terminal.value }
async function toggleFullscreen() {
  fullscreenError.value = ''
  try {
    if (document.fullscreenElement === terminal.value) await document.exitFullscreen()
    else if (terminal.value) await terminal.value.requestFullscreen()
  } catch { fullscreenError.value = '无法进入全屏，请检查浏览器权限。' }
}
document.addEventListener('fullscreenchange', syncFullscreen)
const screenCleared = ref(false)
const displayLogs = computed(() => screenCleared.value ? [] : [...(logs.value?.items || [])].reverse())
function clearScreen() {
  actionMenu.value?.hidePopover()
  screenCleared.value = true
  expanded.value = null
}
const loading = ref(false)
const clearing = ref(false)
const error = ref('')
const level = ref('')
const page = ref(1)
const pageSize = 50
const totalPages = computed(() => logs.value ? Math.max(1, Math.ceil(logs.value.total / logs.value.page_size)) : 1)
let logRequest = 0

async function refreshLogs() {
  if (!currentUser.value.is_admin) return
  const sequence = ++logRequest
  loading.value = true
  error.value = ''
  const scroll = logScroll.value
  const followLatest = !scroll || scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 32
  const query = new URLSearchParams({ page: String(page.value), page_size: String(pageSize) })
  if (level.value) query.set('level', level.value)
  try {
    const result = await request<RuntimeLogs>(`/system/runtime-logs?${query}`)
    if (sequence === logRequest && currentUser.value.is_admin) {
      logs.value = result
      screenCleared.value = false
      page.value = result.page
    }
  } catch (cause) {
    if (sequence === logRequest) error.value = `日志加载失败，${cause instanceof Error ? cause.message : '请稍后重试。'}`
  } finally {
    if (sequence === logRequest) {
      loading.value = false
      await nextTick()
      if (sequence === logRequest && logScroll.value && followLatest) logScroll.value.scrollTop = logScroll.value.scrollHeight
    }
  }
}
async function clearLogs() {
  actionMenu.value?.hidePopover()
  if (clearing.value || !window.confirm('确定清空所有运行日志批文件吗？此操作不可撤销。')) return
  clearing.value = true
  error.value = ''
  try {
    await request<{ deleted_batches: number }>('/system/runtime-logs', 'DELETE')
    page.value = 1
    expanded.value = null
    await refreshLogs()
  } catch (cause) {
    error.value = `清空日志失败，${cause instanceof Error ? cause.message : '请稍后重试。'}`
  } finally {
    clearing.value = false
  }
}
function changeLevel() {
  page.value = 1
  void refreshLogs()
}
function changePage(value: number) {
  if (loading.value || value < 1 || value > totalPages.value || value === page.value) return
  page.value = value
  void refreshLogs()
}
function selectPage(event: Event) { changePage(Number((event.target as HTMLSelectElement).value)) }
function logTime(value: string) { return new Date(value).toLocaleString('zh-CN', { hour12: false }) }
function levelClass(value: string) { return levels.includes(value as typeof levels[number]) ? `level-${value.toLowerCase()}` : '' }
function singleLine(value: string) { return value.replace(/[\u0000-\u001f\u007f-\u009f\u2028\u2029]/g, ' ') }
function mebibytes(value: number) { return `${Number((value / 1048576).toFixed(2))} MiB` }
watch(() => currentUser.value.is_admin, (admin) => {
  if (admin) {
    void refreshLogs()
  } else {
    logRequest++
    configRequest++
    logConfig.value = null
    configLoading.value = false
    configSaving.value = false
    configError.value = ''
    configStatus.value = ''
    actionMenu.value?.hidePopover()
    logs.value = null
    loading.value = false
    error.value = ''
  }
}, { immediate: true })
onUnmounted(() => {
  configRequest++
  logRequest++
  document.removeEventListener('fullscreenchange', syncFullscreen)
})
</script>

<template>
  <div v-if="currentUser.is_admin" class="logs-page">
    <header class="page-header">
      <h1>运行日志</h1>
     </header>

    <section ref="terminal" class="terminal" aria-label="运行日志终端" :aria-busy="loading">
      <div class="terminal-toolbar">
        <span class="terminal-title"><span class="terminal-mark" aria-hidden="true">&gt;_</span> runtime / JSONL <span class="readonly">只读</span></span>
        <div class="log-controls">
          <label>等级
            <select v-model="level" @change="changeLevel">
              <option value="">ALL</option>
              <option v-for="item in levels" :key="item" :value="item">{{ item }}</option>
            </select>
          </label>
          <button type="button" :disabled="loading || clearing" @click="refreshLogs">{{ loading ? '刷新中…' : '刷新日志' }}</button>
          <button type="button" popovertarget="runtime-log-actions" aria-controls="runtime-log-actions" aria-haspopup="true" @click="positionActionMenu">操作菜单</button>
          <div id="runtime-log-actions" ref="actionMenu" popover="auto" class="action-menu" aria-label="日志操作">
            <button type="button" :disabled="loading || clearing || !displayLogs.length" title="仅清除当前显示，不删除日志文件，刷新可恢复" @click="clearScreen">清屏</button>
            <button type="button" :disabled="loading || clearing" title="永久删除服务器上的全部运行日志" @click="clearLogs">{{ clearing ? '清空中…' : '清空日志' }}</button>
            <button type="button" role="switch" :aria-checked="logConfig?.detailed_logging ?? false" :disabled="configLoading || configSaving || !logConfig" @click="toggleDetailedLogging">
              记录详细日志 · {{ configSaving ? '保存中…' : configLoading ? '加载中…' : logConfig ? (logConfig.detailed_logging ? '已开启' : '已关闭') : '状态未知' }}
            </button>
            <p>全局设置，对共享日志目录的所有 worker 生效。请求开始时固定配置，进行中的请求不受切换影响。关闭后保留 HTTP 和异常摘要，历史日志不变。</p>
            <button v-if="configError" type="button" :disabled="configLoading || configSaving" @click="loadConfig">重新读取配置</button>
          </div>
          <button type="button" :aria-pressed="fullscreen" @click="toggleFullscreen">{{ fullscreen ? '退出全屏' : '全屏' }}</button>
        </div>
      </div>
      <p v-if="configError" class="storage-warning error" role="alert">{{ configError }}</p>
      <p v-if="configStatus" class="storage-warning" role="status">{{ configStatus }}</p>
      <p v-if="fullscreenError" class="storage-warning" role="alert">{{ fullscreenError }}</p>
      <p v-if="loading && !logs" class="state" role="status">正在读取日志批文件…</p>
      <div v-if="error" :class="logs ? 'storage-warning error' : 'state error'" role="alert">
        <p>{{ error }}</p>
        <button type="button" @click="refreshLogs">重试</button>
      </div>
      <template v-if="logs">
        <div class="log-meta">
          <span :class="logs.storage_available ? 'status-ok' : 'error'">{{ logs.storage_available ? '● 存储可用' : '● 存储异常，部分日志可能未保存' }}</span>
          <span>共享目录汇总 · {{ logs.batch_count }}/{{ logs.max_batches }} 批 · 轮转阈值 {{ mebibytes(logs.batch_bytes) }} · 本页最新日志在底部</span>
        </div>
        <p v-if="logs.truncated" class="storage-warning" role="status">查询窗口受限或批文件正在变化。最多扫描 {{ mebibytes(logs.scan_bytes_limit) }}，展示扫描范围内最新 {{ logs.capacity }} 条匹配日志，当前结果可能不完整。</p>
        <div v-if="displayLogs.length" ref="logScroll" class="log-scroll" tabindex="0" aria-label="日志内容，每条一行，最新日志在底部，可横向滚动">
          <ol class="log-lines">
            <li v-for="entry in displayLogs" :key="entry.id" class="log-line" :class="levelClass(entry.level)">
              <div class="log-summary" :class="{ expandable: entry.http || entry.details }" :role="entry.http || entry.details ? 'button' : undefined" :tabindex="entry.http || entry.details ? 0 : undefined" :aria-expanded="entry.http || entry.details ? expanded === entry.id : undefined" @click="(entry.http || entry.details) && (expanded = expanded === entry.id ? null : entry.id)" @keydown.enter.prevent="(entry.http || entry.details) && (expanded = expanded === entry.id ? null : entry.id)" @keydown.space.prevent="(entry.http || entry.details) && (expanded = expanded === entry.id ? null : entry.id)">
                <span class="log-time">{{ logTime(entry.time) }}</span>{{ ' ' }}<span class="log-level">{{ entry.level.padEnd(8) }}</span>{{ ' ' }}<span class="log-logger">{{ entry.logger }}</span>{{ ' ' }}<span class="log-message">{{ singleLine(entry.http ? `HTTP ${entry.http.method} ${entry.http.url}` : entry.message) }}</span><span v-if="entry.request_id" class="log-request">{{ '  req=' + entry.request_id }}</span>
              </div>
              <RuntimeLogDetails v-if="expanded === entry.id && (entry.http || entry.details)" :entry="entry" />
            </li>
          </ol>
        </div>
        <p v-else-if="screenCleared" class="state" role="status">已清屏，日志文件仍然保留。点击“刷新日志”、切换页码或等级可重新查看。</p>
        <p v-else class="state" role="status">{{ level ? `${level} 等级暂无运行日志。` : '存储中暂无运行日志。' }}</p>
        <nav class="pagination" aria-label="日志分页">
          <span>窗口 {{ logs.total }} 条 · 每页 {{ logs.page_size }} 条 · 当前显示 {{ displayLogs.length }} 条</span>
          <div class="page-controls">
            <button type="button" :disabled="page <= 1 || loading" @click="changePage(page - 1)">上一页</button>
            <label>第
              <select :value="page" aria-label="选择日志页码" @change="selectPage">
                <option v-for="number in totalPages" :key="number" :value="number">{{ number }}</option>
              </select>
              / {{ totalPages }} 页
            </label>
            <button type="button" :disabled="page >= totalPages || loading" @click="changePage(page + 1)">下一页</button>
          </div>
        </nav>
      </template>
    </section>
    </div>
</template>

<style scoped>
.logs-page { max-width: 1560px; min-width: 0; margin: 0 auto; color: #18191c; }
h1, p { margin: 0; }
h1 { font-size: 24px; font-weight: 650; letter-spacing: -.5px; }
.page-header { margin-bottom: 16px; }
.page-header p, .storage-note { margin-top: 8px; color: #61666d; font-size: 12px; line-height: 1.8; }
.terminal { min-width: 0; overflow: hidden; border: 1px solid #303036; border-radius: 5px; background: #0c0c0c; color: #cccccc; font: 12px/1.6 'Cascadia Mono', Consolas, 'SFMono-Regular', Menlo, monospace; }
.terminal:fullscreen { display: flex; flex-direction: column; width: 100%; height: 100%; box-sizing: border-box; border: 0; border-radius: 0; }
.terminal:fullscreen .log-scroll { flex: 1; height: auto; min-height: 0; }
.terminal:fullscreen .state { flex: 1; }
.terminal-toolbar { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 10px; padding: 8px 12px; background: #202020; border-bottom: 1px solid #333; }
.terminal-title { color: #ddd; }
.terminal-mark { margin-right: 8px; color: #5fd787; }
.readonly { margin-left: 8px; color: #929292; font-size: 11px; }
.log-controls, .page-controls, .pagination, label { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
button, select { padding: 3px 8px; border: 1px solid #494949; border-radius: 3px; background: #262626; color: #ddd; font: inherit; cursor: pointer; }
button:hover:not(:disabled) { background: #383838; }
button:disabled { opacity: .45; cursor: not-allowed; }
button:focus-visible, select:focus-visible, .log-scroll:focus-visible { outline: 2px solid #3b8eea; outline-offset: -2px; }
.action-menu { position: fixed; inset: auto; margin: 0; width: 280px; max-width: calc(100vw - 16px); max-height: calc(100dvh - 16px); overflow: auto; box-sizing: border-box; padding: 6px; border: 1px solid #494949; border-radius: 8px; background: #202020; color: #ddd; box-shadow: 0 8px 24px #0006; font: inherit; }
.action-menu:popover-open { display: grid; gap: 4px; }
.action-menu button { text-align: left; padding: 6px 9px; }
.action-menu p { padding: 6px 9px; color: #aaa; font-size: 11px; }
.log-meta { display: flex; flex-wrap: wrap; gap: 4px 16px; padding: 6px 12px; color: #999; font-size: 11px; border-bottom: 1px solid #242424; }
.status-ok { color: #5fd787; }
.storage-warning { padding: 6px 12px; color: #e5c07b; background: #292312; }
.log-scroll { display: flex; flex-direction: column; overflow: auto; height: 65vh; min-height: 280px; scrollbar-color: #555 #161616; }
.log-lines { flex: none; width: max-content; min-width: 100%; box-sizing: border-box; list-style: none; margin: auto 0 0; padding: 10px 12px; }
.log-line { padding: 0; margin: 0; white-space: pre; line-height: 1.65; }
.log-summary.expandable { cursor: pointer; }
.log-summary.expandable:hover { background: #ffffff0d; }
.log-summary:focus-visible { outline: 1px solid #3b8eea; outline-offset: -1px; }
.log-line:hover { background: #ffffff08; }
.log-time { color: #858585; }
.log-level { font-weight: 600; }
.log-logger { color: #56b6c2; }
.log-message { color: #ccc; }
.log-request { color: #777; }
.level-debug .log-level { color: #b48ead; }
.level-info .log-level { color: #5fd787; }
.level-warning .log-level, .level-warning .log-message { color: #e5c07b; }
.level-error .log-level, .level-error .log-message { color: #ff6b6b; }
.level-critical .log-level { color: #fff; background: #a3243b; }
.level-critical .log-message { color: #ff79c6; }
.state { min-height: 240px; box-sizing: border-box; padding: 36px 12px; color: #999; }
.error { color: #ff6b6b; }
.error button { margin-top: 12px; }
.pagination { justify-content: space-between; gap: 10px; padding: 7px 12px; border-top: 1px solid #333; color: #999; font-size: 11px; background: #181818; }
@media (max-width: 600px) {
  h1 { font-size: 20px; }
  .page-controls { width: 100%; justify-content: space-between; }
  .log-controls { width: 100%; }
}
</style>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { request } from '../utils/api'
import { showToast, watchToast } from '../utils/toast'

type ProxyItem = {id: string; display: string; enabled: boolean; status: string; latency_ms: number | null; checked_at: string | null; error: string; rank_latency_ms: number | null; usage_count: number; consecutive_failures: number; last_request_ms: number | null; last_used_at: string | null}
type ProxyConfig = {enabled: boolean; scheduled: boolean; interval_minutes: number; proxy_parallel: number; proxy_global_slots: number; yt_dlp_workers: number; measurement_concurrency: number; subscription_fetch_count: number}
type Subscription = {id: string; display: string; url: string; enabled: boolean; interval_minutes: number; last_update: string | null; last_result: string; next_update: string | null; lease_until: string | null; progress_total: number; progress_done: number; progress_failed: number}
type ImportResult = {line: number; status: string; display?: string; message?: string}
type ProxyImportJob = {id: string; status: 'running' | 'complete' | 'failed'; stage: string; done: number; total: number; imported: number; duplicate: number; failed: number; invalid: number; results: ImportResult[]; error?: string}
type SubscriptionEvent = {stage: string; done?: number; total?: number; failed?: number; display?: string; status?: string; latency_ms?: number | null; message?: string; ok?: boolean}
const config = ref<ProxyConfig>({enabled: false, scheduled: false, interval_minutes: 60, proxy_parallel: 3, proxy_global_slots: 12, yt_dlp_workers: 3, measurement_concurrency: 20, subscription_fetch_count: 20})
const items = ref<ProxyItem[]>([])
const routing = ref('')
const input = ref('')
const importScheme = ref<'http' | 'https' | 'socks4' | 'socks5'>('socks5')
const subscriptionUrl = ref('')
const subscriptionInterval = ref(60)
const subscriptions = ref<Subscription[]>([])
const results = ref<ImportResult[]>([])
const busy = ref(false)
const importProgress = ref<ProxyImportJob | null>(null)
const checking = ref('')
const refreshingSubscription = ref('')
const subscriptionProgress = ref<SubscriptionEvent | null>(null)
const subscriptionResults = ref<SubscriptionEvent[]>([])
const measurementDetails = ref('')
const error = ref('')
const notice = ref('')
watchToast(notice, 'success', {clear: true})
watchToast(error, 'error', {firstLine: true})
let pollTimer: ReturnType<typeof setInterval> | undefined
let polling = false

async function reload() {
  const data = await request<{config: ProxyConfig; items: ProxyItem[]; routing: string}>('/system/proxies')
  config.value = data.config
  items.value = data.items
  routing.value = data.routing
  subscriptions.value = (await request<{items: Subscription[]}>('/system/proxies/subscriptions')).items
}
async function operation(action: () => Promise<void>) {
  if (busy.value || checking.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try { await action(); await reload() }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '操作失败，请稍后重试。' }
  finally { busy.value = false }
}
async function saveConfig() {
  await operation(async () => {
    await request('/system/proxies/config', 'PUT', config.value)
    notice.value = '代理池设置已保存。'
  })
}
function normalizeImportLine(line: string) {
  const value = line.trim()
  if (!value || /^[a-z][a-z0-9+.-]*:\/\//i.test(value)) return value
  return `${importScheme.value}://${value}`
}
async function importList() {
  if (!input.value.trim()) { error.value = '请填写代理地址。'; return }
  await operation(async () => {
    const lines = input.value.split(/\r?\n/).map(normalizeImportLine)
    results.value = []
    importProgress.value = null
    const started = await request<{id: string}>('/system/proxies/import?background=true', 'POST', {text: lines.join('\n')})
    let job: ProxyImportJob
    while (true) {
      job = await request<ProxyImportJob>(`/system/proxies/import/${started.id}`)
      importProgress.value = job
      if (job.status !== 'running') break
      await new Promise(resolve => setTimeout(resolve, 800))
    }
    if (job.status === 'failed') throw new Error(job.error || '代理导入失败。')
    results.value = job.results
    input.value = ''
    notice.value = `导入完成：新增 ${job.imported} 条，已存在 ${job.duplicate} 条，测速失败 ${job.failed} 条，格式无效 ${job.invalid} 条。`
  })
}
async function check(item: ProxyItem) {
  if (busy.value || checking.value) return
  checking.value = item.id
  error.value = ''
  notice.value = ''
  try {
    const result = await request<ProxyItem>(`/system/proxies/${item.id}/check`, 'POST')
    if (result.status === 'ok') notice.value = `${result.display} 测速成功，延迟 ${result.latency_ms} ms。`
    else error.value = `${result.display} 测速失败。${result.error || '没有返回具体原因，请稍后重试。'}`
    measurementDetails.value = result.status === 'failed' ? result.error : ''
    const index = items.value.findIndex(row => row.id === result.id)
    if (index !== -1) items.value[index] = result
  }
  catch (cause) { error.value = cause instanceof Error ? cause.message : '测速失败。' }
  finally { checking.value = '' }
}
async function toggle(item: ProxyItem) {
  await operation(async () => { await request(`/system/proxies/${item.id}`, 'PATCH', {enabled: !item.enabled}) })
}
async function remove(item: ProxyItem) {
  if (!window.confirm(`确认删除代理 ${item.display}？`)) return
  await operation(async () => { await request(`/system/proxies/${item.id}`, 'DELETE') })
}
async function addSubscription() {
  if (!subscriptionUrl.value.trim()) { error.value = '请填写订阅地址。'; return }
  await operation(async () => {
    await request('/system/proxies/subscriptions', 'POST', {url: subscriptionUrl.value.trim(), interval_minutes: subscriptionInterval.value})
    subscriptionUrl.value = ''
    notice.value = '订阅已添加，后台将自动更新。'
  })
}
async function saveSubscription(item: Subscription, enabled = item.enabled) {
  await operation(async () => {
    await request(`/system/proxies/subscriptions/${item.id}`, 'PUT', {enabled, interval_minutes: item.interval_minutes})
    notice.value = '订阅设置已保存。'
  })
}
async function refreshSubscription(item: Subscription) {
  if (refreshingSubscription.value) return
  refreshingSubscription.value = item.id
  subscriptionProgress.value = {stage: 'fetch', message: '正在获取订阅'}
  subscriptionResults.value = []
  error.value = ''
  notice.value = ''
  let completed = false
  try {
    const response = await fetch(`/api/system/proxies/subscriptions/${item.id}/refresh?stream=true`, {
      method: 'POST', credentials: 'same-origin', headers: {'X-Requested-With': 'BilibiliToyTools', Accept: 'text/event-stream'},
    })
    if (!response.ok || !response.body) {
      const result = await response.json().catch(() => ({}))
      throw new Error(result.message || result.detail || `订阅更新请求失败（HTTP ${response.status}）`)
    }
    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''
    while (true) {
      const chunk = await reader.read()
      buffer += decoder.decode(chunk.value, {stream: !chunk.done}).replace(/\r\n/g, '\n')
      let boundary = buffer.indexOf('\n\n')
      while (boundary !== -1) {
        const frame = buffer.slice(0, boundary)
        buffer = buffer.slice(boundary + 2)
        const data = frame.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n')
        if (data) {
          const event = JSON.parse(data) as SubscriptionEvent
          if (event.stage === 'complete') {
            completed = true
            subscriptionProgress.value = {...subscriptionProgress.value, ...event}
            if (event.ok) {
              notice.value = ''
              showToast(event.message || '订阅更新完成。', 'success', {
                label: '查看代理测速结果',
                lines: subscriptionResults.value.map(entry => `${entry.display} · ${entry.status === 'ok' ? `可用 ${entry.latency_ms} ms` : `未通过 ${entry.message?.split('\n')[0] || '测速失败'}`}`),
              }, 12000)
            }
            else error.value = event.message || '订阅更新失败。'
          } else {
            subscriptionProgress.value = event
            if (event.display) subscriptionResults.value = [event, ...subscriptionResults.value].slice(0, 10)
            if (event.done && event.done % 10 === 0) {
              try { items.value = (await request<{items: ProxyItem[]}>('/system/proxies')).items } catch { /* 最终刷新会再次读取。 */ }
            }
          }
        }
        boundary = buffer.indexOf('\n\n')
      }
      if (chunk.done) break
    }
    if (!completed) throw new Error('进度连接已中断，后台可能仍在更新，请稍后刷新查看。')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '订阅更新失败。'
  } finally {
    refreshingSubscription.value = ''
    try { await reload() } catch { /* 保留原有更新结果或错误提示。 */ }
  }
}
async function removeSubscription(item: Subscription) {
  if (!window.confirm('确认删除订阅？仅删除不再属于其他订阅且非手动导入的代理。')) return
  await operation(async () => {
    await request(`/system/proxies/subscriptions/${item.id}`, 'DELETE')
    notice.value = '订阅已删除。'
  })
}

function refresh() { void operation(async () => {}) }
async function pollProgress() {
  if (polling) return
  polling = true
  try {
    const fresh = (await request<{items: Subscription[]}>('/system/proxies/subscriptions')).items
    subscriptions.value = fresh.map(item => ({...item, interval_minutes: subscriptions.value.find(old => old.id === item.id)?.interval_minutes ?? item.interval_minutes}))
    items.value = (await request<{items: ProxyItem[]}>('/system/proxies')).items
  } catch { /* 暂时无法读取时，保留当前显示并在下次重试。 */ }
  finally { polling = false }
}
onMounted(() => { refresh(); pollTimer = setInterval(() => { void pollProgress() }, 5000) })
onUnmounted(() => { if (pollTimer) clearInterval(pollTimer) })
</script>

<template>
  <section class="proxy-panel">
    <div class="proxy-header"><div><h2>代理池</h2><p>支持 HTTP、HTTPS、SOCKS4 和 SOCKS5，供 B 站作者、视频详情、短链和视频列表拉取使用。</p></div><button class="proxy-button" type="button" :disabled="busy || !!checking" @click="refresh">刷新</button></div>
    <p class="proxy-route">{{ routing }}</p>
    <details v-if="measurementDetails" class="proxy-error"><summary>查看测速异常详情</summary><pre>{{ measurementDetails }}</pre></details>
    <form class="proxy-config" @submit.prevent="saveConfig">
      <label><input v-model="config.enabled" type="checkbox">启用代理池</label>
      <label><input v-model="config.scheduled" type="checkbox">定期测速</label>
      <label>检测间隔（分钟）<input v-model.number="config.interval_minutes" type="number" min="5" max="1440" step="1" required></label>
      <label>单请求并行代理<input v-model.number="config.proxy_parallel" type="number" min="1" step="1" required></label>
      <label>全局代理并发槽位<input v-model.number="config.proxy_global_slots" type="number" min="1" step="1" required></label>
      <label>视频列表线程数<input v-model.number="config.yt_dlp_workers" type="number" min="1" step="1" required></label>
      <label>代理测速并发数<input v-model.number="config.measurement_concurrency" type="number" min="1" step="1" required></label>
      <label>SCDN 每次获取数量<input v-model.number="config.subscription_fetch_count" type="number" min="1" max="20" step="1" required></label>
      <button class="proxy-button proxy-primary" type="submit" :disabled="busy || !!checking">保存设置</button>
    </form>
    <p class="proxy-help">所有代理不可用时自动直连。经代理的 HTTPS 连接不校验证书。导入的代理凭据不会在列表中显示，请同时备份持久化日志卷与数据库。</p>
    <form class="proxy-import" @submit.prevent="importList">
      <div class="proxy-import-toolbar">
        <label for="proxy-import-scheme">裸地址默认协议</label>
        <select id="proxy-import-scheme" v-model="importScheme" :disabled="busy">
          <option value="http">HTTP</option><option value="https">HTTPS</option><option value="socks4">SOCKS4</option><option value="socks5">SOCKS5</option>
        </select>
      </div>
      <label>批量导入，每行一个代理<textarea v-model="input" :disabled="busy" rows="6" maxlength="200000" placeholder="127.0.0.1:1080&#10;192.0.2.15:1080&#10;socks5://user:password@proxy.example:1080" autocomplete="off" spellcheck="false"></textarea></label>
      <p class="proxy-help">未带协议前缀的每一行会自动添加所选协议。已有完整代理地址会保留原样。测速先使用所选协议，失败后依次回退尝试 SOCKS5、SOCKS4、HTTPS、HTTP 的其余协议。支持多行粘贴，新增代理通过 B 站连通性测速后才会导入。</p>
      <button class="proxy-button proxy-primary" type="submit" :disabled="busy || !!checking">导入代理</button>
      <div v-if="importProgress" class="import-progress" role="status" aria-live="polite">
        <div class="import-progress-heading"><strong>{{ importProgress.status === 'complete' ? '导入完成' : importProgress.status === 'failed' ? '导入失败' : importProgress.stage === 'testing' ? '正在测速代理' : importProgress.stage === 'saving' ? '正在保存结果' : '正在准备导入' }}</strong><span v-if="importProgress.total">{{ importProgress.done }} / {{ importProgress.total }}</span></div>
        <progress :value="importProgress.total ? Math.min(100, Math.round(importProgress.done / importProgress.total * 100)) : importProgress.status === 'complete' ? 100 : 0" max="100"></progress>
        <p>新增 {{ importProgress.imported }} · 已存在 {{ importProgress.duplicate }} · 测速失败 {{ importProgress.failed }} · 格式无效 {{ importProgress.invalid }}<span v-if="importProgress.error"> · {{ importProgress.error }}</span></p>
      </div>
    </form>
    <details v-if="results.length" class="import-results"><summary>导入结果 · 新增 {{ importProgress?.imported ?? 0 }}，已存在 {{ importProgress?.duplicate ?? 0 }}，失败 {{ (importProgress?.failed ?? 0) + (importProgress?.invalid ?? 0) }}</summary><div class="import-results-scroll" role="region" aria-label="代理导入结果"><ul><li v-for="r in results" :key="r.line">第 {{ r.line }} 行 · {{ r.status === 'imported' ? '已导入' : r.status === 'duplicate' ? '已存在' : r.status === 'failed' ? '测速未通过' : '格式无效' }} {{ r.display }} {{ r.message?.split('\n')[0] }}<details v-if="r.message?.includes('\n')"><summary>查看完整异常</summary><pre>{{ r.message }}</pre></details></li></ul></div></details>
    <section class="subscription-section">
      <h3>代理订阅</h3>
      <p class="proxy-help">订阅可返回每行一个代理地址，或返回包含 data.proxies 数组的 JSON。每个地址先按订阅指定协议测速，失败后依次回退尝试 SOCKS5、SOCKS4、HTTPS、HTTP 的其余协议。只有 B 站测速通过的协议会导入。启用后按间隔自动更新，也可手动更新。订阅列表完整显示已保存的链接。</p>
      <form class="subscription-form" @submit.prevent="addSubscription">
        <label>订阅链接<input v-model="subscriptionUrl" type="url" maxlength="4096" placeholder="https://example.com/subscription" autocomplete="off" required></label>
        <label>更新间隔（分钟）<input v-model.number="subscriptionInterval" type="number" min="5" max="10080" step="1" required></label>
        <button class="proxy-button proxy-primary" type="submit" :disabled="busy || !!checking">添加订阅</button>
      </form>
      <div v-if="subscriptions.length" class="proxy-table"><table><thead><tr><th>订阅</th><th>状态与最近结果</th><th>更新间隔（分钟）</th><th>操作</th></tr></thead><tbody>
        <tr v-for="item in subscriptions" :key="item.id"><td class="subscription-url">{{ item.url }}</td><td>{{ item.enabled ? '已启用' : '已停用' }}<small v-if="item.lease_until && new Date(item.lease_until).getTime() > Date.now()">正在更新 · {{ item.progress_done }} / {{ item.progress_total || '待获取' }} · 失败 {{ item.progress_failed }}</small><small v-else>{{ item.last_result }}</small><small v-if="item.last_update">{{ new Date(item.last_update).toLocaleString('zh-CN') }}</small></td><td><input v-model.number="item.interval_minutes" type="number" min="5" max="10080" step="1" aria-label="更新间隔（分钟）"></td><td class="proxy-actions"><button class="proxy-button" type="button" :disabled="busy || !!checking || item.interval_minutes < 5 || item.interval_minutes > 10080" @click="saveSubscription(item)">保存间隔</button><button class="proxy-button proxy-primary" type="button" :disabled="busy || !!checking || !!refreshingSubscription || !!(item.lease_until && new Date(item.lease_until).getTime() > Date.now())" @click="refreshSubscription(item)">{{ refreshingSubscription === item.id ? '更新中…' : '立即更新' }}</button><button class="proxy-button" type="button" :disabled="busy || !!checking" @click="saveSubscription(item, !item.enabled)">{{ item.enabled ? '停用' : '启用' }}</button><button class="proxy-button proxy-danger" type="button" :disabled="busy || !!checking" @click="removeSubscription(item)">删除</button></td></tr>
      </tbody></table></div><p v-else class="proxy-help">暂无订阅。</p>
      <div v-if="subscriptionProgress" class="subscription-progress" role="status"><strong v-if="subscriptionProgress.stage === 'complete'">{{ subscriptionProgress.message }}</strong><strong v-else-if="subscriptionProgress.total !== undefined">测速进度 {{ subscriptionProgress.done }} / {{ subscriptionProgress.total }}，失败 {{ subscriptionProgress.failed }}</strong><strong v-else>{{ subscriptionProgress.message }}</strong><ul><li v-for="(entry, index) in subscriptionResults" :key="index">{{ entry.display }} · <template v-if="entry.status === 'ok'">可用 {{ entry.latency_ms }} ms</template><template v-else>未通过 {{ entry.message?.split('\n')[0] }}<details v-if="entry.message?.includes('\n')"><summary>查看完整异常</summary><pre>{{ entry.message }}</pre></details></template></li></ul></div>
    </section>
    <div class="proxy-table"><table><thead><tr><th>代理</th><th>状态</th><th>测速延迟</th><th>排序延迟</th><th>最近检测</th><th>操作</th></tr></thead><tbody><tr v-for="item in items" :key="item.id"><td>{{ item.display }}</td><td>{{ !item.enabled ? '已停用' : item.status === 'ok' ? '可用' : item.status === 'failed' ? '不可用' : '未检测' }}<small v-if="item.error">{{ item.error.split('\n')[0] }}</small><details v-if="item.error.includes('\n')"><summary>查看完整异常</summary><pre>{{ item.error }}</pre></details></td><td>{{ item.latency_ms === null ? '—' : item.latency_ms + ' ms' }}</td><td>{{ item.rank_latency_ms === null ? '—' : item.rank_latency_ms + ' ms' }}<small>已使用 {{ item.usage_count }} 次<span v-if="item.last_request_ms !== null"> · 最近 {{ item.last_request_ms }} ms</span><span v-if="item.consecutive_failures"> · 连续失败 {{ item.consecutive_failures }} 次</span></small></td><td>{{ item.checked_at ? new Date(item.checked_at).toLocaleString('zh-CN') : '—' }}</td><td class="proxy-actions"><button class="proxy-button proxy-primary" type="button" :disabled="busy || !!checking" @click="check(item)">{{ checking === item.id ? '测速中…' : '测速' }}</button><button class="proxy-button" type="button" :disabled="busy || !!checking" @click="toggle(item)">{{ item.enabled ? '停用' : '启用' }}</button><button class="proxy-button proxy-danger" type="button" :disabled="busy || !!checking" @click="remove(item)">删除</button></td></tr></tbody></table><p v-if="!items.length">暂无代理。</p></div>
  </section>
</template>

<style scoped>
.subscription-progress { margin-top: 12px; padding: 12px; background: #edf6fa; font-size: 12px; }.subscription-progress ul { margin: 8px 0 0; padding-left: 18px; }.subscription-progress li, details li { margin-top: 4px; white-space: pre-wrap; overflow-wrap: anywhere; }.proxy-panel pre { max-width: min(80vw, 700px); max-height: 300px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }.proxy-table td small { max-width: 560px; white-space: pre-wrap; overflow-wrap: anywhere; }
.subscription-section { margin-top: 24px; padding-top: 12px; border-top: 1px solid #dce7eb; }.subscription-section h3 { font-size: 14px; }.subscription-form { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; }.subscription-form label { display: grid; gap: 7px; font-size: 12px; font-weight: 700; }.subscription-form label:first-child { flex: 1; min-width: 220px; }.subscription-form input { padding: 8px; border: 1px solid #80949c; border-radius: 4px; }.subscription-form input[type=number], td input[type=number] { width: 86px; }
.proxy-panel { padding: 24px; border: 2px solid #171717; border-radius: 9px; background: white; box-shadow: 4px 4px #171717; color: #171717; }
.proxy-header, .proxy-config, .proxy-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }.proxy-header { justify-content: space-between; }.proxy-actions { gap: 7px; }.proxy-header h2 { margin: 0; font-size: 16px; }.proxy-header p, .proxy-help { color: #536a74; font-size: 12px; line-height: 1.6; }.proxy-route, .proxy-notice { padding: 10px; background: #e1f6ff; font-size: 12px; }.proxy-error { padding: 10px; background: #fff1f1; color: #a32630; }.proxy-config, .proxy-import { margin: 16px 0; }.proxy-config label { display: flex; align-items: center; gap: 6px; font-size: 12px; }.proxy-config input[type=number] { width: 80px; }.proxy-import label { display: grid; gap: 8px; font-size: 12px; font-weight: 700; }.proxy-import-toolbar { display: flex; align-items: center; gap: 10px; margin-bottom: 12px; color: #536a74; font-size: 12px; font-weight: 700; }.proxy-import-toolbar select { min-width: 110px; padding: 7px 9px; border: 2px solid #171717; border-radius: 4px; background: #fff; box-shadow: 2px 2px #171717; color: #171717; font: inherit; font-weight: 700; }.proxy-import textarea { width: 100%; padding: 10px; border: 2px solid #171717; border-radius: 5px; background: #fbfeff; color: #171717; font: 13px/1.6 ui-monospace,Consolas,monospace; resize: vertical; } .proxy-button { min-height: 34px; padding: 7px 11px; border: 2px solid #171717; border-radius: 5px; background: #fff; box-shadow: 2px 2px #171717; color: #171717; font: inherit; font-size: 12px; font-weight: 750; cursor: pointer; transition: transform .12s ease, box-shadow .12s ease, background-color .12s ease; }
.proxy-button:hover:not(:disabled) { transform: translate(-1px,-1px); box-shadow: 3px 3px #171717; background: #edfaff; }
.proxy-button:active:not(:disabled) { transform: translate(1px,1px); box-shadow: 1px 1px #171717; }
.proxy-button.proxy-primary { background: #a9e7fa; font-weight: 850; }
.proxy-button.proxy-primary:hover:not(:disabled) { background: #81d7f2; }
.proxy-button.proxy-danger { background: #fff0f0; color: #9b2631; }
.proxy-button.proxy-danger:hover:not(:disabled) { background: #ffdede; }
.proxy-button:focus-visible, .proxy-import-toolbar select:focus-visible, .proxy-import textarea:focus-visible { outline: 3px solid #1684a7; outline-offset: 2px; }
.proxy-button:disabled { opacity: .5; cursor: default; transform: none; box-shadow: 1px 1px #87969b; }
.proxy-actions { gap: 7px; }
.import-progress { display: grid; gap: 8px; max-width: 560px; margin-top: 14px; padding: 12px; border: 2px solid #171717; border-radius: 6px; background: #edfaff; box-shadow: 3px 3px #171717; font-size: 12px; }
.import-progress-heading { display: flex; justify-content: space-between; gap: 12px; }.import-progress-heading span, .import-progress p { color: #536a74; }.import-progress p { margin: 0; line-height: 1.5; }
.import-progress progress { width: 100%; height: 13px; overflow: hidden; border: 1px solid #171717; border-radius: 99px; accent-color: #31b8df; }
.import-results { margin-top: 12px; }.import-results summary { cursor: pointer; font-size: 12px; font-weight: 750; }.import-results-scroll { max-height: 220px; margin-top: 8px; overflow: auto; overscroll-behavior: contain; padding: 8px 12px; border: 1px solid #bdd6de; border-radius: 5px; background: #fbfeff; }.import-results-scroll ul { margin: 0; padding-left: 18px; }.import-results-scroll li { margin: 5px 0; overflow-wrap: anywhere; }
.proxy-table { overflow-x: auto; margin-top: 16px; } table { width: 100%; border-collapse: collapse; text-align: left; font-size: 12px; } th,td { padding: 10px; border-bottom: 1px solid #dce7eb; white-space: nowrap; } th { background: #edf6fa; } td small { display: block; color: #a32630; } details { font-size: 12px; }
.subscription-url {min-width:220px; max-width:560px; white-space:normal; overflow-wrap:anywhere; user-select:text; font-family:var(--mono); font-size:12px;}
</style>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { request } from '../utils/api'
import { watchToast } from '../utils/toast'

type ProxyItem = {id: string; display: string; enabled: boolean; status: string; latency_ms: number | null; checked_at: string | null; error: string; rank_latency_ms: number | null; usage_count: number; consecutive_failures: number; last_request_ms: number | null; last_used_at: string | null}
type ProxyConfig = {enabled: boolean; scheduled: boolean; interval_minutes: number}
type Subscription = {id: string; display: string; enabled: boolean; interval_minutes: number; last_update: string | null; last_result: string; next_update: string | null; lease_until: string | null; progress_total: number; progress_done: number; progress_failed: number}
type ImportResult = {line: number; status: string; display?: string; message?: string}
type SubscriptionEvent = {stage: string; done?: number; total?: number; failed?: number; display?: string; status?: string; latency_ms?: number | null; message?: string; ok?: boolean}
const config = ref<ProxyConfig>({enabled: false, scheduled: false, interval_minutes: 60})
const items = ref<ProxyItem[]>([])
const routing = ref('')
const input = ref('')
const subscriptionUrl = ref('')
const subscriptionInterval = ref(60)
const subscriptions = ref<Subscription[]>([])
const results = ref<ImportResult[]>([])
const busy = ref(false)
const importProgress = ref('')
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
async function importList() {
  if (!input.value.trim()) { error.value = '请填写 SOCKS5 地址。'; return }
  await operation(async () => {
    const lines = input.value.split(/\r?\n/)
    results.value = []
    try {
      for (let offset = 0; offset < lines.length; offset += 40) {
        const batch = lines.slice(offset, offset + 40)
        if (!batch.some(line => line.trim())) continue
        importProgress.value = `正在测速和导入，第 ${offset + 1}–${Math.min(offset + 40, lines.length)} 行，共 ${lines.length} 行`
        const data = await request<{results: ImportResult[]}>('/system/proxies/import', 'POST', {text: batch.join('\n')})
        results.value.push(...data.results.map(result => ({...result, line: result.line + offset})))
      }
      input.value = ''
      notice.value = `已导入 ${results.value.filter(r => r.status === 'imported').length} 条，${results.value.filter(r => r.status === 'failed').length} 条测速未通过。`
    } catch (cause) {
      try { await reload() } catch { /* 保留原始错误，已完成的批次可重新提交去重。 */ }
      throw cause
    } finally { importProgress.value = '' }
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
            if (event.ok) notice.value = event.message || '订阅更新完成。'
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
    <div class="proxy-header"><div><h2>SOCKS5 代理池</h2><p>供 B 站作者、视频详情、短链和视频列表拉取使用。</p></div><button type="button" :disabled="busy || !!checking" @click="refresh">刷新</button></div>
    <p class="proxy-route">{{ routing }}</p>
    <details v-if="measurementDetails" class="proxy-error"><summary>查看测速异常详情</summary><pre>{{ measurementDetails }}</pre></details>
    <form class="proxy-config" @submit.prevent="saveConfig">
      <label><input v-model="config.enabled" type="checkbox">启用代理池</label>
      <label><input v-model="config.scheduled" type="checkbox">定期测速</label>
      <label>检测间隔（分钟）<input v-model.number="config.interval_minutes" type="number" min="5" max="1440" step="1" required></label>
      <button type="submit" :disabled="busy || !!checking">保存设置</button>
    </form>
    <p class="proxy-help">所有代理不可用时自动直连。导入的代理凭据不会在列表中显示，请同时备份持久化日志卷与数据库。</p>
    <form class="proxy-import" @submit.prevent="importList"><label>批量导入，每行一个 SOCKS5 地址<textarea v-model="input" :disabled="busy" rows="4" maxlength="200000" placeholder="socks5://host:port&#10;socks5://username:password@host:port" autocomplete="off"></textarea></label><p class="proxy-help">新增代理需先通过 B 站连通性测速，未通过的不会导入。</p><button type="submit" :disabled="busy || !!checking">导入代理</button><p v-if="importProgress" role="status">{{ importProgress }}</p></form>
    <details v-if="results.length"><summary>导入结果（{{ results.length }} 条）</summary><ul><li v-for="r in results" :key="r.line">第 {{ r.line }} 行 · {{ r.status === 'imported' ? '已导入' : r.status === 'duplicate' ? '已存在' : r.status === 'failed' ? '测速未通过' : '格式无效' }} {{ r.display }} {{ r.message?.split('\n')[0] }}<details v-if="r.message?.includes('\n')"><summary>查看完整异常</summary><pre>{{ r.message }}</pre></details></li></ul></details>
    <section class="subscription-section">
      <h3>代理订阅</h3>
      <p class="proxy-help">订阅须直接返回每行一个 SOCKS5 地址。新增代理测速通过后才会导入。启用后按间隔自动更新，也可手动更新。订阅链接中的路径和参数不会显示。</p>
      <form class="subscription-form" @submit.prevent="addSubscription">
        <label>订阅链接<input v-model="subscriptionUrl" type="url" maxlength="4096" placeholder="https://example.com/subscription" autocomplete="off" required></label>
        <label>更新间隔（分钟）<input v-model.number="subscriptionInterval" type="number" min="5" max="10080" step="1" required></label>
        <button type="submit" :disabled="busy || !!checking">添加订阅</button>
      </form>
      <div v-if="subscriptions.length" class="proxy-table"><table><thead><tr><th>订阅</th><th>状态与最近结果</th><th>更新间隔（分钟）</th><th>操作</th></tr></thead><tbody>
        <tr v-for="item in subscriptions" :key="item.id"><td>{{ item.display }}</td><td>{{ item.enabled ? '已启用' : '已停用' }}<small v-if="item.lease_until && new Date(item.lease_until).getTime() > Date.now()">正在更新 · {{ item.progress_done }} / {{ item.progress_total || '待获取' }} · 失败 {{ item.progress_failed }}</small><small v-else>{{ item.last_result }}</small><small v-if="item.last_update">{{ new Date(item.last_update).toLocaleString('zh-CN') }}</small></td><td><input v-model.number="item.interval_minutes" type="number" min="5" max="10080" step="1" aria-label="更新间隔（分钟）"></td><td class="proxy-actions"><button type="button" :disabled="busy || !!checking || item.interval_minutes < 5 || item.interval_minutes > 10080" @click="saveSubscription(item)">保存间隔</button><button type="button" :disabled="busy || !!checking || !!refreshingSubscription || !!(item.lease_until && new Date(item.lease_until).getTime() > Date.now())" @click="refreshSubscription(item)">{{ refreshingSubscription === item.id ? '更新中…' : '立即更新' }}</button><button type="button" :disabled="busy || !!checking" @click="saveSubscription(item, !item.enabled)">{{ item.enabled ? '停用' : '启用' }}</button><button type="button" :disabled="busy || !!checking" @click="removeSubscription(item)">删除</button></td></tr>
      </tbody></table></div><p v-else class="proxy-help">暂无订阅。</p>
      <div v-if="subscriptionProgress" class="subscription-progress" role="status"><strong v-if="subscriptionProgress.stage === 'complete'">{{ subscriptionProgress.message }}</strong><strong v-else-if="subscriptionProgress.total !== undefined">测速进度 {{ subscriptionProgress.done }} / {{ subscriptionProgress.total }}，失败 {{ subscriptionProgress.failed }}</strong><strong v-else>{{ subscriptionProgress.message }}</strong><ul><li v-for="(entry, index) in subscriptionResults" :key="index">{{ entry.display }} · <template v-if="entry.status === 'ok'">可用 {{ entry.latency_ms }} ms</template><template v-else>未通过 {{ entry.message?.split('\n')[0] }}<details v-if="entry.message?.includes('\n')"><summary>查看完整异常</summary><pre>{{ entry.message }}</pre></details></template></li></ul></div>
    </section>
    <div class="proxy-table"><table><thead><tr><th>代理</th><th>状态</th><th>测速延迟</th><th>排序延迟</th><th>最近检测</th><th>操作</th></tr></thead><tbody><tr v-for="item in items" :key="item.id"><td>{{ item.display }}</td><td>{{ !item.enabled ? '已停用' : item.status === 'ok' ? '可用' : item.status === 'failed' ? '不可用' : '未检测' }}<small v-if="item.error">{{ item.error.split('\n')[0] }}</small><details v-if="item.error.includes('\n')"><summary>查看完整异常</summary><pre>{{ item.error }}</pre></details></td><td>{{ item.latency_ms === null ? '—' : item.latency_ms + ' ms' }}</td><td>{{ item.rank_latency_ms === null ? '—' : item.rank_latency_ms + ' ms' }}<small>已使用 {{ item.usage_count }} 次<span v-if="item.last_request_ms !== null"> · 最近 {{ item.last_request_ms }} ms</span><span v-if="item.consecutive_failures"> · 连续失败 {{ item.consecutive_failures }} 次</span></small></td><td>{{ item.checked_at ? new Date(item.checked_at).toLocaleString('zh-CN') : '—' }}</td><td class="proxy-actions"><button type="button" :disabled="busy || !!checking" @click="check(item)">{{ checking === item.id ? '测速中…' : '测速' }}</button><button type="button" :disabled="busy || !!checking" @click="toggle(item)">{{ item.enabled ? '停用' : '启用' }}</button><button type="button" :disabled="busy || !!checking" @click="remove(item)">删除</button></td></tr></tbody></table><p v-if="!items.length">暂无代理。</p></div>
  </section>
</template>

<style scoped>
.subscription-progress { margin-top: 12px; padding: 12px; background: #edf6fa; font-size: 12px; }.subscription-progress ul { margin: 8px 0 0; padding-left: 18px; }.subscription-progress li, details li { margin-top: 4px; white-space: pre-wrap; overflow-wrap: anywhere; }.proxy-panel pre { max-width: min(80vw, 700px); max-height: 300px; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; }.proxy-table td small { max-width: 560px; white-space: pre-wrap; overflow-wrap: anywhere; }
.subscription-section { margin-top: 24px; padding-top: 12px; border-top: 1px solid #dce7eb; }.subscription-section h3 { font-size: 14px; }.subscription-form { display: flex; flex-wrap: wrap; align-items: end; gap: 10px; }.subscription-form label { display: grid; gap: 7px; font-size: 12px; font-weight: 700; }.subscription-form label:first-child { flex: 1; min-width: 220px; }.subscription-form input { padding: 8px; border: 1px solid #80949c; border-radius: 4px; }.subscription-form input[type=number], td input[type=number] { width: 86px; }
.proxy-panel { padding: 24px; border: 2px solid #171717; border-radius: 9px; background: white; box-shadow: 4px 4px #171717; color: #171717; }
.proxy-header, .proxy-config, .proxy-actions { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }.proxy-header { justify-content: space-between; }.proxy-header h2 { margin: 0; font-size: 16px; }.proxy-header p, .proxy-help { color: #536a74; font-size: 12px; line-height: 1.6; }.proxy-route, .proxy-notice { padding: 10px; background: #e1f6ff; font-size: 12px; }.proxy-error { padding: 10px; background: #fff1f1; color: #a32630; }.proxy-config, .proxy-import { margin: 16px 0; }.proxy-config label { display: flex; align-items: center; gap: 6px; font-size: 12px; }.proxy-config input[type=number] { width: 80px; }.proxy-import label { display: grid; gap: 8px; font-size: 12px; font-weight: 700; }.proxy-import textarea { width: 100%; padding: 10px; border: 1px solid #80949c; border-radius: 4px; resize: vertical; }.proxy-import button { margin-top: 10px; } button { padding: 7px 10px; border: 2px solid #171717; border-radius: 4px; background: #fff; box-shadow: 2px 2px #171717; color: #171717; font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; } button:disabled { opacity: .5; cursor: default; }.proxy-table { overflow-x: auto; margin-top: 16px; } table { width: 100%; border-collapse: collapse; text-align: left; font-size: 12px; } th,td { padding: 10px; border-bottom: 1px solid #dce7eb; white-space: nowrap; } th { background: #edf6fa; } td small { display: block; color: #a32630; } details { font-size: 12px; }
</style>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import RuntimeLogJson from './RuntimeLogJson.vue'

interface HTTPBody {
  text: string; encoding: string; observed_bytes: number; captured_bytes: number
  limit_bytes: number; complete: boolean; truncated: boolean; note?: string | null
}
interface HTTPTransaction {
  method: string; url: string; detailed_logging?: boolean; request_headers?: string; request_body?: HTTPBody | null
  status?: number; duration_ms?: number; response_headers?: string; response_body?: HTTPBody | null
  exception?: string
}
export interface RuntimeLog { id: string; time: string; level: string; logger: string; message: string; request_id: string | null; details?: string | null; http?: HTTPTransaction | null }

const props = defineProps<{ entry: RuntimeLog }>()
const isSkillFailure = computed(() => props.entry.message === 'Skill 错误访问')
const activeTab = ref<'request' | 'response'>(isSkillFailure.value ? 'request' : 'response')
const raw = ref(false)
const copyStatus = ref('')
watch(() => props.entry.id, () => {
  copyStatus.value = ''; raw.value = false
  activeTab.value = isSkillFailure.value ? 'request' : 'response'
})
const http = computed(() => props.entry.http)
const selectedBody = computed(() => activeTab.value === 'request' ? http.value?.request_body : http.value?.response_body)
const headersText = computed(() => (activeTab.value === 'request' ? http.value?.request_headers : http.value?.response_headers) || '')
function parseJSON(text: string): { valid: boolean; value: unknown } {
  try { return { valid: true, value: JSON.parse(text) } }
  catch { return { valid: false, value: text } }
}
const headers = computed(() => {
  const parsed = parseJSON(headersText.value)
  if (Array.isArray(parsed.value) && parsed.value.every(pair => Array.isArray(pair) && pair.length === 2)) {
    return parsed.value.map(pair => [String(pair[0]), String(pair[1])])
  }
  if (parsed.valid && parsed.value !== null && typeof parsed.value === 'object') {
    return Object.entries(parsed.value).map(([key, value]) => [key, String(value)])
  }
  return null
})
const query = computed(() => {
  try { return Array.from(new URL(http.value?.url || '', 'http://localhost').searchParams.entries()) }
  catch { return [] }
})
const captureNotes: Record<string, string> = {
  'Only bytes consumed by the application are captured. Unread request bodies are not drained.': '仅采集应用实际读取的请求正文，不会为日志主动读取剩余正文。',
  'STREAMING response: metadata only, body not collected': '流式响应仅记录元数据，不采集正文。',
  'FILE response: metadata only, file not opened for logging': '文件响应仅记录元数据，不会为日志打开文件。',
  'STREAMING request body not read for logging': '不会为日志读取流式请求正文。',
  'STREAMING response: metadata only': '流式响应仅记录元数据，不采集正文。',
  'Only bytes read by yt-dlp are captured.': '仅采集 yt-dlp 实际读取的正文。',
}
const body = computed(() => {
  const value = selectedBody.value
  if (!value) return value
  const contentLengths = headers.value?.filter(([key]) => key?.toLowerCase() === 'content-length') || []
  const knownEmpty = activeTab.value === 'request' && value.captured_bytes === 0 && value.observed_bytes === 0 && !value.text
    && contentLengths.length > 0 && contentLengths.every(([, length]) => length?.trim() === '0')
    && !headers.value?.some(([key]) => key?.toLowerCase() === 'transfer-encoding')
  return { ...value, complete: value.complete || knownEmpty,
    truncated: value.observed_bytes > value.captured_bytes && value.captured_bytes === value.limit_bytes,
    note: knownEmpty ? null : value.note ? captureNotes[value.note] || value.note : null }
})
const contentType = computed(() => headers.value?.find(([key]) => key?.toLowerCase() === 'content-type')?.[1] || '')
const parsedBody = computed(() => {
  if (!body.value || body.value.encoding !== 'utf-8' || !body.value.complete || body.value.truncated) return { valid: false, value: null }
  return parseJSON(body.value.text)
})
const formBody = computed(() => body.value?.encoding === 'utf-8' && body.value.complete && !body.value.truncated && contentType.value.includes('application/x-www-form-urlencoded')
  ? Array.from(new URLSearchParams(body.value.text).entries()) : null)
const legacy = computed(() => parseJSON(props.entry.details || ''))
const detailFields = computed(() => legacy.value.valid && legacy.value.value !== null && typeof legacy.value.value === 'object' && !Array.isArray(legacy.value.value)
  ? legacy.value.value as Record<string, unknown> : {})
const reason = computed(() => typeof detailFields.value.reason === 'string' ? detailFields.value.reason
  : props.entry.details?.match(/^reason=([^\r\n]+)$/)?.[1] || '')
const reasonLabels: Record<string, string> = {
  signing_unconfigured: '未配置签名密钥', token_invalid: '令牌无效', token_not_found: '令牌不存在',
  token_expired: '令牌已过期', task_missing_or_changed: '任务不存在或已变更', task_instruction_empty: '任务指令为空',
  client_headers_unrecognized: '客户端请求头未通过识别', browser_guidance: '浏览器访问，已返回引导页面',
  database_failed: '数据库访问失败', skill_processing_failed: 'Skill 处理失败',
}
const reasonLabel = computed(() => reasonLabels[reason.value.split(':')[0] || '']
  || (/^http_\d{3}$/.test(reason.value) ? 'HTTP 请求失败' : '未识别的访问判定原因'))
const status = computed(() => http.value?.status ?? (typeof detailFields.value.status === 'number' ? detailFields.value.status : undefined))
const statusClass = computed(() => !status.value ? 'pending' : status.value >= 400 ? 'failed' : status.value >= 300 ? 'redirect' : 'success')
const missingBody = computed(() => http.value?.detailed_logging === false
  ? '已关闭详细日志，未采集正文。'
  : isSkillFailure.value
    ? activeTab.value === 'request' ? 'Skill 专用日志不采集请求正文，仅保留原始请求头及异常（如有）。'
      : 'Skill 专用日志不采集响应头和响应正文，不能据此判断实际响应为空。'
    : '未采集正文，不能据此判断实际正文为空。')
async function copyDetails() {
  try {
    await navigator.clipboard.writeText(JSON.stringify(props.entry, null, 2))
    copyStatus.value = '已复制完整日志'
  } catch { copyStatus.value = '复制失败，请手动选择文本复制' }
}
</script>

<template>
  <div class="log-details">
    <div class="detail-toolbar">
      <div class="transaction-title">
        <template v-if="http">
          <strong class="method">{{ http.method }}</strong>
          <span class="status" :class="statusClass">HTTP 状态 {{ status ?? '未记录' }}</span>
          <span class="duration">{{ http.duration_ms ?? '—' }} ms</span>
        </template>
        <strong v-else>日志详情</strong>
      </div>
      <div class="actions"><span role="status">{{ copyStatus }}</span><button type="button" @click="raw = !raw">{{ raw ? '结构化查看' : '查看原文' }}</button><button type="button" @click="copyDetails">复制完整日志</button></div>
    </div>
    <div v-if="http" class="request-url">{{ http.url }}</div>
    <div class="context"><span>{{ entry.time }}</span><span>{{ entry.logger }}</span><span v-if="entry.request_id">请求 ID {{ entry.request_id }}</span></div>
    <pre v-if="raw" class="raw-content">{{ JSON.stringify(entry, null, 2) }}</pre>
    <template v-else-if="http">
      <section v-if="isSkillFailure || entry.details" class="panel">
        <h2>{{ isSkillFailure ? 'Skill 访问判定' : '日志详情' }}</h2>
        <p v-if="reason">{{ reasonLabel }} <code>{{ reason }}</code></p>
        <p v-else-if="isSkillFailure" class="empty">未记录访问判定原因</p>
        <template v-if="!isSkillFailure"><RuntimeLogJson v-if="legacy.valid" :value="legacy.value" /><pre v-else>{{ entry.details }}</pre></template>
        <p v-if="isSkillFailure" class="empty">Skill 专用日志不采集响应头和响应正文，不能据此判断实际响应为空。</p>
      </section>
      <section v-if="http.exception" class="panel exception"><h2>{{ http.detailed_logging === false ? '异常摘要' : '异常堆栈' }}</h2><pre>{{ http.exception }}</pre></section>
      <p v-if="http.detailed_logging === false" class="panel empty">该请求已关闭详细日志，仅记录 HTTP 摘要及异常类型。</p>
      <nav class="tabs" aria-label="HTTP 详情">
        <button type="button" :aria-pressed="activeTab === 'request'" @click="activeTab = 'request'">请求</button>
        <button type="button" :aria-pressed="activeTab === 'response'" @click="activeTab = 'response'">响应</button>
      </nav>
      <section v-if="activeTab === 'request' && query.length" class="panel">
        <h2>查询参数 <span>{{ query.length }} 项</span></h2>
        <table><tbody><tr v-for="([key, value], index) in query" :key="index"><th scope="row">{{ key }}</th><td>{{ value }}</td></tr></tbody></table>
      </section>
      <details class="panel headers">
        <summary>{{ activeTab === 'request' ? '请求头' : '响应头' }} <span>{{ headers ? `${headers.length} 项` : '原始文本' }}</span></summary>
        <table v-if="headers?.length"><tbody><tr v-for="([key, value], index) in headers" :key="index"><th scope="row">{{ key }}</th><td>{{ value }}</td></tr></tbody></table>
        <pre v-else-if="headersText">{{ headersText }}</pre><p v-else class="empty">{{ http.detailed_logging === false ? '已关闭详细日志，未采集头信息。' : isSkillFailure && activeTab === 'response' ? 'Skill 专用日志不采集响应头。' : '未采集头信息' }}</p>
      </details>
      <section class="panel body-panel">
        <h2>{{ activeTab === 'request' ? '请求正文' : '响应正文' }} <span>{{ contentType || '未提供内容类型' }}</span></h2>
        <div v-if="body" class="body-meta"><span>{{ body.encoding }}</span><span>已采集 {{ body.captured_bytes }} B / 已观察 {{ body.observed_bytes }} B</span><span v-if="body.complete && !body.truncated">完整</span></div>
        <p v-if="body?.truncated" class="warning">正文超过采集上限 {{ body.limit_bytes }} B，已截断，以下保留已采集片段。</p>
        <p v-if="body && !body.complete" class="warning">{{ activeTab === 'request' ? '应用未读取或未完整读取请求正文，无法确认完整内容。' : '响应正文未完整采集，无法确认完整内容。' }}</p>
        <p v-if="body?.note" class="warning">{{ body.note }}</p>
        <p v-if="!body" class="empty">{{ missingBody }}</p>
        <p v-else-if="!body.text" class="empty">{{ body.complete && !body.truncated ? '正文为空' : '未采集到正文内容' }}</p>
        <RuntimeLogJson v-else-if="parsedBody.valid" :value="parsedBody.value" />
        <table v-else-if="formBody"><tbody><tr v-for="([key, value], index) in formBody" :key="index"><th scope="row">{{ key }}</th><td>{{ value }}</td></tr></tbody></table>
        <pre v-else>{{ body.text }}</pre>
      </section>
    </template>
    <section v-else class="panel"><RuntimeLogJson v-if="legacy.valid" :value="legacy.value" /><pre v-else>{{ entry.details || entry.message }}</pre></section>
  </div>
</template>

<style scoped>
.log-details { box-sizing: border-box; width: min(1100px, 78vw); margin: 8px 0 14px; border: 1px solid #334155; border-radius: 8px; background: #111923; color: #d1d9e6; white-space: normal; font: 12px/1.7 'Cascadia Mono', Consolas, monospace; overflow: hidden; }
.detail-toolbar { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; padding: 12px 16px; background: #1b2635; }
.transaction-title, .actions { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; }
.method { color: #7dcfff; font-size: 13px; }
.status { padding: 1px 8px; border-radius: 4px; font-weight: 700; }
.success { color: #97dcad; background: #244032; }.failed { color: #ffabab; background: #492b35; }.redirect { color: #e8cc8c; background: #443b26; }.pending { color: #a8b4c6; background: #333e4f; }
.duration, [role="status"], .context, h2 span, summary span, .body-meta { color: #92a1b7; }
button { padding: 4px 10px; border: 1px solid #45556c; border-radius: 4px; background: #253349; color: #dce5f3; font: inherit; cursor: pointer; }
button:hover { background: #344863; }button:focus-visible, summary:focus-visible { outline: 2px solid #7dcfff; outline-offset: 2px; }
.request-url { padding: 12px 16px 4px; color: #e2eaf5; overflow-wrap: anywhere; user-select: text; }
.context { display: flex; gap: 6px 20px; flex-wrap: wrap; padding: 6px 16px 12px; font-size: 11px; overflow-wrap: anywhere; }
.tabs { display: flex; gap: 8px; padding: 0 16px 12px; border-bottom: 1px solid #29384b; }
.tabs button { min-width: 85px; }.tabs button[aria-pressed="true"] { color: #9cd9ff; border-color: #579dca; background: #213c52; }
.panel { margin: 12px 16px; padding: 12px; border: 1px solid #29384b; border-radius: 6px; background: #0d141e; min-width: 0; }
h2 { margin: 0 0 10px; color: #dce5f3; font: inherit; font-weight: 600; }h2 span, summary span { margin-left: 10px; font-size: 11px; font-weight: 400; }
summary { cursor: pointer; color: #a9c6e6; }table { width: 100%; table-layout: fixed; border-collapse: collapse; margin-top: 8px; }th, td { padding: 7px 10px; border-bottom: 1px solid #243144; vertical-align: top; text-align: left; overflow-wrap: anywhere; white-space: pre-wrap; user-select: text; }th { width: 27%; color: #7dcfff; font-weight: 400; }tr:last-child th, tr:last-child td { border-bottom: 0; }
pre { margin: 8px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; user-select: text; }.raw-content { padding: 0 16px 16px; }.body-meta { display: flex; flex-wrap: wrap; gap: 12px; font-size: 11px; margin-bottom: 10px; }.empty { color: #7f90a7; margin: 8px 0; }.warning { padding: 7px 10px; background: #3d3422; color: #e6c684; border-radius: 4px; margin: 8px 0; }.exception { border-color: #683c49; }.exception h2, .exception pre { color: #ffabab; }
@media (max-width: 600px) { .log-details { width: 82vw; }.panel { margin: 10px 8px; padding: 8px; }th { width: 32%; } }
</style>

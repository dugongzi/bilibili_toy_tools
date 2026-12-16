<script setup lang="ts">
import {computed, onBeforeUnmount, ref, watch} from 'vue'
import {request} from '../utils/api'
import {errorMessage, videos} from '../utils/demo'
import {analyticsQuery, eventLabels, eventTimestamp, type AnalyticsEventPage, type EventName} from '../utils/growth'
import {analyticsCsv} from '../utils/analytics-export'

const props = defineProps<{days: number; creatorId: string; videoId: string; source: string; refreshToken: number}>()
const event = ref<EventName | ''>('claim_success')
const start = ref('')
const end = ref('')
const task = ref('')
const applied = ref({event: 'claim_success' as EventName | '', start: '', end: '', task: ''})
const page = ref<AnalyticsEventPage | null>(null)
const pageIndex = ref(0)
const cursors = ref<AnalyticsEventPage['next_cursor'][]>([null])
const cutoff = ref('')
const busy = ref(false)
const error = ref('')
const advanced = ref(false)
let generation = 0
const failureLabels: Record<string, string> = {not_logged_in: '未登录', user_denied: '拒绝授权', requirements_unmet: '互动条件未满足', sdk_error: '检测失败', request_failed: '请求失败'}
const otherEvents = Object.entries(eventLabels).filter(([key]) => key !== 'claim_success' && key !== 'claim_failed')
const tasks = computed(() => videos.value.filter(row => (!props.creatorId || row.creatorId === props.creatorId) && (!props.videoId || row.id === props.videoId))
  .flatMap(row => row.tasks.map(item => ({id: item.id, title: `${row.title} / ${item.title}`}))))
const rangeLabel = computed(() => applied.value.start || applied.value.end
  ? `${applied.value.start.replace('T', ' ') || '顶部日期范围起点'} 至 ${applied.value.end.replace('T', ' ') || '本次查询时间'}`
  : props.days === 1 ? '今天' : `近 ${props.days} 天`)
const dirty = computed(() => event.value !== applied.value.event || start.value !== applied.value.start || end.value !== applied.value.end || task.value !== applied.value.task)
function withZone(value: string) { return `${value.length === 16 ? value + ':00' : value}+08:00` }
async function load() {
  const run = ++generation
  busy.value = true
  error.value = ''
  try {
    const query = new URLSearchParams(analyticsQuery(props.days, props.creatorId, props.videoId))
    query.set('source', props.source)
    if (applied.value.event) query.set('event', applied.value.event)
    if (applied.value.task) query.set('task_id', applied.value.task)
    if (applied.value.start) query.set('start', withZone(applied.value.start))
    if (cutoff.value) query.set('end', cutoff.value)
    else if (applied.value.end) query.set('end', withZone(applied.value.end))
    const cursor = cursors.value[pageIndex.value]
    if (cursor) { query.set('before_time', cursor.time); query.set('before_id', cursor.id) }
    const result = await request<AnalyticsEventPage>(`/work/analytics/events?${query}`)
    if (run !== generation) return
    page.value = result
    cutoff.value = result.cutoff
    cursors.value[pageIndex.value + 1] = result.next_cursor
  } catch (cause) { if (run === generation) error.value = errorMessage(cause) }
  finally { if (run === generation) busy.value = false }
}
function resetPage() { pageIndex.value = 0; cursors.value = [null]; cutoff.value = ''; page.value = null }
function apply() {
  if (start.value && end.value && start.value > end.value) { error.value = '开始时间应早于结束时间。'; return }
  applied.value = {event: event.value, start: start.value, end: end.value, task: task.value}
  resetPage()
  void load()
}
function reset() { event.value = 'claim_success'; start.value = ''; end.value = ''; task.value = ''; apply() }
function changePage(index: number) { pageIndex.value = index; page.value = null; void load() }
function exportPage() {
  if (!page.value) return
  const url = URL.createObjectURL(new Blob([analyticsCsv(page.value.items)], {type: 'text/csv;charset=utf-8'}))
  const link = document.createElement('a')
  link.href = url
  link.download = `analytics-${props.source}-page-${pageIndex.value + 1}.csv`
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
watch(() => [props.days, props.creatorId, props.videoId, props.source], () => {
  task.value = ''; applied.value.task = ''; resetPage(); void load()
}, {immediate: true})
watch(() => props.refreshToken, () => {resetPage(); void load()})
onBeforeUnmount(() => {generation++})
</script>

<template>
  <section class="records-panel panel" aria-labelledby="records-heading">
    <header class="record-heading">
      <div><h2 id="records-heading">领取记录</h2><p>查看具体时间和对应视频，展开详情可核对事件与领取 ID。</p></div>
      <button :disabled="busy || !page?.items.length" @click="exportPage">导出本页 CSV</button>
    </header>
    <form class="record-filters" @submit.prevent="apply">
      <div class="filter-line">
        <label>查看内容<select v-model="event"><option value="claim_success">领取成功</option><option value="claim_failed">领取失败</option><option value="">全部行为</option><optgroup label="其他行为"><option v-for="[key, label] in otherEvents" :key="key" :value="key">{{ label }}</option></optgroup></select></label>
        <button type="button" :aria-expanded="advanced" aria-controls="record-advanced" @click="advanced = !advanced">{{ advanced ? '收起高级筛选' : '时间与任务筛选' }}</button>
        <div class="filter-actions"><span v-if="dirty" class="pending">筛选尚未应用</span><button class="primary" :disabled="busy" type="submit">{{ busy ? '查询中…' : '查询记录' }}</button><button type="button" :disabled="busy" @click="reset">重置</button></div>
      </div>
      <div v-show="advanced" id="record-advanced" class="advanced-fields">
        <label>开始时间<input v-model="start" type="datetime-local" step="1"></label>
        <label>结束时间<input v-model="end" type="datetime-local" step="1"></label>
        <label>具体任务<select v-model="task"><option value="">全部任务</option><option v-for="item in tasks" :key="item.id" :value="item.id">{{ item.title }}</option></select></label>
        <p>北京时间，支持最近 90 天。自定义时间仅用于本页记录，留空时使用顶部日期范围。</p>
      </div>
    </form>
    <div class="result-summary"><span>{{ rangeLabel }} · {{ applied.event ? eventLabels[applied.event] : '全部行为' }}</span><span>北京时间 · 最新在前</span></div>
    <p v-if="error" class="record-error" role="alert">{{ error }} <button @click="apply">重试查询</button></p>
    <div v-if="busy" class="record-empty" role="status">正在查询记录…</div>
    <div v-else-if="page?.items.length" class="records-table-wrap">
      <table><thead><tr><th>发生时间</th><th>对应视频</th><th>行为 / 结果</th><th>领取内容</th><th>详情</th></tr></thead>
        <tbody><tr v-for="row in page.items" :key="row.event_id">
          <td class="time-cell"><time :datetime="row.timestamp">{{ eventTimestamp(row.timestamp).slice(0, 10) }}<strong>{{ eventTimestamp(row.timestamp).slice(11, 23) }}</strong></time></td>
          <td class="video-cell"><strong>{{ row.title }}</strong><small>{{ row.bvid }}</small></td>
          <td><span class="event-badge" :class="{failed: row.event === 'claim_failed', success: row.event === 'claim_success'}">{{ row.event === 'claim_success' ? '领取成功' : eventLabels[row.event] }}</span><small v-if="row.reason">{{ failureLabels[row.reason] ?? row.reason }}</small><small v-if="row.source === 'test'">测试数据</small></td>
          <td class="task-cell">{{ row.task_title || (row.event === 'claim_success' ? '该视频配套资源' : '—') }}</td>
          <td><details class="row-details"><summary>查看</summary><dl><dt>设备</dt><dd>{{ row.device === 'mobile' ? '移动端' : '桌面端' }}</dd><dt>渠道</dt><dd>{{ row.channel || '未标记' }}</dd><dt>来源</dt><dd>{{ row.source === 'test' ? '测试' : '正式' }}</dd><dt>领取 ID</dt><dd>{{ row.claim_id || '未关联' }}</dd><dt>任务 ID</dt><dd>{{ row.task_id || '未关联' }}</dd><dt>事件 ID</dt><dd>{{ row.event_id }}</dd><dt>视频 ID</dt><dd>{{ row.video_id }}</dd><dt>推荐位置</dt><dd>{{ row.placement || '未关联' }}</dd></dl></details></td>
        </tr></tbody>
      </table>
    </div>
    <div v-else-if="!error" class="record-empty"><h3>没有找到记录</h3><p>可扩大顶部日期范围，或重置本页筛选。</p><button @click="reset">重置本页筛选</button></div>
    <footer class="record-footer"><small>{{ page?.items.length ?? 0 }} 条 / 本页 · 每页最多 50 条</small><nav aria-label="记录分页"><button :disabled="busy || pageIndex === 0" @click="changePage(pageIndex - 1)">上一页</button><span>第 {{ pageIndex + 1 }} 页</span><button :disabled="busy || !page?.has_more" @click="changePage(pageIndex + 1)">下一页</button></nav></footer>
    <details class="record-notes"><summary>时间与记录说明</summary><p>记录使用服务端时间并保留毫秒。{{ cutoff ? `本次查询截止 ${eventTimestamp(cutoff)}。` : '' }}逐条记录保留 90 天。领取成功表示后端发放了结果，下载点击无法证明下载完成。新事件使用视频和任务标题快照，旧记录可能显示当前标题。</p></details>
  </section>
</template>

<style scoped>
.records-panel { background: white; border: 1px solid #e1e7ed; border-radius: 12px; overflow: hidden; color: #344257; font-size: 13px; min-width: 0; }
.record-heading,.filter-line,.record-footer,.result-summary,.record-footer nav,.filter-actions { display:flex; align-items:center; justify-content:space-between; gap:12px; flex-wrap:wrap; }
.record-heading {padding:24px;} h2 {font-size:18px; margin:0 0 7px;} p {color:#66758a; line-height:1.7; margin:0;} button,input,select {font:inherit; border:1px solid #d8e1e9; border-radius:7px; padding:9px 12px; background:white; color:#344257; min-height:38px;} button {cursor:pointer;} button:disabled {opacity:.5; cursor:default;} button:focus-visible,summary:focus-visible,input:focus-visible,select:focus-visible {outline:2px solid #198da5; outline-offset:3px;} .primary {background:#087f97; border-color:#087f97; color:white; font-weight:600;}
.record-filters {padding:18px 24px; background:#f7f9fc; border-block:1px solid #e7edf2;} label {display:grid; gap:7px; font-size:12px; color:#586a7f;} .filter-line {align-items:end; justify-content:flex-start;} .filter-line select {min-width:200px;} .filter-actions {margin-left:auto; justify-content:flex-end;} .pending {font-size:12px; color:#916c22;} .advanced-fields {display:grid; grid-template-columns:1fr 1fr 1.3fr; gap:16px; margin-top:18px; padding-top:18px; border-top:1px solid #e0e7ee;} .advanced-fields label {min-width:0;} input,select {width:100%; min-width:0; box-sizing:border-box;} .advanced-fields p {grid-column:1/-1; font-size:12px;}
.result-summary {padding:14px 24px; font-size:12px; color:#64758a;} .records-table-wrap {overflow:auto;} table {width:100%; border-collapse:collapse; text-align:left;} th {font-size:12px; font-weight:500; color:#66758a; background:#f7f9fc;} th,td {padding:16px 20px; border-bottom:1px solid #edf1f5; vertical-align:top;} tbody tr:hover {background:#fbfdff;} td strong,td small {display:block;} td small {margin-top:6px; color:#728196; font-size:11px;} .time-cell {min-width:128px; font-size:12px; color:#728196; white-space:nowrap;} time strong {color:#344257; font-weight:500; margin-top:5px; font-size:13px;} .video-cell {width:38%; min-width:180px; max-width:440px;} .video-cell strong {font-weight:550; line-height:1.6; overflow-wrap:anywhere;} .task-cell {max-width:220px; line-height:1.6; overflow-wrap:anywhere;} .event-badge {display:inline-block; font-size:12px; background:#eef3f8; color:#50657e; padding:5px 8px; border-radius:5px; white-space:nowrap;} .event-badge.success {background:#e7f5ef; color:#24724e;} .event-badge.failed {background:#fff1ed; color:#ad4e38;}
summary {cursor:pointer; color:#087f97; white-space:nowrap;} .row-details dl {width:235px; display:grid; gap:6px; font-size:11px; margin:12px 0 0;} dt {color:#7a899a;} dd {margin:0 0 5px; overflow-wrap:anywhere; line-height:1.5;} .record-footer {padding:18px 24px;} .record-footer small {color:#718096;} .record-footer nav {font-size:12px;} .record-notes {padding:16px 24px; border-top:1px solid #edf1f5; font-size:12px;} .record-notes summary {color:#66758a;} .record-notes p {margin-top:10px;} .record-empty {text-align:center; padding:65px 20px; color:#718096;} .record-empty h3 {color:#344257;} .record-empty button {margin-top:16px;} .record-error {margin:12px 24px; color:#ad4e38;}
@media(max-width:700px) {.record-heading,.record-filters,.record-footer {padding:18px;} .advanced-fields {grid-template-columns:1fr;} .filter-line label {flex:1; min-width:180px;} .filter-actions {margin:8px 0 0; width:100%; justify-content:flex-start;} .result-summary {padding:14px 18px;} th,td {padding:14px;} .record-footer nav {width:100%; justify-content:space-between;} .video-cell {min-width:180px;} .record-notes {padding:16px 18px;} }
.records-panel {border:var(--outline); border-radius:9px; box-shadow:var(--lift); color:var(--ink);}
.records-panel button,.records-panel input,.records-panel select {border:var(--outline); border-radius:5px; color:var(--ink);}
.records-panel button {font-weight:700; box-shadow:2px 2px var(--ink);}
.records-panel button:hover:enabled {background:#d9f5ff;}
.records-panel .primary {background:var(--yellow); color:var(--ink);}
.record-heading h2 {color:var(--ink); font-weight:800;}
.record-filters {background:#edf6fa; border-block:var(--outline);}
.event-badge {border:1px solid var(--ink); font-weight:700;}
.event-badge.success {background:#d9f9e9; color:#20583c;}
.event-badge.failed {background:#ffe3d9; color:#8a3825;}
.record-notes {background:#f7fafb; border-top:var(--outline);}
</style>

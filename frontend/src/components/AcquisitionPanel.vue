<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import AnalyticsChart from './AnalyticsChart.vue'
import { horizontalChart, timeChart } from '../utils/analytics-charts'
import { request } from '../utils/api'

const props = defineProps<{ refresh: number }>()
const rangeDays = ref(90)
const customDays = ref(90)
type Report = { total: number, active: Record<string, string[]>, totals: Record<string, number>, daily: Record<string, number> }
const report = ref<Report>()
const message = ref('')
const busy = ref(false)
const loading = ref(false)
const endpoint = '/work/analytics/acquisition'
let generation = 0
const channels = computed(() => Object.entries(report.value?.totals ?? {}).sort((a, b) => b[1] - a[1]))
const channelOption = computed(() => horizontalChart(channels.value.map(([code, value]) => ({
  name: `${report.value?.active[code]?.join(' / ') || '历史渠道'} · ${code}`, value,
})), '拉新人数'))
const dailyOption = computed(() => {
  const rows = Object.entries(report.value?.daily ?? {}).sort(([a], [b]) => a.localeCompare(b))
  return timeChart(rows.map(([day]) => day), [{ name: '拉新人数', values: rows.map(([, count]) => count) }])
})
const rangeLabel = computed(() => {
  const dates = Object.keys(report.value?.daily ?? {}).sort()
  return dates.length ? `${dates[0]} 至 ${dates[dates.length - 1]} · ${dates.length} 天` : '最多展示最近 90 天'
})
function applyDays() {
  if (!Number.isInteger(customDays.value) || customDays.value < 1 || customDays.value > 90) {
    message.value = '统计天数请输入 1–90 的整数'
    return
  }
  rangeDays.value = customDays.value
}
async function load() {
  const key = ++generation
  loading.value = true
  report.value = undefined
  try {
    const result = await request<Report>(endpoint + '?days=' + rangeDays.value)
    if (generation === key) report.value = result
  } catch {
    if (generation === key) message.value = '拉新统计加载失败，请重试'
  } finally { if (generation === key) loading.value = false }
}
watch(() => [rangeDays.value, props.refresh], () => { message.value = ''; void load() }, { immediate: true })
onBeforeUnmount(() => { generation++ })
async function syncWps() {
  if (busy.value) return
  busy.value = true
  message.value = ''
  try {
    const result = await request<{ records: number }>(endpoint + '/sync', 'POST')
    message.value = '已从快查同步 ' + result.records + ' 条渠道日记录'
    await load()
  } catch (err) {
    message.value = err instanceof Error ? err.message : '同步失败'
  } finally { busy.value = false }
}
</script>

<template>
  <section class="panel acquisition" aria-labelledby="acquisition-title">
    <header class="acquisition-heading">
      <div><h2 id="acquisition-title">千问办公拉新</h2><p>{{ rangeLabel }} · 快查渠道数据</p></div>
      <button type="button" :disabled="busy || loading" @click="syncWps">{{ busy ? '正在同步…' : '从快查同步' }}</button>
    </header>
    <form class="range-controls" @submit.prevent="applyDays"><label>统计范围 <input v-model.number="customDays" type="number" min="1" max="90" step="1" required> 天</label><button type="submit">应用</button><small>默认展示已有数据，最多 90 天。自动同步在站点设置的千问办公中配置。</small></form>
    <div class="acquisition-summary"><span>累计拉新 <strong>{{ report ? report.total.toLocaleString('zh-CN') : '—' }}</strong> 人</span><small>最终人数以盘易推为准，未同步的日期按 0 展示。</small></div>
    <p v-if="loading" class="acquisition-empty" role="status">正在加载拉新统计…</p>
    <div v-else-if="report" class="acquisition-charts">
      <article><h3>每日拉新趋势</h3><AnalyticsChart :option="dailyOption" :height="280" label="每日拉新人数趋势" /></article>
      <article><h3>渠道拉新人数</h3><div class="channel-chart"><AnalyticsChart v-if="channels.length" :option="channelOption" :height="Math.max(280, channels.length * 40)" label="各渠道拉新人数对比" /><p v-else class="acquisition-empty">暂无渠道数据，请先配置渠道并从快查同步。</p></div></article>
    </div>
    <div v-if="message" class="acquisition-message" role="status">{{ message }} <button v-if="!report && !loading" type="button" @click="load">重试加载</button></div>
  </section>
</template>

<style scoped>
.acquisition {display:grid; gap:20px; padding:22px;}
.acquisition-heading {display:flex; justify-content:space-between; align-items:center; gap:16px; flex-wrap:wrap;}
h2,h3,p {margin:0;}
h2 {font-size:18px; color:var(--ink); font-weight:800;}
h3 {font-size:14px; margin-bottom:14px; color:var(--ink);}
.acquisition-heading p {font-size:12px; color:#586b7d; margin-top:6px;}
.range-controls,.range-controls label {display:flex; align-items:center; flex-wrap:wrap; gap:10px; font-size:12px;}
.range-controls input {width:76px; border:var(--outline); border-radius:5px; padding:7px; font:inherit;}
.range-controls small {color:#586b7d;}
button {border:var(--outline); border-radius:5px; background:var(--yellow); color:var(--ink); box-shadow:var(--lift); padding:9px 13px; font:inherit; font-weight:700; cursor:pointer;}
button:disabled {opacity:.5; cursor:default; box-shadow:none;}
.acquisition-summary {display:flex; gap:16px; align-items:center; justify-content:space-between; flex-wrap:wrap; background:#e4f9ff; border:var(--outline); border-radius:6px; padding:14px 18px;}
.acquisition-summary strong {font-size:30px; margin:0 10px; color:var(--ink); font-variant-numeric:tabular-nums;}
.acquisition-summary small {font-size:12px; color:#455568;}
.acquisition-charts {display:grid; grid-template-columns:minmax(0,1.4fr) minmax(0,1fr); gap:24px;}
.acquisition-charts article {min-width:0;}
.channel-chart {max-height:360px; overflow:auto;}
.acquisition-empty {padding:50px 16px; text-align:center; color:#586b7d; font-size:13px;}
.acquisition-message {padding:12px; border:1px solid var(--ink); background:#fff9b5; border-radius:5px; overflow-wrap:anywhere; font-size:13px;}
@media(max-width:900px) {.acquisition-charts {grid-template-columns:minmax(0,1fr);}}
</style>

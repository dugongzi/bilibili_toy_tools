<script setup lang="ts">
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import AnalyticsChart from '../components/AnalyticsChart.vue'
import { request } from '../utils/api'
import { creators, videos, refreshWorkData, loadError, errorMessage } from '../utils/demo'
import { analyticsQuery, eventLabels, conversionRate, analyticsTrend, topAnalyticsRanking, analyticsTabs, filterAnalyticsDaily, type Analytics, type EventName, type RecommendationScheme } from '../utils/growth'

const days = ref(7)
const creatorId = ref('')
const videoId = ref('')
const activeTab = ref<(typeof analyticsTabs)[number]['id']>('traffic')
const trendMetric = ref<'count' | 'visitors'>('count')
const detailGroup = ref('events')
const detailEvent = ref<EventName | ''>('')
const data = ref<Analytics | null>(null)
const schemes = ref<RecommendationScheme[]>([])
const schemeError = ref('')
const busy = ref(false)
const error = ref('')
const updatedAt = ref('')
const format = (value: number) => value.toLocaleString('zh-CN')
const ruleLabels: Record<string, string> = { latest: '最新视频', hot: '热门领取', selected: '指定视频' }
const placementLabels: Record<string, string> = { library: '资源库', claim: '领取弹窗' }
const funnelEvents: EventName[] = ['page_view', 'claim_open', 'eligibility_pass', 'claim_success', 'download_click', 'prompt_unlock', 'prompt_copy', 'skill_read']
const funnelSteps = [
  { label: '访问 → 打开领取', from: 'page_view', to: 'claim_open' },
  { label: '打开领取 → 资格通过', from: 'claim_open', to: 'eligibility_pass' },
  { label: '资格通过 → 领取成功', from: 'eligibility_pass', to: 'claim_success' },
  { label: '访问 → 领取成功', from: 'page_view', to: 'claim_success' },
  { label: '领取成功 → 下载点击', from: 'claim_success', to: 'download_click' },
  { label: '下载点击 → 提示词解锁', from: 'download_click', to: 'prompt_unlock' },
  { label: '提示词解锁 → 提示词复制', from: 'prompt_unlock', to: 'prompt_copy' },
  { label: '提示词复制 → Skill 阅读', from: 'prompt_copy', to: 'skill_read' },
  { label: '推荐曝光 → 推荐点击', from: 'recommendation_impression', to: 'recommendation_click' },
] as const
let generation = 0
const availableVideos = computed(() => videos.value.filter(video => !creatorId.value || video.creatorId === creatorId.value))
const trend = computed(() => data.value ? analyticsTrend(data.value, days.value, new Date(), trendMetric.value) : [])
const trendNames = computed(() => trendMetric.value === 'count' ? ['访问次数', '领取次数'] : ['访问访客 UV', '领取访客 UV'])
const topRanking = computed(() => data.value ? topAnalyticsRanking(data.value.ranking) : [])
const dailyRows = computed(() => filterAnalyticsDaily(data.value?.daily ?? [], detailEvent.value))
const scope = computed(() => [creators.value.find(row => row.id === creatorId.value)?.name ?? '全部作者', videos.value.find(row => row.id === videoId.value)?.title ?? '全部视频'].join(' / '))
const metricCards = computed(() => data.value ? [
  { label: '访问访客', value: data.value.identity_available ? format(data.value.totals.page_view.visitors) : '—', unit: 'UV', note: `${format(data.value.totals.page_view.count)} 次页面访问`, tone: 'blue' },
  { label: '领取访客', value: data.value.identity_available ? format(data.value.totals.claim_success.visitors) : '—', unit: 'UV', note: '所选时间范围内去重访客', tone: 'cyan' },
  { label: '成功领取', value: format(data.value.totals.claim_success.count), unit: '次', note: '资源领取成功事件累计', tone: 'cyan' },
  { label: '领取转化率', value: conversionRate(data.value.totals.claim_success.count, data.value.totals.page_view.count), unit: '', note: '领取次数 / 页面访问次数', tone: 'blue' },
] : [])
const recommendationTotals = computed(() => (data.value?.recommendation_effects ?? []).reduce((sum, row) => ({ impressions: sum.impressions + row.impressions, clicks: sum.clicks + row.clicks, claims: sum.claims + row.claims }), { impressions: 0, clicks: 0, claims: 0 }))
const axisStyle = { axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#8992a3', fontSize: 11 }, splitLine: { lineStyle: { color: '#edf0f4', type: 'dashed' as const } } }
const tooltip = { trigger: 'axis' as const, confine: true, backgroundColor: '#fff', borderColor: '#e7eaf0', textStyle: { color: '#293345', fontSize: 12 }, extraCssText: 'box-shadow:0 8px 30px #18243b12;border-radius:10px;padding:12px 16px;' }
const trendOption = computed<EChartsOption>(() => ({
  color: ['#007ca9', '#28a6b8'], tooltip, legend: { bottom: 0, icon: 'roundRect', itemWidth: 14, itemHeight: 4, textStyle: { color: '#697386', fontSize: 12 } },
  grid: { left: 12, right: 16, top: 25, bottom: 42, containLabel: true },
  xAxis: { ...axisStyle, type: 'category', data: trend.value.map(row => row.date.slice(5)), boundaryGap: false, splitLine: { show: false } },
  yAxis: { ...axisStyle, type: 'value', minInterval: 1 },
  series: [
    { name: trendNames.value[0], type: 'line', smooth: .25, showSymbol: false, symbolSize: 7, lineStyle: { width: 2.5 }, data: trend.value.map(row => row.views), areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: '#007ca926' }, { offset: 1, color: '#007ca900' }] } } },
    { name: trendNames.value[1], type: 'line', smooth: .25, showSymbol: false, symbolSize: 7, lineStyle: { width: 2.5 }, data: trend.value.map(row => row.claims) },
  ],
}))
const recommendationOption = computed<EChartsOption>(() => ({
  color: ['#b7dce5', '#29a5b6', '#007ca9'], tooltip, legend: { bottom: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: '#697386' } },
  grid: { left: 12, right: 16, top: 20, bottom: 58, containLabel: true },
  xAxis: { ...axisStyle, type: 'category', data: (data.value?.recommendation_effects ?? []).map(row => `${schemes.value.find(scheme => scheme.id === row.scheme_id)?.name ?? row.scheme_id} · ${ruleLabels[row.rule] ?? row.rule} · ${placementLabels[row.placement] ?? row.placement}`), axisLabel: { color: '#8992a3', width: 115, overflow: 'truncate' }, triggerEvent: true },
  yAxis: { ...axisStyle, type: 'value', minInterval: 1 },
  series: [ ['曝光', 'impressions'], ['点击', 'clicks'], ['归因领取', 'claims'] ].map(([name, key]) => ({ name, type: 'bar', barMaxWidth: 24, itemStyle: { borderRadius: [4, 4, 0, 0] }, data: (data.value?.recommendation_effects ?? []).map(row => row[key as 'impressions' | 'clicks' | 'claims']) })),
}))
async function load() {
  const run = ++generation
  busy.value = true
  error.value = ''
  data.value = null
  try {
    const result = await request<Analytics>(`/work/analytics?${analyticsQuery(days.value, creatorId.value, videoId.value)}`)
    if (run === generation) {
      data.value = result
      if (!result.identity_available) trendMetric.value = 'count'
      updatedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    }
  } catch (cause) { if (run === generation) error.value = errorMessage(cause) }
  finally { if (run === generation) busy.value = false }
}
watch(availableVideos, () => { if (!availableVideos.value.some(video => video.id === videoId.value)) videoId.value = '' }, { flush: 'sync' })
watch([days, creatorId, videoId], () => { void load() })
async function loadSchemes() {
  schemeError.value = ''
  try { schemes.value = (await request<{ items: RecommendationScheme[] }>('/work/recommendations')).items }
  catch { schemes.value = []; schemeError.value = '方案名称加载失败，暂显示方案标识。' }
}
function selectResource(row: Analytics['ranking'][number]) { creatorId.value = row.creator_id; videoId.value = row.video_id }
function resetFilters() { creatorId.value = ''; videoId.value = '' }
function moveTab(event: KeyboardEvent, index: number) {
  if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return
  event.preventDefault()
  const next = event.key === 'Home' ? 0 : event.key === 'End' ? analyticsTabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + analyticsTabs.length) % analyticsTabs.length
  activeTab.value = analyticsTabs[next]!.id
  document.getElementById(`tab-${activeTab.value}`)?.focus()
}
async function refresh() { await Promise.all([refreshWorkData(), load(), loadSchemes()]) }
onMounted(() => { void refresh() })
onBeforeUnmount(() => { generation++ })
</script>

<template>
  <div class="growth-page">
    <header class="page-header">
      <div><div class="eyebrow">运营分析</div><h1>领取统计</h1><p class="scope" :title="scope">近 {{ days }} 天 · {{ scope }} · 北京时间</p></div>
      <div class="header-actions"><span v-if="updatedAt && !busy" class="updated">{{ updatedAt }} 更新</span><button class="refresh" :disabled="busy" @click="refresh">{{ busy ? '正在刷新' : '刷新数据' }}</button></div>
    </header>
    <section class="toolbar" aria-label="统计筛选">
      <div class="segmented" aria-label="统计时间范围"><button v-for="value in [1, 3, 7, 30, 90]" :key="value" :aria-pressed="days === value" @click="days = value">{{ value === 1 ? '今天' : `近 ${value} 天` }}</button></div>
      <div class="filter-fields"><label>作者<select v-model="creatorId"><option value="">全部作者</option><option v-for="creator in creators" :key="creator.id" :value="creator.id">{{ creator.name }}（{{ creator.uid }}）</option></select></label><label class="video-filter">视频<select v-model="videoId"><option value="">全部视频</option><option v-for="video in availableVideos" :key="video.id" :value="video.id">{{ video.title }} · {{ video.bvid }}</option></select></label><button v-if="creatorId || videoId" class="text-button" @click="resetFilters">清除筛选</button></div>
    </section>
    <div v-if="loadError" class="notice error" role="alert">筛选选项加载失败 · {{ loadError }} <button @click="refresh">重试</button></div>
    <div v-if="busy" class="loading-state" role="status" aria-label="正在加载统计" aria-busy="true"><div class="metrics"><div v-for="i in 4" :key="i" class="skeleton metric-skeleton" /></div><div class="skeleton chart-skeleton" /><span>正在获取所选范围的真实统计…</span></div>
    <div v-else-if="error" class="panel empty-state error" role="alert"><h2>统计数据暂时无法加载</h2><p>{{ error }}</p><button class="refresh" @click="load">重新加载</button></div>
    <template v-else-if="data">
      <section class="metrics" aria-label="领取核心指标"><article v-for="metric in metricCards" :key="metric.label" class="metric" :class="metric.tone"><span class="metric-label">{{ metric.label }}</span><div class="metric-number"><strong>{{ metric.value }}</strong><span>{{ metric.unit }}</span></div><small>{{ metric.note }}</small></article></section>
      <p v-if="!data.identity_available" class="notice" role="status">匿名访客统计及推荐领取归因当前不可用。{{ data.identity_note }}</p>
      <div class="tabs" role="tablist" aria-label="统计分析视图"><button v-for="(tab, index) in analyticsTabs" :id="`tab-${tab.id}`" :key="tab.id" role="tab" :aria-selected="activeTab === tab.id" :aria-controls="`panel-${tab.id}`" :tabindex="activeTab === tab.id ? 0 : -1" @click="activeTab = tab.id" @keydown="moveTab($event, index)">{{ tab.label }}</button></div>
      <section v-if="activeTab === 'traffic'" id="panel-traffic" class="tab-content" role="tabpanel" aria-labelledby="tab-traffic">
        <div class="traffic-grid">
          <section class="panel trend-panel"><div class="section-heading"><div><h2>访问与领取趋势</h2><p>{{ trendMetric === 'count' ? '每日事件次数' : '每日独立去重访客' }} · 近 {{ days }} 天</p></div><div class="detail-controls" aria-label="趋势统计口径"><button :aria-pressed="trendMetric === 'count'" @click="trendMetric = 'count'">次数</button><button :disabled="!data.identity_available" :aria-pressed="trendMetric === 'visitors'" @click="trendMetric = 'visitors'">访客 UV</button></div></div><AnalyticsChart v-if="trend.some(row => row.views || row.claims)" :option="trendOption" :height="340" :label="trendMetric === 'count' ? '每日访问次数与领取次数趋势图' : '每日访问访客与领取访客 UV 趋势图'" /><div v-else class="empty-state chart-empty"><h3>这段时间还没有访问或领取</h3><p>可以切换时间范围，或检查当前作者和视频筛选。</p><button class="text-button" @click="resetFilters">查看全部资源</button></div><p class="chart-footnote">按北京时间逐日汇总，缺失日期补零。{{ trendMetric === 'count' ? '次数包含重复访问与操作。' : '每日 UV 独立去重，不可相加作为整个周期的 UV。' }}</p></section>
          <section class="panel path-panel"><div class="section-heading"><div><h2>领取与使用路径</h2><p>独立事件累计次数</p></div></div><ol class="path-list"><li v-for="(event, index) in funnelEvents" :key="event"><span class="step-index">{{ String(index + 1).padStart(2, '0') }}</span><div class="step-main"><div><span>{{ eventLabels[event] }}</span><strong>{{ format(data.totals[event]?.count ?? 0) }}</strong></div><div class="step-track"><i :style="{ width: `${Math.min(100, (data.totals[event]?.count ?? 0) / Math.max(1, ...funnelEvents.map(key => data!.totals[key]?.count ?? 0)) * 100)}%` }" /></div></div></li></ol><p class="chart-footnote">各事件独立统计，不代表同一批访客的递减漏斗。完整环节比率见数据明细。</p></section>
        </div>
        <section class="panel"><div class="section-heading"><div><h2>领取资源排行 <span class="count-badge">Top 10</span></h2><p>按领取成功的去重匿名访客数排序 · 点击资源继续分析</p></div><button class="text-button" @click="activeTab = 'details'; detailGroup = 'resources'">完整排行 →</button></div><div v-if="!topRanking.length" class="empty-state"><h3>暂无领取资源</h3><p>资源产生领取成功记录后，将在这里展示。</p></div><div v-else class="ranking-list"><button v-for="(row, index) in topRanking" :key="row.video_id" class="ranking-row" :title="`${row.title} · ${row.bvid}`" @click="selectResource(row)"><span class="rank-index">{{ String(index + 1).padStart(2, '0') }}</span><span class="rank-name"><strong>{{ row.title }}</strong><small>{{ row.bvid }}</small></span><span class="rank-track"><i :style="{ width: `${row.claims / Math.max(1, topRanking[0]?.claims ?? 0) * 100}%` }" /></span><span class="rank-value">{{ format(row.claims) }} <small>访客</small></span><span class="rank-action">筛选 →</span></button></div></section>
        <section class="triple-summary" aria-label="三连累计"><div><span>三连累计</span><strong>{{ format(data.triple_total) }}<small>次</small></strong></div><div><span>涉及身份</span><strong>{{ format(data.triple_users) }}<small>个</small></strong></div><p>累计口径 · 遵循作者和视频筛选，不受天数筛选影响。<br>{{ data.identity_note }}</p></section>
      </section>
      <section v-else-if="activeTab === 'recommendations'" id="panel-recommendations" class="tab-content" role="tabpanel" aria-labelledby="tab-recommendations">
        <div class="recommendation-kpis"><article><span>推荐曝光</span><strong>{{ format(recommendationTotals.impressions) }}<small>次</small></strong></article><article><span>推荐点击</span><strong>{{ format(recommendationTotals.clicks) }}<small>次</small></strong><p>点击 / 曝光 {{ conversionRate(recommendationTotals.clicks, recommendationTotals.impressions) }}</p></article><article><span>归因领取</span><strong>{{ data.identity_available ? format(recommendationTotals.claims) : '—' }}<small>次</small></strong><p>领取 / 点击 {{ data.identity_available ? conversionRate(recommendationTotals.claims, recommendationTotals.clicks) : '—' }}</p></article></div>
        <div class="notice"><strong>24 小时归因窗口</strong><p>领取归于同一访客、同一视频在 24 小时内最近一次有效推荐点击。按方案、规则和展示位置统计，分母为零显示 —。</p></div>
        <p v-if="schemeError" class="notice error" role="status">{{ schemeError }} <button class="text-button" @click="loadSchemes">重试名称加载</button></p>
        <section class="panel"><div class="section-heading"><div><h2>推荐效果对比</h2><p>比较各方案、规则与展示位置的事件量</p></div></div><AnalyticsChart v-if="data.recommendation_effects.length" :option="recommendationOption" :height="340" label="推荐曝光、点击及归因领取对比图" /><div v-else class="empty-state"><h3>暂无推荐效果数据</h3><p>所选范围内还没有推荐曝光、点击或归因领取。</p></div></section>
        <section v-if="data.recommendation_effects.length" class="panel"><div class="section-heading"><h2>推荐效果明细</h2><span class="pill">{{ data.recommendation_effects.length }} 项</span></div><div class="table-wrap"><table><thead><tr><th>方案 / 规则</th><th>展示位置</th><th>曝光</th><th>点击</th><th>归因领取</th><th>点击 / 曝光</th><th>领取 / 点击</th><th>领取 / 曝光</th></tr></thead><tbody><tr v-for="row in data.recommendation_effects" :key="`${row.scheme_id}-${row.rule}-${row.placement}`"><td><strong>{{ schemes.find(scheme => scheme.id === row.scheme_id)?.name ?? row.scheme_id }}</strong><small>{{ ruleLabels[row.rule] ?? row.rule }}</small></td><td>{{ placementLabels[row.placement] ?? row.placement }}</td><td>{{ format(row.impressions) }}</td><td>{{ format(row.clicks) }}</td><td>{{ data.identity_available ? format(row.claims) : '—' }}</td><td>{{ conversionRate(row.clicks, row.impressions) }}</td><td>{{ data.identity_available ? conversionRate(row.claims, row.clicks) : '—' }}</td><td>{{ data.identity_available ? conversionRate(row.claims, row.impressions) : '—' }}</td></tr></tbody></table></div></section>
      </section>
      <section v-else id="panel-details" class="panel tab-content" role="tabpanel" aria-labelledby="tab-details">
        <div class="section-heading"><div><h2>数据明细</h2><p>近 {{ days }} 天 · 当前筛选范围</p></div><label v-if="detailGroup === 'daily'">事件<select v-model="detailEvent"><option value="">全部事件</option><option v-for="(label, key) in eventLabels" :key="key" :value="key">{{ label }}</option></select></label></div>
        <div class="detail-controls" aria-label="明细分组"><button v-for="group in [{ id: 'events', label: '事件汇总' }, { id: 'daily', label: '逐日事件' }, { id: 'resources', label: '资源统计' }, { id: 'conversion', label: '环节转化' }]" :key="group.id" :aria-pressed="detailGroup === group.id" @click="detailGroup = group.id">{{ group.label }}</button></div>
        <div class="table-wrap detail-table"><table v-if="detailGroup === 'events'"><thead><tr><th>事件</th><th>次数</th><th>访客 UV</th></tr></thead><tbody><tr v-for="(label, key) in eventLabels" :key="key"><td>{{ label }}</td><td>{{ format(data.totals[key]?.count ?? 0) }}</td><td>{{ data.identity_available ? format(data.totals[key]?.visitors ?? 0) : '—' }}</td></tr></tbody></table>
        <template v-else-if="detailGroup === 'daily'"><table v-if="dailyRows.length"><thead><tr><th>日期（北京时间）</th><th>事件</th><th>次数</th><th>当日访客 UV</th></tr></thead><tbody><tr v-for="row in dailyRows" :key="`${row.date}-${row.event}`"><td>{{ row.date }}</td><td>{{ eventLabels[row.event] ?? row.event }}</td><td>{{ format(row.count) }}</td><td>{{ data.identity_available ? format(row.visitors) : '—' }}</td></tr></tbody></table><div v-else class="empty-state"><h3>暂无匹配的事件记录</h3><p>试试其他事件类型或时间范围。</p></div></template>
        <template v-else-if="detailGroup === 'resources'"><table v-if="data.ranking.length"><thead><tr><th>排名</th><th>视频</th><th>作者</th><th>领取访客数</th><th>操作</th></tr></thead><tbody><tr v-for="(row, index) in data.ranking" :key="row.video_id"><td>{{ index + 1 }}</td><td><span class="table-title" :title="row.title">{{ row.title }}</span><small>{{ row.bvid }}</small></td><td>{{ creators.find(creator => creator.id === row.creator_id)?.name ?? row.creator_id }}</td><td>{{ format(row.claims) }}</td><td><button class="text-button" @click="selectResource(row)">筛选视频</button></td></tr></tbody></table><div v-else class="empty-state"><h3>暂无领取成功记录</h3></div></template>
        <table v-else><thead><tr><th>环节</th><th>前一环节次数</th><th>后一环节次数</th><th>比率</th></tr></thead><tbody><tr v-for="step in funnelSteps" :key="step.label"><td>{{ step.label }}</td><td>{{ format(data.totals[step.from]?.count ?? 0) }}</td><td>{{ format(data.totals[step.to]?.count ?? 0) }}</td><td>{{ conversionRate(data.totals[step.to]?.count ?? 0, data.totals[step.from]?.count ?? 0) }}</td></tr></tbody></table></div>
        <p class="chart-footnote">{{ detailGroup === 'daily' ? '当日 UV 按每日独立去重，不可相加作为整个时间范围的 UV。' : detailGroup === 'conversion' ? '各事件独立累计。重复操作及跨日期访问可能使比率超过 100%，不代表同一批访客的完整路径。' : detailGroup === 'resources' ? '按领取成功的去重匿名访客数排序。' : '次数包含重复操作，UV 在所选范围内按匿名访客去重。' }}</p>
      </section>
    </template>
  </div>
</template>

<style scoped>
.growth-page { --accent-color: #67cae9; --cyan: #28a6b8; --line: #e7eaf0; display: grid; gap: 20px; max-width: 1560px; margin: auto; color: #293345; font-size: 13px; font-variant-numeric: tabular-nums; min-width: 0; }
.page-header, .header-actions, .section-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; }
.eyebrow { font-size: 11px; color: #8992a3; margin-bottom: 3px; letter-spacing: 1px; } h1 { font-size: 26px; letter-spacing: -.8px; margin: 0; color: #202a3b; } h2 { font-size: 15px; margin: 0; font-weight: 650; } h3 { font-size: 14px; margin: 0 0 8px; font-weight: 550; } p { line-height: 1.7; margin: 0; color: #7b8597; } small { color: #8992a3; font-size: 11px; } .scope { margin-top: 6px; max-width: 650px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; } .updated { font-size: 11px; color: #8992a3; white-space: nowrap; }
button { cursor: pointer; font: inherit; border: 1px solid var(--line); background: white; color: #596579; border-radius: 7px; padding: 8px 12px; } button:disabled { opacity: .55; cursor: wait; } button:focus-visible, select:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 3px; } .refresh { background: var(--accent-color); color: white; border-color: var(--accent-color); white-space: nowrap; } .text-button { border: 0; background: transparent; color: #52b1cf; padding: 5px 0; white-space: nowrap; }
.toolbar { display: flex; flex-direction: column; gap: 16px; padding: 18px 20px; background: #fff; border: 1px solid var(--line); border-radius: 12px; } .segmented { display: flex; align-self: flex-start; gap: 3px; background: #f3f5f8; border-radius: 8px; padding: 3px; } .segmented button { border: 0; background: transparent; padding: 7px 16px; font-size: 12px; } .segmented button[aria-pressed=true] { background: white; color: #52b1cf; box-shadow: 0 1px 4px #18243b12; font-weight: 600; } .filter-fields { display: flex; align-items: center; gap: 18px; border-top: 1px solid #f0f2f5; padding-top: 15px; } label { display: flex; align-items: center; gap: 10px; color: #7b8597; min-width: 0; font-size: 12px; } select { font: inherit; color: #39465a; border: 1px solid var(--line); border-radius: 6px; padding: 7px 28px 7px 10px; min-height: 34px; min-width: 0; max-width: 300px; background: #fff; } .video-filter { flex: 1; } .video-filter select { width: 100%; max-width: 460px; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; } .metric { min-width: 0; background: white; border: 1px solid var(--line); border-radius: 12px; padding: 20px 22px 17px; position: relative; overflow: hidden; } .metric::before { content: ''; position: absolute; top: 21px; left: 0; width: 3px; height: 17px; border-radius: 0 3px 3px 0; background: var(--accent-color); } .metric.blue::before { background: var(--cyan); } .metric-label { color: #697589; font-size: 12px; } .metric-number { display: flex; align-items: baseline; gap: 8px; margin: 10px 0 7px; } .metric-number strong { font-size: clamp(24px, 2.5vw, 34px); line-height: 1.25; font-weight: 650; letter-spacing: -1px; color: #202b3d; overflow-wrap: anywhere; } .metric-number > span { font-size: 11px; color: #8992a3; }
.tabs { display: flex; gap: 28px; border-bottom: 1px solid #dfe4ec; } .tabs button { padding: 4px 0 14px; border: 0; border-radius: 0; background: transparent; position: relative; } .tabs button[aria-selected=true] { color: #50aecc; font-weight: 650; } .tabs button[aria-selected=true]::after { content: ''; position: absolute; bottom: -1px; height: 3px; background: var(--accent-color); border-radius: 3px 3px 0 0; left: 0; right: 0; } .tab-content { display: grid; gap: 20px; min-width: 0; } .traffic-grid { display: grid; grid-template-columns: minmax(0, 1fr) 320px; gap: 20px; align-items: stretch; } .panel { padding: 22px; border: 1px solid var(--line); border-radius: 12px; background: white; min-width: 0; } .section-heading { margin-bottom: 20px; } .section-heading p { margin-top: 5px; font-size: 11px; } .pill, .count-badge { font-size: 10px; color: #7b8597; background: #f3f5f8; border: 1px solid #edf0f4; border-radius: 5px; padding: 4px 7px; white-space: nowrap; } .count-badge { margin-left: 8px; font-weight: 450; } .chart-footnote { border-top: 1px solid #f0f2f5; padding-top: 14px; margin-top: 16px; font-size: 11px; color: #8992a3; }
.path-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 14px; } .path-list li { display: flex; gap: 12px; align-items: center; } .step-index { border-radius: 5px; color: #a3abba; font-size: 10px; width: 25px; height: 25px; display: grid; place-items: center; background: #f5f7f9; flex: none; } .step-main { flex: 1; min-width: 0; } .step-main > div:first-child { display: flex; justify-content: space-between; gap: 8px; font-size: 11px; color: #697589; margin-bottom: 6px; } .step-main strong { color: #344257; font-size: 12px; } .step-track, .rank-track { display: block; height: 4px; background: #f1f4f7; border-radius: 4px; overflow: hidden; } .step-track i, .rank-track i { display: block; height: 100%; background: #9bd6e9; border-radius: inherit; } .path-list li:nth-child(n+5) i { background: #75c3cf; }
.ranking-list { display: grid; } .ranking-row { display: grid; grid-template-columns: 28px minmax(0, 1.2fr) minmax(70px, 1fr) 90px 50px; align-items: center; gap: 18px; padding: 13px 8px; text-align: left; border: 0; border-top: 1px solid #f0f2f5; border-radius: 0; } .ranking-row:hover { background: #f7fdff; } .rank-index { color: #a2aabb; font-size: 12px; } .ranking-row:nth-child(-n+3) .rank-index { color: #61b9d5; font-weight: 650; } .rank-name { min-width: 0; } .rank-name strong { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 12px; font-weight: 500; color: #39465a; } .rank-name small { display: block; font-size: 10px; margin-top: 3px; } .rank-value { text-align: right; color: #39465a; font-weight: 650; } .rank-value small { font-weight: 400; margin-left: 3px; } .rank-action { font-size: 10px; color: #76a2b0; text-align: right; }
.triple-summary { display: flex; align-items: center; gap: 32px; border: 1px solid var(--line); background: #f9fafc; border-radius: 10px; padding: 18px 22px; } .triple-summary > div { display: grid; gap: 4px; min-width: 110px; } .triple-summary span { font-size: 11px; color: #7b8597; } .triple-summary strong { font-size: 22px; font-weight: 600; } .triple-summary small { margin-left: 6px; font-weight: 400; } .triple-summary p { border-left: 1px solid #dfe4ec; padding-left: 24px; font-size: 11px; }
.recommendation-kpis { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); border: 1px solid var(--line); background: white; border-radius: 12px; padding: 22px 0; } .recommendation-kpis article { padding: 0 24px; } .recommendation-kpis article + article { border-left: 1px solid var(--line); } .recommendation-kpis span { color: #7b8597; font-size: 12px; } .recommendation-kpis strong { display: block; font-size: 30px; font-weight: 650; margin-top: 8px; overflow-wrap: anywhere; } .recommendation-kpis small { margin-left: 8px; font-weight: 400; } .recommendation-kpis p { font-size: 11px; margin-top: 5px; } .notice { background: #f0f7fa; border: 1px solid #dcecf0; color: #56818a; border-radius: 8px; padding: 14px 18px; font-size: 12px; line-height: 1.7; } .notice p { color: inherit; font-size: 11px; margin-top: 4px; } .error { color: #429ab6; } .notice.error { background: #f3fcff; border-color: #d8ecf2; }
.detail-controls { display: flex; gap: 8px; flex-wrap: wrap; } .detail-controls button { font-size: 12px; padding: 7px 13px; } .detail-controls button[aria-pressed=true] { background: #f1fcff; color: #50adca; border-color: #d2ebf3; } .table-wrap { overflow: auto; max-height: 540px; min-width: 0; } table { width: 100%; border-collapse: collapse; text-align: left; white-space: nowrap; font-size: 12px; } th { position: sticky; top: 0; z-index: 1; background: #f7f9fb; color: #8992a3; font-size: 11px; font-weight: 500; } th, td { padding: 13px 16px; border-bottom: 1px solid #edf0f4; } td { color: #596579; } td strong { font-weight: 550; color: #39465a; } td small { display: block; margin-top: 4px; } tbody tr:hover { background: #fbfcfe; } .table-title { display: block; max-width: 360px; overflow: hidden; text-overflow: ellipsis; }
.empty-state { text-align: center; padding: 50px 20px; color: #8992a3; } .empty-state p { font-size: 12px; } .empty-state button { margin-top: 14px; } .chart-empty { min-height: 340px; display: flex; flex-direction: column; justify-content: center; align-items: center; } .loading-state { display: grid; gap: 20px; color: #8992a3; font-size: 12px; } .loading-state > span { text-align: center; } .skeleton { background: linear-gradient(100deg, #e9edf2 25%, #f5f7fa 40%, #e9edf2 60%); background-size: 300% 100%; animation: shimmer 1.8s ease-in-out infinite; border-radius: 12px; } .metric-skeleton { height: 142px; } .chart-skeleton { height: 440px; } @keyframes shimmer { to { background-position: -150% 0; } }
@media (min-width: 1200px) { .toolbar { flex-direction: row; align-items: center; gap: 24px; } .filter-fields { flex: 1; border-top: 0; border-left: 1px solid var(--line); padding: 0 0 0 24px; gap: 14px; } .segmented { align-self: center; } .segmented button { padding-inline: 12px; } .filter-fields select { max-width: 180px; } .video-filter select { max-width: 300px; } }
@media (max-width: 1200px) { .traffic-grid { grid-template-columns: minmax(0, 1fr) 280px; gap: 16px; } .metric { padding: 18px; } .panel { padding: 18px; } .scope { max-width: 400px; } }
@media (max-width: 900px) { .traffic-grid { grid-template-columns: minmax(0, 1fr); } .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .path-list { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 26px; } .updated { display: none; } .ranking-row { grid-template-columns: 24px minmax(0, 1fr) 100px 76px; gap: 12px; } .rank-action { display: none; } .filter-fields { flex-wrap: wrap; } .scope { max-width: 330px; } .triple-summary { flex-wrap: wrap; gap: 18px 28px; } .triple-summary p { flex-basis: 100%; border-left: 0; padding: 12px 0 0; border-top: 1px solid var(--line); } }
@media (max-width: 640px) { .growth-page { gap: 16px; } h1 { font-size: 23px; } .scope { max-width: 210px; font-size: 10px; } .page-header { gap: 8px; } .refresh { padding: 8px 10px; font-size: 12px; } .toolbar, .panel { padding: 16px; } .segmented { width: 100%; justify-content: space-between; } .segmented button { padding: 7px 8px; font-size: 11px; } .filter-fields { display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; } label { width: 100%; } select { flex: 1; max-width: none; width: 0; } .video-filter select { max-width: none; } .metrics { gap: 10px; } .metric { padding: 16px; } .metric-number strong { font-size: 27px; } .metric small { font-size: 10px; } .tabs { gap: 22px; } .tabs button { font-size: 12px; } .path-list { grid-template-columns: minmax(0, 1fr); gap: 14px; } .ranking-row { grid-template-columns: 22px minmax(0, 1fr) 64px; gap: 8px; } .rank-track { display: none; } .rank-value small { display: block; font-size: 9px; margin: 3px 0 0; } .section-heading { gap: 10px; flex-wrap: wrap; } .section-heading .text-button { font-size: 11px; } .recommendation-kpis { padding: 16px 0; } .recommendation-kpis article { padding: 0 12px; } .recommendation-kpis strong { font-size: 23px; } .recommendation-kpis p { font-size: 10px; } .recommendation-kpis small { margin-left: 4px; } .table-title { max-width: 220px; } }
.growth-page .tabs {
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
  padding: 0 3px 4px 0;
  border-bottom: 0;
}
.growth-page .tabs button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 42px;
  padding: 10px 20px;
  line-height: 1.4;
  white-space: nowrap;
}
.growth-page .tabs button[aria-selected=true]::after { content: none; }
@media (max-width: 640px) {
  .growth-page .tabs { gap: 10px; }
  .growth-page .tabs button { flex: 1 1 auto; padding: 10px 14px; }
}
@media (prefers-reduced-motion: reduce) { .skeleton { animation: none; } }
</style>

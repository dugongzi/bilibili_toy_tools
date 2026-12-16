<script setup lang="ts">
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import type { EChartsOption } from 'echarts'
import {useRoute} from 'vue-router'
import AnalyticsChart from '../components/AnalyticsChart.vue'
import AnalyticsRecords from '../components/AnalyticsRecords.vue'
import AcquisitionPanel from '../components/AcquisitionPanel.vue'
import { request } from '../utils/api'
import {distributionChart, horizontalChart, timeChart, usageChart} from '../utils/analytics-charts'
import { creators, videos, refreshWorkData, loadError, errorMessage } from '../utils/demo'
import { analyticsQuery, eventLabels, analyticsTrend, type Analytics, type EventName, type RecommendationScheme } from '../utils/growth'

const days = ref(7)
const recordRefresh = ref(0)
const source = ref('production')
const route = useRoute()
const creatorId = ref(typeof route.query.creator === 'string' ? route.query.creator : '')
const videoId = ref(typeof route.query.video === 'string' ? route.query.video : '')
const recordsAnchor = ref<HTMLElement | null>(null)
function openRecords() { void nextTick(() => recordsAnchor.value?.scrollIntoView({behavior: 'smooth', block: 'start'})) }
const trendMetric = ref<'count' | 'visitors'>('count')
const videoSearch = ref('')
const detailEvent = ref<EventName | ''>('')
const data = ref<Analytics | null>(null)
const schemes = ref<RecommendationScheme[]>([])
const schemeError = ref('')
const busy = ref(false)
const error = ref('')
const updatedAt = ref('')
const format = (value: number) => value.toLocaleString('zh-CN')
const failureLabels: Record<string, string> = {not_logged_in: '未登录', user_denied: '拒绝授权', requirements_unmet: '互动条件未满足', sdk_error: 'SDK 检测失败', request_failed: '领取请求失败'}
const ruleLabels: Record<string, string> = { latest: '最新视频', hot: '热门领取', selected: '指定视频' }
const placementLabels: Record<string, string> = { library: '资源库', claim: '领取弹窗' }
const claimStages = ['claim_received', 'download_click', 'prompt_unlock', 'prompt_copy', 'skill_read'] as const
let generation = 0
const availableVideos = computed(() => videos.value.filter(video => !creatorId.value || video.creatorId === creatorId.value))
const trend = computed(() => data.value ? analyticsTrend(data.value, days.value, new Date(), trendMetric.value, 'video_view') : [])
const trendNames = computed(() => trendMetric.value === 'count' ? ['视频详情打开次数', '领取发放次数'] : ['视频详情访客 UV', '领取访客 UV'])
const matchedVideos = computed(() => availableVideos.value.filter(row => row.id === videoId.value || `${row.title} ${row.bvid}`.toLowerCase().includes(videoSearch.value.toLowerCase().trim())))
const scope = computed(() => [creators.value.find(row => row.id === creatorId.value)?.name ?? '全部作者', videos.value.find(row => row.id === videoId.value)?.title ?? '全部视频'].join(' / '))
const overviewOption = computed(() => horizontalChart(data.value ? [
  {name: '视频详情打开', value: data.value.totals.video_view.count},
  {name: '领取成功', value: data.value.totals.claim_success.count},
  {name: '领取失败（已上报）', value: data.value.totals.claim_failed.count},
] : [], '事件次数'))
const fullRankingOption = computed(() => horizontalChart((data.value?.ranking ?? []).map(row => ({name: row.title, value: row.claims, id: row.video_id})), '领取人数'))
function selectRank(index: number) {
  const row = data.value?.ranking[index]
  if (row) selectResource(row)
}
const failureOption = computed(() => distributionChart((data.value?.failures ?? []).map(row => ({name: failureLabels[row.reason] ?? row.reason, value: row.count}))))
const channelOption = computed(() => distributionChart((data.value?.channels ?? []).map(row => ({name: row.channel || '未标记渠道', value: row.claims}))))
const channelComparisonOption = computed<EChartsOption>(() => ({
  ...timeChart((data.value?.channels ?? []).map(row => row.channel || '未标记'), [
    {name: '视频详情打开', values: (data.value?.channels ?? []).map(row => row.views)},
    {name: '领取成功', values: (data.value?.channels ?? []).map(row => row.claims)},
  ]), series: ['views', 'claims'].map((key, index) => ({name: index ? '领取成功' : '视频详情打开', type: 'bar', barMaxWidth: 26,
    data: (data.value?.channels ?? []).map(row => row[key as 'views' | 'claims'])})),
}))
const repeatOption = computed(() => distributionChart(data.value ? [
  {name: '期间内首次领取', value: data.value.repeat_claims.resource_visitors},
  {name: '期间内重复领取', value: data.value.repeat_claims.repeat_events},
  {name: '身份缺失，无法去重', value: data.value.repeat_claims.unknown_events},
] : []))
const usageOption = computed(() => data.value ? usageChart(data.value, claimStages) : {})
const eventOption = computed(() => horizontalChart(Object.entries(eventLabels).map(([key, name]) => ({name, value: data.value?.totals[key as EventName]?.count ?? 0})), '次数'))
const hourlyOption = computed(() => {
  const rows = data.value?.hourly ?? []
  const dates = [...new Set(rows.map(row => row.timestamp))].sort()
  return timeChart(dates.map(value => new Date(new Date(value).getTime() + 8 * 3600000).toISOString().slice(5,16).replace('T',' ')),
    ['video_view', 'claim_success'].map(event => ({name: eventLabels[event as EventName], values: dates.map(date => rows.find(row => row.timestamp === date && row.event === event)?.count ?? 0)})))
})
const dailyOption = computed(() => {
  const rows = data.value?.daily ?? []
  const dates = [...new Set(rows.map(row => row.date))].sort()
  const events: EventName[] = detailEvent.value ? [detailEvent.value] : ['video_view', 'claim_success', 'claim_failed']
  return timeChart(dates, events.map(event => ({name: eventLabels[event], values: dates.map(date => rows.find(row => row.date === date && row.event === event)?.count ?? 0)})))
})
const cumulativeOption = computed(() => horizontalChart(data.value ? [
  {name: '三连累计次数', value: data.value.triple_total}, {name: '涉及身份数量', value: data.value.triple_users},
] : [], '累计值'))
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
    const result = await request<Analytics>(`/work/analytics?${analyticsQuery(days.value, creatorId.value, videoId.value)}&source=${source.value}`)
    if (run === generation) {
      data.value = result
      if (!result.identity_available) trendMetric.value = 'count'
      updatedAt.value = new Date().toLocaleTimeString('zh-CN', { hour12: false })
    }
  } catch (cause) { if (run === generation) error.value = errorMessage(cause) }
  finally { if (run === generation) busy.value = false }
}
watch(availableVideos, () => { if (!availableVideos.value.some(video => video.id === videoId.value)) videoId.value = '' }, { flush: 'sync' })
watch([days, creatorId, videoId, source], () => { void load() })
async function loadSchemes() {
  schemeError.value = ''
  try { schemes.value = (await request<{ items: RecommendationScheme[] }>('/work/recommendations')).items }
  catch { schemes.value = []; schemeError.value = '方案名称加载失败，暂显示方案标识。' }
}
function selectResource(row: Analytics['ranking'][number]) { creatorId.value = row.creator_id; videoId.value = row.video_id; openRecords() }
function resetFilters() { creatorId.value = ''; videoId.value = ''; videoSearch.value = ''; days.value = 7; source.value = 'production' }
async function refresh() { recordRefresh.value++; await Promise.all([refreshWorkData(), load(), loadSchemes()]) }
onMounted(() => { void refresh(); if (route.query.view === 'records') openRecords() })
onBeforeUnmount(() => { generation++ })
</script>

<template>
  <div class="growth-page">
    <header class="page-header">
      <div><p class="eyebrow">运营分析</p><h1>领取统计</h1><p class="page-description">全部统计集中展示 · 顶部筛选统一作用于所有图表</p></div>
      <div class="header-actions"><span v-if="updatedAt" class="updated">{{ updatedAt }} 更新</span><button :disabled="busy" @click="refresh">{{ busy ? '刷新中…' : '刷新数据' }}</button></div>
    </header>
    <section class="toolbar" aria-label="统计筛选">
      <div class="filter-top"><div class="segmented" aria-label="统计时间范围"><button v-for="value in [1, 3, 7, 30, 90]" :key="value" :aria-pressed="days === value" @click="days = value">{{ value === 1 ? '今天' : `近 ${value} 天` }}</button></div><label class="source-filter">数据来源<select v-model="source"><option value="production">正式数据</option><option value="test">测试数据</option><option value="all">全部数据</option></select></label></div>
      <div class="filter-fields">
        <label>UP 主<select v-model="creatorId"><option value="">全部 UP 主</option><option v-for="creator in creators" :key="creator.id" :value="creator.id">{{ creator.name }}（{{ creator.uid }}）</option></select></label>
        <label>查找视频<input v-model="videoSearch" type="search" placeholder="输入标题或 BV 号" aria-label="查找视频"></label>
        <label class="video-filter">视频<select v-model="videoId"><option value="">全部视频（{{ matchedVideos.length }}）</option><option v-for="video in matchedVideos" :key="video.id" :value="video.id">{{ video.title }} · {{ video.bvid }}</option></select></label>
        <button class="text-button" @click="resetFilters">重置筛选</button>
      </div>
      <div class="scope-line"><span>{{ days === 1 ? '今天' : `近 ${days} 天` }} · {{ scope }} · 北京时间</span><span v-if="source !== 'production'" class="source-tag">{{ source === 'test' ? '正在查看测试数据' : '包含测试数据' }}</span></div>
    </section>
    <p v-if="loadError" class="notice error" role="alert">筛选列表加载失败 · {{ loadError }} <button @click="refresh">重试</button></p>
    <div v-if="busy" class="panel empty-state" role="status">正在更新所有图表…</div>
    <div v-if="error" class="notice error" role="alert">{{ error }} <button @click="load">重试</button></div>
    <template v-if="data">
      <section class="dashboard-numbers" aria-label="关键数据总览">
        <div><span>领取成功</span><strong>{{ format(data.totals.claim_success.count) }}<small>次</small></strong></div>
        <div><span>领取人数</span><strong>{{ data.identity_available ? format(data.totals.claim_success.visitors) : '—' }}<small>位</small></strong></div>
        <div><span>视频详情打开</span><strong>{{ format(data.totals.video_view.count) }}<small>次</small></strong></div>
        <div><span>领取失败</span><strong>{{ format(data.totals.claim_failed.count) }}<small>次</small></strong></div>
        <div><span>推荐带来领取</span><strong>{{ data.identity_available ? format(recommendationTotals.claims) : '—' }}<small>次</small></strong></div>
        <button class="primary" @click="openRecords">查领取记录 ↓</button>
      </section>
      <p v-if="!data.identity_available" class="notice" role="status">匿名访客识别未启用，人数及推荐归因暂不可用，事件次数正常显示。</p>
      <section class="analysis-group"><div class="group-heading"><h2>领取概况</h2><p>访问趋势、资源表现与领取后的使用情况</p></div><div class="overview-grid overview-primary">
        <article class="panel wide"><div class="section-heading"><h2>访问与领取趋势</h2><div class="detail-controls"><button :aria-pressed="trendMetric === 'count'" @click="trendMetric = 'count'">次数</button><button :disabled="!data.identity_available" :aria-pressed="trendMetric === 'visitors'" @click="trendMetric = 'visitors'">访客 UV</button></div></div><AnalyticsChart :option="trendOption" :height="245" label="每日访问与领取趋势" /></article>
        <article class="panel"><div class="section-heading"><h2>领取表现</h2><small>次数</small></div><AnalyticsChart :option="overviewOption" :height="245" label="访问、领取成功、失败次数对比" /></article>
        <article class="panel wide"><div class="section-heading"><h2>视频领取排行</h2><small>按人数 · 点击条形查记录</small></div><div class="chart-scroll"><AnalyticsChart v-if="data.ranking.length" :option="fullRankingOption" :height="Math.max(260, data.ranking.length * 35)" label="视频领取人数排行" @select="selectRank($event)" /><p v-else class="empty-state">暂无领取记录</p></div></article>
        <article class="panel"><div class="section-heading"><h2>领取后使用</h2><small>{{ format(data.claim_cohort.claims) }} 次领取</small></div><AnalyticsChart :option="usageOption" :height="260" label="已收到事件次数和已关联领取记录数对比" /><p class="mini-note">事件次数表示实际收到的上报，包含重复点击。关联记录数按领取 ID 去重，缺少 ID 时为 0，不表示事件未收到。</p></article>
        </div></section><section class="analysis-group"><div class="group-heading"><h2>渠道与领取构成</h2></div><div class="overview-grid overview-composition"><article class="panel"><h2>失败原因</h2><AnalyticsChart v-if="data.failures.some(row => row.count)" :option="failureOption" :height="260" label="领取失败原因占比" /><p v-else class="empty-state">暂无失败上报</p><p class="mini-note">仅包含客户端成功上报的失败。</p></article>
        <article class="panel"><h2>领取渠道占比</h2><AnalyticsChart v-if="data.channels.some(row => row.claims)" :option="channelOption" :height="260" label="领取渠道环形图" /><p v-else class="empty-state">暂无渠道领取数据</p></article>
        <article class="panel"><h2>首次与重复领取</h2><AnalyticsChart v-if="data.totals.claim_success.count" :option="repeatOption" :height="260" label="首次、重复及身份缺失领取构成" /><p v-else class="empty-state">暂无领取记录</p><p class="mini-note">首次指所选期间内同视频同匿名访客首次出现。</p></article>
        </div></section><section class="analysis-group"><div class="group-heading"><h2>效果与行为分析</h2></div><div class="overview-grid overview-details"><article class="panel wide"><h2>逐小时趋势</h2><AnalyticsChart v-if="data.hourly.length" :option="hourlyOption" :height="260" label="逐小时访问和领取趋势" /><p v-else class="empty-state">暂无逐小时记录</p><p class="mini-note">北京时间，仅显示有事件的时段。</p></article>
        <article class="panel"><h2>各渠道访问与领取</h2><AnalyticsChart v-if="data.channels.length" :option="channelComparisonOption" :height="260" label="渠道访问和领取柱状对比" /><p v-else class="empty-state">暂无渠道数据</p></article>
        <article class="panel wide"><div class="section-heading"><h2>推荐效果</h2><small>曝光 {{ format(recommendationTotals.impressions) }} · 点击 {{ format(recommendationTotals.clicks) }} · 归因领取 {{ data.identity_available ? format(recommendationTotals.claims) : '—' }}</small></div><AnalyticsChart v-if="data.recommendation_effects.length" :option="recommendationOption" :height="280" label="推荐曝光、点击及归因领取比较" /><p v-else class="empty-state">暂无推荐数据</p><p v-if="schemeError" role="status">{{ schemeError }}</p><p class="mini-note">24 小时归因窗口，同一访客、同一视频的有效推荐点击。</p></article>
        <article class="panel"><h2>三连累计</h2><AnalyticsChart :option="cumulativeOption" :height="230" label="三连累计次数及涉及身份数量" /><p class="mini-note">累计值不受日期筛选影响，次数和身份数量单位不同。</p></article>
        <article class="panel wide"><div class="section-heading"><h2>逐日事件</h2><label>行为<select v-model="detailEvent"><option value="">访问、领取与失败</option><option v-for="(label, key) in eventLabels" :key="key" :value="key">{{ label }}</option></select></label></div><AnalyticsChart :option="dailyOption" :height="290" label="每日行为次数变化" /></article>
        <article class="panel"><h2>全部事件汇总</h2><AnalyticsChart :option="eventOption" :height="390" label="所有事件累计次数比较" /></article>
      </div></section>
    </template>
    <AcquisitionPanel v-if="!creatorId && !videoId && source === 'production'" :refresh="recordRefresh" />
    <section ref="recordsAnchor" class="records-anchor" aria-label="具体领取记录"><AnalyticsRecords :refresh-token="recordRefresh" :days="days" :creator-id="creatorId" :video-id="videoId" :source="source" /></section>
    <details class="definitions"><summary>统计口径与历史数据说明</summary><div><p>时间统一按北京时间显示。领取人数按匿名访客去重，更换设备或清理浏览器存储可能被视为新访客。</p><p>领取成功表示后端发放结果，客户端收到结果、下载点击和 Skill 阅读是不同事件。下载点击无法证明下载完成。</p><p>新版本开始区分正式与测试数据、采集视频详情打开并关联领取 ID。历史测试来源和缺失行为无法回补。旧数据仍保留在正式数据中。</p><p v-if="data">{{ data.identity_note }}</p></div></details>
  </div>
</template>
<style scoped src="./analytics.css"></style>

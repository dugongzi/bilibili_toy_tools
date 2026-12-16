/// <reference types="node" />
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { batchImportIds, conversionRate, entryFromLink, analyticsQuery, validateRecommendation, recommendationConflicts, mergeBatchResults, analyticsTrend, topAnalyticsRanking, filterAnalyticsDaily, type Analytics, type RecommendationInput } from './growth.ts'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { eventTimestamp } from './growth.ts'
import { analyticsCsv } from './analytics-export.ts'
import {distributionChart, horizontalChart, timeChart, usageChart} from './analytics-charts.ts'

test('scheduled task list supports filtering and shows retry status', () => {
  const settings = readFileSync(fileURLToPath(new URL('../components/AutoSyncSettings.vue', import.meta.url)), 'utf8')
  const card = readFileSync(fileURLToPath(new URL('../components/AutoSyncAccountCard.vue', import.meta.url)), 'utf8')
  assert.ok(settings.includes('v-model="accountSearch"'))
  assert.ok(settings.includes('v-model="taskFilter"'))
  assert.ok(settings.includes('account in visibleAccounts'))
  assert.ok(card.includes('details.retry.attempt'))
  assert.ok(card.includes('details.retry.next_at'))
  assert.ok(card.includes('details.retries.length'))
})

test('acquisition shows daily and channel charts with direct sync and no JSON upload', () => {
  const view = readFileSync(fileURLToPath(new URL('../components/AcquisitionPanel.vue', import.meta.url)), 'utf8')
  assert.ok(view.includes(':option="dailyOption"'))
  assert.ok(view.includes(':option="channelOption"'))
  assert.ok(view.includes('@click="syncWps"'))
  assert.ok(!view.includes('type="file"'))
  assert.ok(!view.includes('JSON.parse'))
})

test('accounts support selecting creators and syncing the latest videos with a default of one', () => {
  const view = readFileSync(fileURLToPath(new URL('../views/AccountsView.vue', import.meta.url)), 'utf8')
  assert.ok(view.includes('const batchLimit = ref(1)'))
  assert.ok(view.includes('v-model="selectedIds"'))
  assert.ok(view.includes('@change="toggleVisible"'))
  assert.ok(view.includes('@click="syncSelected"'))
  assert.ok(view.includes('for (const [index, creator] of targets.entries())'))
  assert.ok(view.includes('syncWorkLatestVideos(creator, limit, event =>'))
  assert.ok(view.includes('selectedIds.value = failed.map(row => row.id)'))
})

test('received download and copy counts remain visible when claim linkage is missing', () => {
  const data = {totals: {download_click: {count: 1, visitors: 1}, prompt_copy: {count: 1, visitors: 1}, skill_read: {count: 1, visitors: 1}},
    claim_cohort: {claims: 1, stages: {download_click: 0, prompt_copy: 0, skill_read: 1}}}
  const chart = usageChart(data, ['download_click', 'prompt_copy', 'skill_read']) as any
  assert.deepEqual(chart.series[0].data, [1, 1, 1])
  assert.deepEqual(chart.series[1].data, [0, 0, 1])
  assert.equal(chart.series[0].name, '已收到事件次数')
})

test('distribution charts exclude zero slices while comparison charts retain zero values and record IDs', () => {
  const values = [{name: 'A', value: 3, id: 'video-a'}, {name: 'B', value: 0, id: 'video-b'}]
  const pie = distributionChart(values) as any
  assert.equal(pie.series[0].type, 'pie')
  assert.deepEqual(pie.series[0].data, [{name: 'A', value: 3}])
  assert.equal(pie.series[0].stillShowZeroSum, false)
  assert.deepEqual((distributionChart([]) as any).series[0].data, [])
  const bars = horizontalChart(values, '领取人数') as any
  assert.equal(bars.series[0].type, 'bar')
  assert.deepEqual(bars.series[0].data.map((row: any) => row.value), [3, 0])
  assert.equal(bars.series[0].data[0].id, 'video-a')
  assert.equal(bars.yAxis.inverse, true)
})

test('time charts preserve chronological input and use safe rich text tooltips', () => {
  const option = timeChart(['12-14', '12-15'], [{name: '领取', values: [0, 4]}]) as any
  assert.deepEqual(option.xAxis.data, ['12-14', '12-15'])
  assert.deepEqual(option.series[0].data, [0, 4])
  assert.equal(option.tooltip.renderMode, 'richText')
})

test('CSV exports exact video and claim context with escaping and formula protection', () => {
  const rows: Parameters<typeof analyticsCsv>[0] = [{event_id: 'event', timestamp: '2026-12-14T16:00:00.123+00:00',
    event: 'claim_received', video_id: 'video', bvid: 'BV1234567890', title: '=SUM(1,2)"\n中文',
    creator_id: 'creator', device: 'mobile', placement: null, rule: null, source: 'production', reason: null,
    task_id: 'task', claim_id: 'claim', task_title: 'Task', task_kind: 'cloud_drive', channel: 'bilibili'}]
  const csv = analyticsCsv(rows)
  assert.ok(csv.startsWith('\ufeff'))
  assert.ok(csv.includes('2026-12-15 00:00:00.123 +08:00'))
  assert.ok(csv.includes('"\'=SUM(1,2)""\n中文"'))
  assert.ok(csv.includes('"task","claim","event"'))
})

test('video analysis uses video detail opens separately from entry visits', () => {
  const rows: Pick<Analytics, 'daily'> = {daily: [
    {date: '2026-12-13', event: 'page_view', count: 8, visitors: 3},
    {date: '2026-12-13', event: 'video_view', count: 4, visitors: 2},
  ]}
  assert.equal(analyticsTrend(rows, 1, new Date('2026-12-13T12:00:00+08:00'), 'count', 'video_view')[0]?.views, 4)
  assert.equal(analyticsTrend(rows, 1, new Date('2026-12-13T12:00:00+08:00'))[0]?.views, 8)
})

test('event timestamps use Beijing time with milliseconds across date boundaries', () => {
  assert.equal(eventTimestamp('2026-12-14T16:00:00.123456+00:00'), '2026-12-15 00:00:00.123 +08:00')
  assert.equal(eventTimestamp('2026-12-15T00:00:00.123+08:00'), '2026-12-15 00:00:00.123 +08:00')
})

test('analytics shows all chart topics together without tab or topic switching', () => {
  const view = readFileSync(fileURLToPath(new URL('../views/AnalyticsView.vue', import.meta.url)), 'utf8')
  assert.match(view, /class="overview-grid(?:\s[^"]*)?"/)
  for (const heading of ['领取概况', '渠道与领取构成', '效果与行为分析']) {
    assert.ok(view.includes(`<h2>${heading}</h2>`), heading)
  }
  assert.ok(view.includes('class="dashboard-numbers"'))
  assert.ok(!view.includes('activeTab'))
  assert.ok(!view.includes('detailGroup'))
  for (const heading of ['领取表现', '视频领取排行', '失败原因', '领取渠道占比', '首次与重复领取', '逐小时趋势', '推荐效果', '三连累计', '逐日事件', '全部事件汇总']) {
    assert.ok(view.includes(heading), heading)
  }
  assert.ok(view.includes('@select="selectRank($event)"'))
  assert.ok(view.includes('watch([days, creatorId, videoId, source]'))
})

test('analysis summaries use charts and exact records remain available separately', () => {
  const view = readFileSync(fileURLToPath(new URL('../views/AnalyticsView.vue', import.meta.url)), 'utf8')
  assert.ok(!view.includes('<table'))
  for (const option of ['overviewOption', 'fullRankingOption', 'failureOption', 'repeatOption', 'channelOption', 'hourlyOption', 'dailyOption', 'usageOption']) {
    assert.ok(view.includes(`:option="${option}"`))
  }
  assert.ok(view.includes('<AnalyticsRecords'))
  const chart = readFileSync(fileURLToPath(new URL('../components/AnalyticsChart.vue', import.meta.url)), 'utf8')
  assert.ok(chart.includes('PieChart'))
  assert.ok(chart.includes("emit('select', params.dataIndex)"))
})

test('record view prioritizes claim lookup and applies advanced filters explicitly', () => {
  const records = readFileSync(fileURLToPath(new URL('../components/AnalyticsRecords.vue', import.meta.url)), 'utf8')
  assert.ok(records.includes("ref<EventName | ''>('claim_success')"))
  assert.ok(records.includes('@submit.prevent="apply"'))
  assert.ok(records.includes('筛选尚未应用'))
  assert.ok(records.includes('class="row-details"'))
  assert.ok(records.includes("query.set('before_time', cursor.time)"))
  assert.ok(records.includes("if (cutoff.value) query.set('end', cutoff.value)"))
  assert.ok(records.includes('start.value > end.value'))
  assert.ok(!records.includes('watch([event, start, end'))
  const view = readFileSync(fileURLToPath(new URL('../views/AnalyticsView.vue', import.meta.url)), 'utf8')
  assert.ok(view.includes('recordsAnchor.value?.scrollIntoView'))
})

test('dashboard links recent claims and video rows to filtered records', () => {
  const dashboard = readFileSync(fileURLToPath(new URL('../views/DashboardView.vue', import.meta.url)), 'utf8')
  assert.ok(dashboard.includes("view: 'records', video: row.video_id"))
  assert.ok(dashboard.includes("view: 'records', video: video.id"))
  assert.ok(!dashboard.includes('服务端尚未提供领取指标'))
})

test('daily event filtering preserves zero values, sorts newest first and does not mutate API rows', () => {
  const rows: Analytics['daily'] = [
    { date: '2026-12-11', event: 'page_view', count: 0, visitors: 0 },
    { date: '2026-12-13', event: 'claim_success', count: 2, visitors: 1 },
    { date: '2026-12-12', event: 'page_view', count: 4, visitors: 2 },
  ]
  assert.deepEqual(filterAnalyticsDaily(rows, 'page_view').map(row => row.count), [4, 0])
  assert.deepEqual(filterAnalyticsDaily(rows, '').map(row => row.date), ['2026-12-13', '2026-12-12', '2026-12-11'])
  assert.deepEqual(filterAnalyticsDaily(rows, 'skill_read'), [])
  assert.equal(rows[0]?.date, '2026-12-11')
})

test('batch import only sends selected new rows and deduplicates', () => {
  const rows = [
    { bvid: 'BV1234567890', status: 'new' as const },
    { bvid: 'BV1234567891', status: 'exists' as const },
    { bvid: 'BV1234567892', status: 'error' as const },
    { bvid: 'BV1234567893', status: 'imported' as const },
  ]
  assert.deepEqual(batchImportIds(rows, rows.map(row => row.bvid).concat(rows[0]!.bvid)), ['BV1234567890'])
})

test('conversion shows unavailable when denominator is zero', () => {
  assert.equal(conversionRate(0, 0), '—')
  assert.equal(conversionRate(2, 8), '25.00%')
})

test('analytics trend fills missing dates with zero and sums selected events', () => {
  const analytics = { daily: [
    { date: '2026-12-11', event: 'page_view', count: 4, visitors: 2 },
    { date: '2026-12-11', event: 'claim_success', count: 1, visitors: 1 },
    { date: '2026-12-13', event: 'page_view', count: 3, visitors: 3 },
  ] } as Analytics
  assert.deepEqual(analyticsTrend(analytics, 3, new Date('2026-12-13T12:00:00+08:00')), [
    { date: '2026-12-11', views: 4, claims: 1 },
    { date: '2026-12-12', views: 0, claims: 0 },
    { date: '2026-12-13', views: 3, claims: 0 },
  ])
})

test('daily UV trend reads daily visitors separately from event counts and fills gaps', () => {
  const analytics: Pick<Analytics, 'daily'> = { daily: [
    { date: '2026-12-13', event: 'page_view', count: 12, visitors: 3 },
    { date: '2026-12-13', event: 'claim_success', count: 4, visitors: 2 },
  ] }
  assert.deepEqual(analyticsTrend(analytics, 2, new Date('2026-12-13T12:00:00+08:00'), 'visitors'), [
    { date: '2026-12-12', views: 0, claims: 0 },
    { date: '2026-12-13', views: 3, claims: 2 },
  ])
})

test('analytics top ranking is capped at ten and zero denominator remains unavailable', () => {
  const ranking = Array.from({ length: 12 }, (_, index) => ({ video_id: String(index), bvid: '', title: '', creator_id: '', claims: 12 - index }))
  assert.equal(topAnalyticsRanking(ranking).length, 10)
  assert.equal(conversionRate(0, 0), '—')
})

test('resource preview extracts only a real entry parameter', () => {
  assert.equal(entryFromLink('https://example.com/?entry=real-token'), 'real-token')
  assert.throws(() => entryFromLink('https://example.com/?video_id=123'))
})

const valid = (): RecommendationInput => ({ name: '推荐', enabled: true, allow_cross_creator: false, creator_ids: ['creator-a'], count: 3,
  rules: [{ kind: 'selected', probability: 100, limit: 10, days: 7, items: [{ video_id: 'video-a', weight: 1 }] }] })

test('analytics query uses backend UUID filters and omits empty filters', () => {
  assert.equal(analyticsQuery(7, '', ''), 'days=7')
  assert.equal(analyticsQuery(30, 'creator-a', 'video-a'), 'days=30&creator_id=creator-a&video_id=video-a')
})

test('recommendation validates probabilities and integer bounds matching API', () => {
  assert.deepEqual(validateRecommendation(valid()), [])
  const draft = valid()
  draft.rules[0]!.probability = 99
  assert.match(validateRecommendation(draft).join(' '), /100/)
  draft.rules[0]!.probability = 100
  draft.count = 12
  assert.doesNotMatch(validateRecommendation(draft).join(' '), /推荐数量/)
  draft.count = 13
  draft.rules[0]!.items[0]!.weight = 0.5
  assert.match(validateRecommendation(draft).join(' '), /数量/)
  assert.match(validateRecommendation(draft).join(' '), /权重/)
})

test('fixed quotas must be integers and add up to the batch size', () => {
  const draft = valid()
  draft.rules[0]!.quota = 3
  draft.rules[0]!.probability = 0
  assert.deepEqual(validateRecommendation(draft), [])
  draft.rules[0]!.quota = 2
  assert.match(validateRecommendation(draft).join(' '), /名额合计/)
  draft.rules[0]!.quota = 1.5
  assert.match(validateRecommendation(draft).join(' '), /整数/)
})

test('recommendation rejects duplicate authors and selected videos', () => {
  const draft = valid()
  draft.creator_ids.push('creator-a')
  draft.rules[0]!.items.push({ video_id: 'video-a', weight: 10 })
  assert.match(validateRecommendation(draft).join(' '), /作者/)
  assert.match(validateRecommendation(draft).join(' '), /重复/)
})

test('conflicts exclude current version and disabled schemes', () => {
  const schemes = [
    { ...valid(), id: 'self', version: 1 },
    { ...valid(), id: 'other', name: '已有方案', version: 1 },
    { ...valid(), id: 'disabled', enabled: false, version: 1 },
  ]
  assert.deepEqual(recommendationConflicts(valid(), schemes, 'self').map(row => row.id), ['other'])
  assert.deepEqual(recommendationConflicts({ ...valid(), enabled: false }, schemes), [])
})

test('retry merge preserves successes, selection order and untouched errors', () => {
  const row = (bvid: string, status: 'error' | 'imported' | 'new') => ({ bvid, status, title: bvid, owner_name: 'UP' })
  const rows = [row('a', 'imported'), row('b', 'error'), row('c', 'error')]
  assert.deepEqual(mergeBatchResults(rows, [row('b', 'new')]).map(item => item.status), ['imported', 'new', 'error'])
  assert.deepEqual(rows.map(item => item.status), ['imported', 'error', 'error'])
})

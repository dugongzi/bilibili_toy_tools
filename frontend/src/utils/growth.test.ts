/// <reference types="node" />
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { batchImportIds, conversionRate, entryFromLink, analyticsQuery, validateRecommendation, recommendationConflicts, mergeBatchResults, analyticsTrend, topAnalyticsRanking, analyticsTabs, filterAnalyticsDaily, type Analytics, type RecommendationInput } from './growth.ts'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

test('analytics exposes accessible analysis tabs and retains full reporting capabilities', () => {
  const analytics = readFileSync(fileURLToPath(new URL('../views/AnalyticsView.vue', import.meta.url)), 'utf8')
  assert.deepEqual(analyticsTabs.map(tab => tab.label), ['流量与领取', '推荐效果', '数据明细'])
  assert.equal(new Set(analyticsTabs.map(tab => tab.id)).size, 3)
  for (const tab of analyticsTabs) assert.ok(analytics.includes(`id="panel-${tab.id}"`))
  for (const role of ['tablist', 'tab', 'tabpanel']) assert.ok(analytics.includes(`role="${role}"`))
  for (const text of ['事件汇总', '逐日事件', '资源统计', '环节转化', '三连累计', '24 小时', 'aria-selected', 'moveTab($event, index)']) assert.ok(analytics.includes(text))
  assert.ok(analytics.includes('@click="selectResource(row)"'))
  assert.ok(analytics.includes('watch([days, creatorId, videoId]'))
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

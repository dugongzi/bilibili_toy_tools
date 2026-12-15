export const eventLabels = {
  page_view: '入口访问', video_view: '视频详情打开', claim_failed: '领取失败', claim_received: '客户端收到领取结果', claim_open: '打开领取', eligibility_pass: '资格通过', claim_success: '领取发放成功',
  download_click: '下载点击', prompt_unlock: '提示词解锁', prompt_copy: '提示词复制', skill_read: 'Skill 阅读',
  recommendation_impression: '推荐曝光', recommendation_click: '推荐点击',
} as const
export type EventName = keyof typeof eventLabels
export const analyticsTabs = [
  {id: 'traffic', label: '领取概况'},
  {id: 'records', label: '领取记录'},
  {id: 'details', label: '深入分析'},
  {id: 'recommendations', label: '推荐效果'},
] as const
export function filterAnalyticsDaily(rows: Analytics['daily'], event: EventName | '') {
  return rows.filter(row => !event || row.event === event).sort((a, b) => b.date.localeCompare(a.date) || a.event.localeCompare(b.event))
}
export interface Analytics {
  hourly: { timestamp: string; event: EventName; count: number }[]
  channels: { channel: string; views: number; claims: number }[]
  repeat_claims: { resource_visitors: number; repeat_events: number; unknown_events: number }
  claim_cohort: { claims: number; stages: Record<string, number> }
  failures: { reason: string; count: number }[]
  totals: Record<EventName, { count: number; visitors: number }>
  daily: { date: string; event: EventName; count: number; visitors: number }[]
  ranking: { video_id: string; bvid: string; title: string; creator_id: string; claims: number }[]
  recommendation_effects: { scheme_id: string; rule: string; placement: string; impressions: number; clicks: number; claims: number }[]
  triple_users: number; triple_total: number; identity_note: string; identity_available: boolean
}
export interface AnalyticsEventPage {
  items: { event_id: string; timestamp: string; event: EventName; video_id: string; bvid: string; title: string; creator_id: string; device: string; placement: string | null; rule: string | null; source: string; reason: string | null; task_id: string | null; claim_id: string | null; task_title: string | null; task_kind: string | null; channel: string | null }[]
  has_more: boolean
  retention_days: number
  cutoff: string
  next_cursor: { time: string; id: string } | null
}
export function eventTimestamp(value: string) {
  return new Date(new Date(value).getTime() + 8 * 3600000).toISOString().replace('T', ' ').replace('Z', ' +08:00')
}
export interface RecommendationRule {
  quota?: number
  kind: 'latest' | 'hot' | 'selected'; probability: number; limit: number; days: number
  items: { video_id: string; weight: number }[]
}
export interface RecommendationInput {
  name: string; enabled: boolean; allow_cross_creator: boolean; creator_ids: string[]; count: number; rules: RecommendationRule[]
}
export interface RecommendationScheme extends RecommendationInput { id: string; version: number }
export interface RecommendationResult {
  scheme_id: string | null
  recommendation_token?: string
  items: { video_id: string; bvid: string; title: string; cover_url: string; rule: string }[]
}
export interface BatchItem {
  bvid: string; status: 'new' | 'exists' | 'error' | 'imported'; title: string; owner_name: string; error?: string
}
export function batchImportIds(rows: Pick<BatchItem, 'bvid' | 'status'>[], selected: string[]) {
  const allowed = new Set(rows.filter(row => row.status === 'new').map(row => row.bvid))
  return [...new Set(selected)].filter(id => allowed.has(id))
}
export function conversionRate(numerator: number, denominator: number) {
  return denominator ? `${(numerator / denominator * 100).toFixed(2)}%` : '—'
}
export function analyticsTrend(analytics: Pick<Analytics, 'daily'>, days: number, now = new Date(), metric: 'count' | 'visitors' = 'count', viewEvent: EventName = 'page_view') {
  const counts = new Map<string, { views: number; claims: number }>()
  for (const row of analytics.daily) {
    if (row.event !== viewEvent && row.event !== 'claim_success') continue
    const value = counts.get(row.date) ?? { views: 0, claims: 0 }
    if (row.event === viewEvent) value.views += row[metric]
    else value.claims += row[metric]
    counts.set(row.date, value)
  }
  const today = new Date(now.getTime() + 8 * 60 * 60 * 1000)
  const end = Date.UTC(today.getUTCFullYear(), today.getUTCMonth(), today.getUTCDate())
  return Array.from({ length: days }, (_, index) => {
    const date = new Date(end - (days - index - 1) * 86400000).toISOString().slice(0, 10)
    return { date, ...(counts.get(date) ?? { views: 0, claims: 0 }) }
  })
}
export function topAnalyticsRanking(ranking: Analytics['ranking']) {
  return ranking.slice(0, 10)
}
export function entryFromLink(link: string) {
  const entry = new URL(link).searchParams.get('entry')
  if (!entry) throw new Error('资源链接中没有 entry，请重新生成链接。')
  return entry
}
export function analyticsQuery(days: number, creatorId: string, videoId: string) {
  const query = new URLSearchParams({ days: String(days) })
  if (creatorId) query.set('creator_id', creatorId)
  if (videoId) query.set('video_id', videoId)
  return query.toString()
}
export function validateRecommendation(draft: RecommendationInput) {
  const errors: string[] = []
  const integer = (value: number, min: number, max: number) => Number.isInteger(value) && value >= min && value <= max
  if (!draft.name.trim() || draft.name.trim().length > 200) errors.push('方案名称需为 1–200 个字符。')
  if (!draft.creator_ids.length || draft.creator_ids.length > 100 || new Set(draft.creator_ids).size !== draft.creator_ids.length) errors.push('请选择 1–100 位不重复的作者。')
  if (!integer(draft.count, 1, 12)) errors.push('推荐数量需为 1–12 的整数。')
  if (!draft.rules.length || draft.rules.length > 100) errors.push('规则数量需为 1–100。')
  const fixed = draft.rules.some(rule => rule.quota != null)
  if (fixed) {
    if (draft.rules.some(rule => !integer(rule.quota ?? -1, 0, 12))) errors.push('每条规则的固定名额需为 0–12 的整数。')
    if (draft.rules.reduce((sum, rule) => sum + (rule.quota ?? 0), 0) !== draft.count) errors.push('固定名额合计必须等于推荐数量。')
  } else if (draft.rules.reduce((sum, rule) => sum + rule.probability, 0) !== 100) errors.push('规则概率之和必须为 100。')
  for (const [index, rule] of draft.rules.entries()) {
    const prefix = `规则 ${index + 1}`
    if (!['latest', 'hot', 'selected'].includes(rule.kind)) errors.push(`${prefix}类型无效。`)
    if (!integer(rule.probability, 0, 100)) errors.push(`${prefix}概率需为 0–100 的整数。`)
    if (!integer(rule.limit, 1, 100)) errors.push(`${prefix}候选数量需为 1–100 的整数。`)
    if (![1, 3, 7, 30, 90].includes(rule.days)) errors.push(`${prefix}天数无效。`)
    if (rule.items.length > 100 || new Set(rule.items.map(item => item.video_id)).size !== rule.items.length) errors.push(`${prefix}指定视频最多 100 个且不可重复。`)
    if (rule.items.some(item => !item.video_id || !integer(item.weight, 1, 100))) errors.push(`${prefix}需要有效视频和 1–100 的整数权重。`)
  }
  return errors
}
export function recommendationConflicts(draft: RecommendationInput, schemes: RecommendationScheme[], editingId = '') {
  return draft.enabled ? schemes.filter(scheme => scheme.id !== editingId && scheme.enabled && scheme.creator_ids.some(id => draft.creator_ids.includes(id))) : []
}
export function mergeBatchResults(rows: BatchItem[], updates: BatchItem[]) {
  const byId = new Map(updates.map(row => [row.bvid, row]))
  return rows.map(row => byId.get(row.bvid) ?? row)
}

export const apiMode = true
let onUnauthorized = () => {}
export function setUnauthorizedHandler(handler: () => void) { onUnauthorized = handler }

export class ApiError extends Error {
  status: number
  code: string
  requestId: string

  constructor(status: number, code: string, message: string, requestId: string) {
    super(message)
    this.status = status
    this.code = code
    this.requestId = requestId
  }
}

export async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'BilibiliToyTools' },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  })
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    if (response.status === 401 && path !== '/auth/login') {
      onUnauthorized()
      if (!path.startsWith('/auth/') && window.location.pathname !== '/login') window.location.assign('/login')
    }
    throw new ApiError(response.status, error.code ?? 'request_failed', error.message ?? error.detail ?? '请求失败', error.request_id ?? '')
  }
  return response.status === 204 ? undefined as T : response.json()
}

export function createResourceLink(videoId: string) {
  return request<{ url: string }>(`/work/videos/${encodeURIComponent(videoId)}/resource-link`, 'POST')
}

export function createResourcePhrase(videoId: string) {
  return request<{ text: string }>(`/work/videos/${encodeURIComponent(videoId)}/resource-phrase`, 'POST')
}

export interface SyncProgress {
  stage: 'start' | 'list_start' | 'list_done' | 'detail_start' | 'detail_done' | 'detail_failed' | 'write' | 'complete' | 'error'
  done: number
  total: number | null
  limit?: number
  synced_count?: number
  failed_count?: number
  bvid?: string
  index?: number
  title?: string
  status?: number
  message?: string
}
export function syncProgressText(progress: SyncProgress) {
  const count = progress.total === null ? '总数待获取' : `详情 ${progress.done}/${progress.total}`
  const stages = { start: '同步开始', list_start: '正在获取最新视频列表', list_done: '视频列表获取成功',
    detail_start: `正在读取第 ${progress.index} 条详情 · ${progress.bvid}`,
    detail_done: `第 ${progress.index} 条详情读取成功 · ${progress.bvid} · ${progress.title}`,
    detail_failed: `第 ${progress.index} 条已跳过 · ${progress.bvid} · ${progress.message ?? '详情读取失败'}`,
    write: '正在写入数据库', complete: '同步完成', error: `同步失败 · ${progress.message ?? '请求失败'}` }
  return `${stages[progress.stage]}（${count}${progress.limit === undefined ? '' : `，本次最多 ${progress.limit} 条`}）`
}
export async function streamSync(path: string, onProgress: (progress: SyncProgress) => void, signal?: AbortSignal): Promise<number> {
  const response = await fetch(`/api${path}&stream=true`, {
    method: 'POST', credentials: 'same-origin', signal,
    headers: { Accept: 'text/event-stream', 'X-Requested-With': 'BilibiliToyTools' },
  })
  function fail(status: number, message: string, code = 'sync_failed', requestId = ''): never {
    if (status === 401) {
      onUnauthorized()
      if (window.location.pathname !== '/login') window.location.assign('/login')
    }
    throw new ApiError(status, code, message, requestId)
  }
  if (!response.ok) {
    const error = await response.json().catch(() => ({}))
    fail(response.status, error.message ?? error.detail ?? '同步请求失败', error.code, error.request_id)
  }
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) throw new Error('同步进度响应无效')
  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8', { fatal: true })
  let buffer = ''
  let data: string[] = []
  let eventName = ''
  let completed = false
  let syncedCount = 0
  function dispatch() {
    if (!data.length) { eventName = ''; return }
    const progress = JSON.parse(data.join('\n')) as SyncProgress
    data = []
    const failed = eventName === 'error' || progress.stage === 'error'
    eventName = ''
    onProgress(progress)
    if (failed) fail(progress.status ?? 500, progress.message ?? '同步失败')
    if (progress.stage === 'complete') {
      syncedCount = progress.synced_count ?? progress.done
      completed = true
    }
  }
  function consume(final = false) {
    while (buffer.length) {
      const index = buffer.search(/[\r\n]/)
      if (index < 0) break
      if (!final && buffer[index] === '\r' && index === buffer.length - 1) break
      const line = buffer.slice(0, index)
      const length = buffer[index] === '\r' && buffer[index + 1] === '\n' ? 2 : 1
      buffer = buffer.slice(index + length)
      if (!line) dispatch()
      else if (line.startsWith('data:')) data.push(line.slice(5).replace(/^ /, ''))
      else if (line.startsWith('event:')) eventName = line.slice(6).trim()
    }
    if (final) {
      if (buffer.startsWith('data:')) data.push(buffer.slice(5).replace(/^ /, ''))
      buffer = ''
      dispatch()
    }
  }
  try {
    while (true) {
      const chunk = await reader.read()
      buffer += chunk.done ? decoder.decode() : decoder.decode(chunk.value, { stream: true })
      consume(chunk.done)
      if (chunk.done) break
    }
    if (!completed) throw new Error('同步连接中断，未收到完成确认，请刷新确认结果后重试。')
    return syncedCount
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export interface ApiUser {
  id: string
  name: string
  email: string
  enabled: boolean
  is_admin: boolean
}
export interface CreatorProfile {
  profile_synced_at: string | null
  videos_synced_at: string | null
  avatar_url: string
  signature: string
  archive_count: number
  total_likes: number
  official_role: number
  official_title: string
  official_description: string
  official_type: number
}
export function creatorProfile(row: Partial<CreatorProfile>): CreatorProfile {
  return { profile_synced_at: row.profile_synced_at ?? null, videos_synced_at: row.videos_synced_at ?? null, avatar_url: row.avatar_url ?? '', signature: row.signature ?? '',
    archive_count: row.archive_count ?? 0, total_likes: row.total_likes ?? 0,
    official_role: row.official_role ?? 0, official_title: row.official_title ?? '',
    official_description: row.official_description ?? '', official_type: row.official_type ?? -1 }
}
export interface VideoProfile {
  metadata_synced_at: string | null;
  cover_url: string; description: string; duration: number;
  owner_uid: string; owner_name: string; owner_avatar_url: string; owner: Record<string, unknown>;
  likes: number; danmaku: number; reply: number; favorite: number; coin: number; share: number;
  stat: Record<string, unknown>;
}
export function videoProfile(row: Partial<VideoProfile>): VideoProfile {
  return { metadata_synced_at: row.metadata_synced_at ?? null, cover_url: row.cover_url ?? '', description: row.description ?? '', duration: row.duration ?? 0,
    owner_uid: row.owner_uid ?? '', owner_name: row.owner_name ?? '', owner_avatar_url: row.owner_avatar_url ?? '',
    owner: row.owner ?? {}, likes: row.likes ?? 0, danmaku: row.danmaku ?? 0, reply: row.reply ?? 0,
    favorite: row.favorite ?? 0, coin: row.coin ?? 0, share: row.share ?? 0, stat: row.stat ?? {} }
}
export function formatDuration(seconds: number) {
  const value = Math.max(0, Math.floor(seconds))
  return value >= 3600
    ? `${Math.floor(value / 3600)}:${String(Math.floor(value / 60) % 60).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`
    : `${Math.floor(value / 60)}:${String(value % 60).padStart(2, '0')}`
}
export function videoStatistics(video: VideoProfile & { views: number }): Record<string, unknown> {
  return { ...video.stat, view: video.views, like: video.likes, danmaku: video.danmaku, reply: video.reply,
    favorite: video.favorite, coin: video.coin, share: video.share }
}
export function displayStat(value: unknown) {
  return typeof value === 'number' ? value.toLocaleString('zh-CN')
    : typeof value === 'string' ? value : JSON.stringify(value)
}
export const statLabels: Record<string, string> = { aid: 'AV 号', view: '播放', like: '点赞', danmaku: '弹幕',
  reply: '评论', favorite: '收藏', coin: '投币', share: '分享', now_rank: '当前排名', his_rank: '历史排名',
  dislike: '点踩', evaluation: '评价', vt: 'vt' }
export interface RecordModel extends Partial<CreatorProfile>, Partial<VideoProfile> {
  id: string; version: number; name?: string; uid?: string; followers?: number; associated_count?: number;
  creatorId?: string; bvid?: string; title?: string; category?: string; views?: number; likes?: number;
  matrix_group_id?: string | null; toy_url?: string | null; publishedAt?: string; categoryIds?: string[]; createdBy?: string; createdByName?: string;
  updatedByName?: string; createdAt?: string; updatedAt?: string; kind?: string; skip_triple_check?: boolean; intro?: string;
  instruction?: string; skillName?: string; skillDescription?: string; description?: string;
  position?: number; links?: { label: string; url: string; code: string; position: number }[];
}
interface WireRecord extends Omit<RecordModel, 'creatorId' | 'publishedAt' | 'categoryIds' | 'createdBy' | 'createdByName' | 'updatedByName' | 'createdAt' | 'updatedAt' | 'skillName' | 'skillDescription'> {
  creator_id?: string; published_at?: string; category_ids?: string[]; created_by?: string;
  created_by_name?: string; updated_by_name?: string; created_at?: string; updated_at?: string;
  skill_name?: string; skill_description?: string;
}
function fromWire(row: WireRecord): RecordModel {
  return { ...row, creatorId: row.creator_id, publishedAt: row.published_at, categoryIds: row.category_ids,
    createdBy: row.created_by, createdByName: row.created_by_name, updatedByName: row.updated_by_name,
    createdAt: row.created_at, updatedAt: row.updated_at, skillName: row.skill_name, skillDescription: row.skill_description }
}
export interface PageResult { items: RecordModel[]; total: number; page: number; pageSize: number }
export async function listRecords(path: string, page = 1, parameters: Record<string, string | number> = {}): Promise<PageResult> {
  const separator = path.includes('?') ? '&' : '?'
  const query = new URLSearchParams({ page: String(page), page_size: '50', ...Object.fromEntries(Object.entries(parameters).map(([key, value]) => [key, String(value)])) })
  const result = await request<{ items: WireRecord[]; total: number; page: number; page_size: number }>(`${path}${separator}${query}`)
  return { items: result.items.map(fromWire), total: result.total, page: result.page, pageSize: result.page_size }
}
export async function allRecords(path: string): Promise<RecordModel[]> {
  const first = await listRecords(path)
  const rows = [...first.items]
  for (let page = 2; (page - 1) * first.pageSize < first.total; page++) rows.push(...(await listRecords(path, page)).items)
  return rows
}
export async function saveRecord(path: string, body: unknown, editing: boolean) {
  return fromWire(await request<WireRecord>(path, editing ? 'PUT' : 'POST', body))
}

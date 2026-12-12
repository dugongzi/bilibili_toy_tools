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
    throw new ApiError(response.status, error.code ?? 'request_failed', error.message ?? '请求失败', error.request_id ?? '')
  }
  return response.status === 204 ? undefined as T : response.json()
}

export interface ApiUser {
  id: string
  name: string
  email: string
  enabled: boolean
  is_admin: boolean
}
export interface CreatorProfile {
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
  return { avatar_url: row.avatar_url ?? '', signature: row.signature ?? '',
    archive_count: row.archive_count ?? 0, total_likes: row.total_likes ?? 0,
    official_role: row.official_role ?? 0, official_title: row.official_title ?? '',
    official_description: row.official_description ?? '', official_type: row.official_type ?? -1 }
}
export interface RecordModel extends Partial<CreatorProfile> {
  id: string; version: number; name?: string; uid?: string; followers?: number;
  creatorId?: string; bvid?: string; title?: string; category?: string; views?: number; likes?: number;
  publishedAt?: string; categoryIds?: string[]; createdBy?: string; createdByName?: string;
  updatedByName?: string; createdAt?: string; updatedAt?: string; kind?: string; intro?: string;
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
export async function listRecords(path: string, page = 1): Promise<PageResult> {
  const separator = path.includes('?') ? '&' : '?'
  const result = await request<{ items: WireRecord[]; total: number; page: number; page_size: number }>(`${path}${separator}page=${page}&page_size=50`)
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

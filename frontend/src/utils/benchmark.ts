import { computed, ref } from 'vue'
import { currentUser } from './auth'
import { allRecords, creatorProfile, listRecords, request, saveRecord, streamSync, type SyncProgress, videoProfile, type VideoProfile, type CreatorProfile, type RecordModel } from './api'

export interface BenchmarkCreator extends CreatorProfile {
  id: string; version: number; uid: string; name: string; followers: number;
  categoryIds: string[]; createdBy: string; createdByName: string; createdAt: string
}
export interface BenchmarkCategory { id: string; name: string; version: number }
export interface BenchmarkVideo extends VideoProfile {
  id: string; version: number; creatorId: string; bvid: string; uid: string; title: string; category: string; views: number; publishedAt: string; categoryIds: string[]
}
export interface BenchmarkSummary {
  creator_count: number; video_count: number; views: number; likes: number;
  creators: { id: string; uid: string; video_count: number; views: number; likes?: number; average_views: number; average_engagement_rate: number | null }[]
}
export function creatorName(creator: BenchmarkCreator) { return creator.createdByName }
export function normalizeUid(uid: string) { return uid.replace(/^0+(?=\d)/, '') }
export function parseCreatorUid(input: string) {
  if (/^[0-9]{1,32}$/.test(input.trim()) && normalizeUid(input.trim()) !== '0') return normalizeUid(input.trim())
  let url: URL
  try { url = new URL(input.trim()) } catch { throw new Error('请输入完整的 UP 主主页链接。') }
  const match = url.pathname.match(/^\/(\d{1,32})\/?$/)
  if (['bili2233.cn', 'www.bili2233.cn', 'b23.tv'].includes(url.hostname)) return input.trim()
  if (!['http:', 'https:'].includes(url.protocol) || url.hostname !== 'space.bilibili.com' || url.port || url.username || url.password || !match || normalizeUid(match[1]) === '0') {
    throw new Error('请输入有效的 space.bilibili.com/数字UID 主页链接。')
  }
  return normalizeUid(match[1])
}
function creatorFromRecord(row: RecordModel): BenchmarkCreator {
  return { ...creatorProfile(row), id: row.id, version: row.version, uid: row.uid!, name: row.name!, followers: row.followers!,
    categoryIds: row.categoryIds!, createdBy: row.createdBy!, createdByName: row.createdByName!, createdAt: row.createdAt! }
}
export function createBenchmarkStore() {
  const benchmarkCreators = ref<BenchmarkCreator[]>([])
  const benchmarkCategories = ref<BenchmarkCategory[]>([])
  const benchmarkVideoCategories = ref<BenchmarkCategory[]>([])
  const benchmarkVideos = ref<BenchmarkVideo[]>([])
  const benchmarkIdentity = computed(() => currentUser.value)
  const summary = ref<BenchmarkSummary | null>(null)
  const resourceErrors = ref<Record<string, string>>({})
  const videoTotal = ref(0)
  let videoSequence = 0
  const sequences: Record<string, number> = {}
  async function loadResource(key: string, action: () => Promise<() => void>) {
    const sequence = sequences[key] = (sequences[key] ?? 0) + 1
    try {
      const apply = await action()
      if (sequences[key] !== sequence) return
      apply()
      delete resourceErrors.value[key]
    } catch (cause) {
      if (sequences[key] === sequence) resourceErrors.value[key] = cause instanceof Error ? cause.message : '加载失败'
    }
  }
  async function loadBenchmarkData() {
    await Promise.all([
      loadResource('账号', async () => { const rows = await allRecords('/benchmark/creators'); return () => { benchmarkCreators.value = rows.map(creatorFromRecord) } }),
      loadResource('分类', async () => { const rows = await allRecords('/benchmark/categories'); return () => { benchmarkCategories.value = rows.map(row => ({ id: row.id, name: row.name!, version: row.version })) } }),
      loadResource('视频分类', async () => { const rows = await allRecords('/benchmark/categories?kind=video'); return () => { benchmarkVideoCategories.value = rows.map(row => ({ id: row.id, name: row.name!, version: row.version })) } }),
      loadResource('统计汇总', async () => { const result = await request<BenchmarkSummary>('/benchmark/summary'); return () => { summary.value = result } }),
    ])
  }
  async function loadVideos(page: number, parameters: Record<string, string | number>) {
    const sequence = ++videoSequence
    try {
      const result = await listRecords('/benchmark/videos', page, parameters)
      if (sequence !== videoSequence) return
      const uids = new Map(benchmarkCreators.value.map(row => [row.id, row.uid]))
      benchmarkVideos.value = result.items.map(row => ({ ...videoProfile(row), id: row.id, version: row.version, creatorId: row.creatorId!, bvid: row.bvid!,
        categoryIds: row.categoryIds ?? [], category: row.category ?? '未分类', uid: uids.get(row.creatorId!) ?? row.owner_uid ?? '', title: row.title!, views: row.views!, publishedAt: row.publishedAt! }))
      videoTotal.value = result.total
      delete resourceErrors.value['视频']
    } catch (cause) {
      if (sequence === videoSequence) resourceErrors.value['视频'] = cause instanceof Error ? cause.message : '加载失败'
    }
  }
  function findCreator(uid: string) {
    const creator = benchmarkCreators.value.find(item => item.uid === uid)
    if (!creator) throw new Error('账号已变化，请刷新后重试。')
    return creator
  }
  function findCategory(id: string) {
    const category = benchmarkCategories.value.find(item => item.id === id)
    if (!category) throw new Error('分类已变化，请刷新后重试。')
    return category
  }
  async function addBenchmarkCreator(uid: string) { await saveRecord('/benchmark/creators/import', { uid }, false) }
  async function createBenchmarkCreatorManually(uid: string, name: string, avatar_url: string) {
    await saveRecord('/benchmark/creators', { uid, name, avatar_url }, false)
  }
  async function refreshBenchmarkCreator(uid: string) {
    const creator = findCreator(uid)
    await request(`/benchmark/creators/${creator.id}/refresh`, 'POST', { version: creator.version })
  }
  async function updateBenchmarkCreator(uid: string, name: string, categoryIds: string[]) {
    const creator = findCreator(uid)
    await saveRecord(`/benchmark/creators/${creator.id}`, { name, followers: creator.followers, category_ids: categoryIds, version: creator.version }, true)
  }
  async function deleteBenchmarkCreator(uid: string) {
    const creator = findCreator(uid)
    return request<{ deleted_videos: number }>(`/benchmark/creators/${creator.id}?version=${creator.version}`, 'DELETE')
  }
  async function syncBenchmarkCreator(uid: string, limit: number, onProgress: (progress: SyncProgress) => void, signal?: AbortSignal) {
    const creator = findCreator(uid)
    return streamSync(`/benchmark/creators/${creator.id}/sync?version=${creator.version}&limit=${limit}`, onProgress, signal)
  }
  async function importBenchmarkVideo(uid: string, bvid: string) { await saveRecord('/benchmark/videos/import', { creator_id: findCreator(uid).id, bvid }, false) }
  async function importBenchmarkVideosBatch(inputs: string[]) { return request<{ results: { input: string; bvid?: string; status: 'imported' | 'exists' | 'failed'; creator_uid?: string; creator_name?: string; error?: string }[] }>('/benchmark/videos/import-batch', 'POST', { inputs }) }
  async function createBenchmarkCategory(name: string) { await saveRecord('/benchmark/categories', { name }, false) }
  async function renameBenchmarkCategory(id: string, name: string) { await saveRecord(`/benchmark/categories/${id}`, { name, version: findCategory(id).version }, true) }
  async function deleteBenchmarkCategory(id: string) { return request<{ affected_creators: number }>(`/benchmark/categories/${id}?version=${findCategory(id).version}`, 'DELETE') }
  return { benchmarkCreators, benchmarkCategories, benchmarkVideoCategories, benchmarkVideos, benchmarkIdentity, summary, resourceErrors, videoTotal, loadBenchmarkData, loadVideos,
    addBenchmarkCreator, createBenchmarkCreatorManually, refreshBenchmarkCreator, updateBenchmarkCreator, deleteBenchmarkCreator, syncBenchmarkCreator, importBenchmarkVideo, importBenchmarkVideosBatch, createBenchmarkCategory, renameBenchmarkCategory, deleteBenchmarkCategory }
}
export async function updateBenchmarkVideo(video: BenchmarkVideo, title: string, category: string, categoryIds: string[] = video.categoryIds) {
  await saveRecord(`/benchmark/videos/${video.id}`, { title, category, category_ids: categoryIds, version: video.version }, true)
}
export async function deleteBenchmarkVideo(video: BenchmarkVideo) { await request(`/benchmark/videos/${video.id}?version=${video.version}`, 'DELETE') }

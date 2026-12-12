import { computed, ref } from 'vue'
import { currentUser } from './auth'
import { allRecords, creatorProfile, request, saveRecord, streamSync, type SyncProgress, videoProfile, type VideoProfile, type CreatorProfile, type RecordModel } from './api'

export interface BenchmarkCreator extends CreatorProfile {
  id: string
  version: number
  uid: string
  name: string
  followers: number
  categoryIds: string[]
  createdBy: string
  createdByName: string
  createdAt: string
}
export interface BenchmarkCategory { id: string; name: string; version: number }
export interface BenchmarkVideo extends VideoProfile { id: string; bvid: string; uid: string; title: string; category: string; views: number; publishedAt: string }

export const benchmarkCreators = ref<BenchmarkCreator[]>([])
export const benchmarkCategories = ref<BenchmarkCategory[]>([])
export const benchmarkVideos = ref<BenchmarkVideo[]>([])
export const benchmarkIdentity = computed(() => currentUser.value)
export function creatorName(creator: BenchmarkCreator) { return creator.createdByName }
export function normalizeUid(uid: string) { return uid.replace(/^0+(?=\d)/, '') }
export function parseCreatorUid(input: string) {
  let url: URL
  try { url = new URL(input.trim()) } catch { throw new Error('请输入完整的 UP 主主页链接。') }
  const match = url.pathname.match(/^\/(\d{1,32})\/?$/)
  if (!['http:', 'https:'].includes(url.protocol) || url.hostname !== 'space.bilibili.com' || url.port || url.username || url.password || !match || normalizeUid(match[1]) === '0') {
    throw new Error('请输入有效的 space.bilibili.com/数字UID 主页链接。')
  }
  return normalizeUid(match[1])
}
function creatorFromRecord(row: RecordModel): BenchmarkCreator {
  return { ...creatorProfile(row), id: row.id, version: row.version, uid: row.uid!, name: row.name!, followers: row.followers!,
    categoryIds: row.categoryIds!, createdBy: row.createdBy!, createdByName: row.createdByName!, createdAt: row.createdAt! }
}
export function clearBenchmarkData() {
  benchmarkCreators.value = []
  benchmarkCategories.value = []
  benchmarkVideos.value = []
}
export async function loadBenchmarkData() {
  const [creators, categories, videos] = await Promise.all([
    allRecords('/benchmark/creators'), allRecords('/benchmark/categories'), allRecords('/benchmark/videos'),
  ])
  benchmarkCreators.value = creators.map(creatorFromRecord)
  benchmarkCategories.value = categories.map(row => ({ id: row.id, name: row.name!, version: row.version }))
  const uids = new Map(creators.map(row => [row.id, row.uid!]))
  benchmarkVideos.value = videos.map(row => ({ ...videoProfile(row), id: row.id, bvid: row.bvid!, category: row.category ?? '未分类', uid: uids.get(row.creatorId!) ?? '',
    title: row.title!, views: row.views!, publishedAt: row.publishedAt! }))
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
export async function addBenchmarkCreator(uid: string) {
  await saveRecord('/benchmark/creators/import', { uid }, false)
}
export async function updateBenchmarkCreator(uid: string, name: string, categoryIds: string[]) {
  const creator = findCreator(uid)
  await saveRecord(`/benchmark/creators/${creator.id}`, { name, followers: creator.followers, category_ids: categoryIds, version: creator.version }, true)
}
export async function deleteBenchmarkCreator(uid: string) {
  const creator = findCreator(uid)
  await request(`/benchmark/creators/${creator.id}?version=${creator.version}`, 'DELETE')
}
export async function syncBenchmarkCreator(uid: string, limit: number, onProgress: (progress: SyncProgress) => void, signal?: AbortSignal) {
  const creator = findCreator(uid)
  return streamSync(`/benchmark/creators/${creator.id}/sync?version=${creator.version}&limit=${limit}`, onProgress, signal)
}
export async function importBenchmarkVideo(uid: string, bvid: string) {
  await saveRecord('/benchmark/videos/import', { creator_id: findCreator(uid).id, bvid }, false)
}
export async function createBenchmarkCategory(name: string) {
  await saveRecord('/benchmark/categories', { name }, false)
}
export async function renameBenchmarkCategory(id: string, name: string) {
  await saveRecord(`/benchmark/categories/${id}`, { name, version: findCategory(id).version }, true)
}
export async function deleteBenchmarkCategory(id: string) {
  await request(`/benchmark/categories/${id}?version=${findCategory(id).version}`, 'DELETE')
}

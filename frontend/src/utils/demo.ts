import { ref, watch } from 'vue'
import { currentUser } from './auth'
import { allRecords, ApiError, creatorProfile, request, saveRecord, streamSync, type SyncProgress, videoProfile, type VideoProfile, type CreatorProfile, type RecordModel } from './api'

export type VideoTask = ({ id?: string; version?: number; skipTripleCheck?: boolean } & ({
  kind: 'qwen-office'; title: string; intro: string; instruction: string; skillName: string; skillDescription: string
} | {
  kind: 'cloud-drive'; title: string; description: string; links: { label: string; url: string; code: string }[]
}))

export interface WorkCreator extends CreatorProfile {
  toyUrl: string
  id: string; version: number; uid: string; name: string; initials: string; followers: number; updatedAt: string; color: string; categoryIds: string[]
}
export interface DemoVideo extends VideoProfile {
  matrixGroupId?: string | null
  id: string; version: number; creatorId: string; bvid: string; uid: string; title: string; category: string;
  views: number; publishedAt: string; tasks: VideoTask[]; categoryIds: string[]
}
export interface ParsedDemoVideo {
  video: VideoProfile & { bvid: string; title: string; category: string; views: number; publishedAt: string }
  creator: CreatorProfile & { uid: string; name: string; followers: number }
}
export interface WorkCategory { id: string; name: string; version: number }
export const creatorCategories = ref<WorkCategory[]>([])
export const videoCategories = ref<WorkCategory[]>([])
export const creators = ref<WorkCreator[]>([])
export const videos = ref<DemoVideo[]>([])
export const loading = ref(false)
export const loadError = ref('')
let generation = 0

watch(() => currentUser.value.id, () => {
  generation++
  creators.value = []
  videos.value = []
  creatorCategories.value = []
  videoCategories.value = []
  loadError.value = ''
  loading.value = false
}, { flush: 'sync' })

function taskFromRecord(row: RecordModel): VideoTask {
  const identity = { skipTripleCheck: row.skip_triple_check ?? false, id: row.id, version: row.version, title: row.title! }
  return row.kind === 'qwen_office'
    ? { ...identity, kind: 'qwen-office', intro: row.intro!, instruction: row.instruction!, skillName: row.skillName!, skillDescription: row.skillDescription! }
    : { ...identity, kind: 'cloud-drive', description: row.description!, links: row.links!.map(link => ({ label: link.label, url: link.url, code: link.code })) }
}

export function errorMessage(cause: unknown) {
  if (cause instanceof ApiError && cause.status === 409) return `${cause.message}。请刷新数据后重新打开编辑窗口。`
  return cause instanceof Error ? cause.message : '请求失败，请稍后重试。'
}

export async function loadWorkData() {
  const owner = currentUser.value.id
  const run = ++generation
  loading.value = true
  loadError.value = ''
  try {
    const [creatorRows, videoRows, creatorCategoryRows, videoCategoryRows] = await Promise.all([allRecords('/work/creators'), allRecords('/work/videos'), allRecords('/work/categories?kind=creator'), allRecords('/work/categories?kind=video')])
    const taskRows = await Promise.all(videoRows.map(video => allRecords(`/work/videos/${video.id}/tasks`)))
    if (run !== generation || currentUser.value.id !== owner) return
    const nextCreators = creatorRows.map(row => ({ ...creatorProfile(row), toyUrl: row.toy_url ?? '', id: row.id, version: row.version, uid: row.uid!, name: row.name!,
      initials: Array.from(row.name!)[0] ?? '', followers: row.followers!, updatedAt: row.updatedAt!, color: '#f8e4ec', categoryIds: row.categoryIds ?? [] }))
    const uids = new Map(nextCreators.map(creator => [creator.id, creator.uid]))
    const nextVideos = videoRows.map((row, index) => ({ ...videoProfile(row), id: row.id, version: row.version, creatorId: row.creatorId!, bvid: row.bvid!,
      uid: uids.get(row.creatorId!) ?? '', title: row.title!, category: row.category!, views: row.views!, publishedAt: row.publishedAt!,
      matrixGroupId: row.matrix_group_id, tasks: taskRows[index]!.map(taskFromRecord), categoryIds: row.categoryIds ?? [] }))
    creatorCategories.value = creatorCategoryRows.map(row => ({ id: row.id, name: row.name!, version: row.version }))
    videoCategories.value = videoCategoryRows.map(row => ({ id: row.id, name: row.name!, version: row.version }))
    creators.value = nextCreators
    videos.value = nextVideos
  } catch (cause) {
    if (run === generation) {
      creators.value = []
      videos.value = []
      loadError.value = errorMessage(cause)
    }
    throw cause
  } finally {
    if (run === generation) loading.value = false
  }
}

export async function refreshWorkData() {
  try { await loadWorkData() } catch { /* loadError is displayed by the page. */ }
}
export async function importWorkCreator(uid: string) {
  await saveRecord('/work/creators/import', { uid }, false)
}
export async function createWorkCreatorManually(uid: string, name: string, avatar_url: string) {
  await saveRecord('/work/creators', { uid, name, avatar_url }, false)
}
export async function refreshWorkCreator(creator: WorkCreator) {
  await request(`/work/creators/${creator.id}/refresh`, 'POST', { version: creator.version })
}
export async function renameWorkCreator(creator: WorkCreator, name: string, categoryIds: string[] = creator.categoryIds, toyUrl = creator.toyUrl) {
  await saveRecord(`/work/creators/${creator.id}`, { version: creator.version, name, followers: creator.followers, category_ids: categoryIds, toy_url: toyUrl.trim() || null }, true)
}
export async function deleteWorkCreator(creator: WorkCreator) {
  await request(`/work/creators/${creator.id}?version=${creator.version}`, 'DELETE')
}
export async function syncWorkLatestVideos(creator: WorkCreator, limit: number, onProgress: (progress: SyncProgress) => void, signal?: AbortSignal) {
  return streamSync(`/work/creators/${creator.id}/sync?version=${creator.version}&limit=${limit}`, onProgress, signal)
}
export async function previewWorkVideo(input: string): Promise<ParsedDemoVideo> {
  const result = await request<{ creator: ParsedDemoVideo['creator']; video: VideoProfile & { bvid: string; title: string; category: string; views: number; published_at: string } }>('/work/videos/preview', 'POST', { input })
  return { creator: result.creator, video: { ...result.video, publishedAt: result.video.published_at } }
}
export async function importWorkVideo(input: string) {
  return saveRecord('/work/videos/import-link', { input }, false)
}
export async function updateWorkVideo(video: DemoVideo, title: string, category: string, categoryIds: string[] = video.categoryIds) {
  await saveRecord(`/work/videos/${video.id}`, { version: video.version, title, category, category_ids: categoryIds }, true)
}
export async function deleteWorkVideo(video: DemoVideo) {
  await request(`/work/videos/${video.id}?version=${video.version}`, 'DELETE')
}
export async function replaceWorkTasks(video: DemoVideo, tasks: VideoTask[]) {
  const taskVersions = Object.fromEntries(video.tasks.map(task => [task.id!, task.version!]))
  const body = tasks.map((task, position) => task.kind === 'qwen-office'
    ? { kind: 'qwen_office', skip_triple_check: !!task.skipTripleCheck, title: task.title, intro: task.intro, instruction: task.instruction, skill_name: task.skillName, skill_description: task.skillDescription, position, links: [] }
    : { kind: 'cloud_drive', skip_triple_check: !!task.skipTripleCheck, title: task.title.trim() || '网盘资料', description: task.description, position, links: task.links.map((link, index) => ({ ...link, label: link.label.trim() || '下载地址', position: index })) })
  await request(`/work/videos/${video.id}/tasks`, 'PUT', { version: video.version, task_versions: taskVersions, tasks: body })
}

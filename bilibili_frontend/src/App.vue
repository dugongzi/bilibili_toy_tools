<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {author, share, toy, video, user} from 'bilibili-toy'
import {
  eventPayload,
  claimIdentity,
  recommendationItems,
  visitorId,
  recommendationMetadata as batchMetadata,
  recommendationExpired,
  clickedRecommendation
} from './growth.mjs'
import qwenworkLogo from './assets/qwenwork-logo.png'
import {apiFetch} from './api'
import {createAnalyticsQueue} from './analytics-queue.mjs'
import {formatDateTime} from './date-time.mjs'
import ToastNotice from './components/ToastNotice.vue'
import ResourcePhraseDecoder from './components/ResourcePhraseDecoder.vue'

type Resource = {
  id: string;
  bvid: string;
  title: string;
  description: string;
  cover_url: string;
  published_at: string;
  views: number;
  duration: number | string;
  categories: string[]
  entry?: string
  toy_url?: string
}
type Creator = { uid: number | string; name: string; avatar_url: string; signature: string }
type Promo = {
  enabled: boolean;
  banner_enabled: boolean;
  two_step_unlock: boolean;
  brand_name: string;
  download_url: string;
  download_url_macos?: string;
  h5_url: string;
  banner_headline: string;
  banner_title: string;
  banner_desc: string;
  banner_tag: string;
  banner_pill1: string;
  banner_pill2: string;
  banner_foot: string;
  banner_btn: string;
  modal_title: string;
  modal_sub: string;
  perk1_top: string;
  perk1_bot: string;
  perk2_top: string;
  perk2_bot: string;
  perk3_top: string;
  perk3_bot: string;
  modal_btn: string;
  os_text: string
}
type PublicData = { creator: Creator; videos: Resource[]; promo?: Promo; from_bvid?: string; source_video?: Resource | null; total: number; all_total: number; page: number; categories: string[] }
type Task = {
  id: string;
  kind: 'qwen_office' | 'cloud_drive';
  title: string;
  intro: string;
  instruction?: string;
  skill_url?: string;
  skill_expires_at?: number;
  skill_name?: string;
  skill_description?: string;
  description?: string;
  links?: { id: string; label: string; url: string; code: string }[]
}
type Claim = {
  local_preview: boolean;
  claim_token: string;
  claim_id?: string;
  claim_expires_at?: number;
  triple_completed: boolean;
  triple_count: number | null;
  identity_available: boolean;
  tasks: Task[];
  download_url: string;
  download_url_macos?: string;
  two_step_unlock: boolean
}

type Placement = 'claim'
type RecommendationItem = {
  video_id: string;
  rule: string;
  bvid: string;
  title: string;
  cover_url: string;
  same_creator?: boolean;
  entry?: string
  toy_url?: string
}
type RecommendationBatch = {
  scheme_id: string | null;
  items: RecommendationItem[];
  recommendation_token?: string;
  expires_at?: string
}
type RecommendationClick = {
  video_id: string;
  scheme_id: string;
  placement: Placement;
  recommendation_token: string;
  recommendation_click_id: string
}
type RankingItem = { video_id: string; title: string; claims: number }
let entryId = new URLSearchParams(window.location.search).get('entry') || ''
const channelValue = new URLSearchParams(window.location.search).get('utm_source') || ''
const analyticsChannel = /^[A-Za-z0-9_.-]{1,64}$/.test(channelValue) ? channelValue : undefined
let anonymousVisitor = ''

function anonymousContext() {
  if (!anonymousVisitor) {
    let storage: Storage | undefined
    let sessionStorage: Storage | undefined
    try {
      storage = window.localStorage
    } catch { /* 尝试会话存储 */
    }
    try {
      sessionStorage = window.sessionStorage
    } catch { /* 使用内存访客 ID */
    }
    anonymousVisitor = visitorId(storage, () => crypto.randomUUID(), sessionStorage)
  }
  return {
    visitor_id: anonymousVisitor,
    event_id: crypto.randomUUID(),
    device: /android|iphone|ipad|ipod|mobile/i.test(navigator.userAgent) ? 'mobile' : 'pc'
  }
}

function trackDownload() {
  const resource = selected.value || resources.value.find(resource => resource.bvid === fromBvid.value) || resources.value[0]
  if (resource) track('download_click', resource.id)
}

let analyticsQueue: ReturnType<typeof createAnalyticsQueue> | undefined
function queueAnalytics() {
  if (!analyticsQueue) {
    let storage: Storage | undefined
    try { storage = window.localStorage } catch { /* Keep an in-memory queue. */ }
    analyticsQueue = createAnalyticsQueue((path: string, payload: unknown) => apiFetch(path, {
      method: 'POST', headers: {'Content-Type': 'application/json', 'X-Requested-With': 'BilibiliToyTools'},
      keepalive: true, signal: AbortSignal.timeout(15000), body: JSON.stringify(payload),
    }), storage)
    window.addEventListener('online', () => { void analyticsQueue?.flush() })
  }
  return analyticsQueue
}
function track(event: string, videoId: string, recommendation?: {
  scheme_id?: string; placement?: Placement; recommendation_token?: string;
  task_id?: string; claim_id?: string; reason?: string
}, context = anonymousContext()) {
  if (!videoId) return
  const metadata = {channel: analyticsChannel, ...recommendation}
  if (selected.value?.id === videoId && claim.value?.claim_id) metadata.claim_id = claim.value.claim_id
  const path = `/api/${localPreview ? 'local-preview' : 'public'}/videos/${encodeURIComponent(videoId)}/events`
  return queueAnalytics().push(path, eventPayload(event, context.visitor_id, context.event_id, context.device, metadata))
}

const rankingOpen = ref(false)
const phraseOpen = ref(false)
const unlockToken = ref('')
let unlockTimer: ReturnType<typeof setTimeout> | undefined

function resetUnlock() {
  clearTimeout(unlockTimer)
  unlockToken.value = ''
}

function acceptUnlock(token: string) {
  resetUnlock()
  unlockToken.value = token
  unlockTimer = setTimeout(() => {
    resetUnlock()
    if (!claim.value) showToast('口令验证已过期，请重新输入。')
  }, 900000)
}
const rankingDialog = ref<HTMLElement | null>(null)
let rankingPreviousFocus: HTMLElement | null = null

function openRanking() {
  rankingPreviousFocus = document.activeElement as HTMLElement | null
  rankingOpen.value = true
  void loadRanking()
  void nextTick(() => rankingDialog.value?.focus())
}

function closeRanking() {
  rankingOpen.value = false
  rankingPreviousFocus?.focus()
}

const rankingDays = ref(7)
const ranking = ref<RankingItem[]>([])
const rankingStatus = ref('')
let rankingVersion = 0

async function loadRanking() {
  const version = ++rankingVersion
  rankingStatus.value = '正在加载排行榜…'
  try {
    const response = await apiFetch(`/api/public/entry/${encodeURIComponent(entryId)}/ranking?days=${rankingDays.value}`, {signal: AbortSignal.timeout(15000)})
    if (!response.ok) throw new Error()
    const data = await response.json() as { items: RankingItem[] }
    if (version !== rankingVersion) return
    ranking.value = data.items
    rankingStatus.value = data.items.length ? '' : '暂无排行数据'
  } catch {
    if (version === rankingVersion) rankingStatus.value = '排行榜暂不可用，请重试。'
  }
}

watch(rankingDays, () => {
  void loadRanking()
})

async function openRanked(item: RankingItem) {
  const sourceEntry = entryId
  let resource = resources.value.find(resource => resource.id === item.video_id)
  if (!resource) {
    try {
      const response = await apiFetch(`/api/public/entry?${new URLSearchParams({entry: entryId, video_id: item.video_id})}`, {signal: AbortSignal.timeout(15000)})
      if (!response.ok) throw new Error()
      resource = ((await response.json()) as PublicData).source_video || undefined
    } catch { if (sourceEntry === entryId) rankingStatus.value = '该资源暂时无法打开，请重试。'; return }
  }
  if (sourceEntry !== entryId) return
  if (resource) {
    closeRanking()
    openModal(resource)
  }
}

const recommendationBatches = ref<Record<string, RecommendationBatch>>({})
const recommendationLoading = ref<Record<string, boolean>>({})
const recommendationErrors = ref<Record<string, string>>({})
const recommendationExposures = new Set<string>()

function recommendationKey(placement: Placement, exclude = '') {
  return `${placement}:${exclude}`
}

function recommended(placement: Placement, exclude = ''): Resource[] {
  return recommendationItems(recommendationBatches.value[recommendationKey(placement, exclude)]?.items || [], resources.value, exclude)
}

function recommendationMetadata(placement: Placement, resource: Resource, exclude = '') {
  return batchMetadata(recommendationBatches.value[recommendationKey(placement, exclude)], placement, resource.id)
}

function exposeRecommendation(element: unknown, placement: Placement, resource: Resource, exclude = '') {
  if (!(element instanceof HTMLElement) || observedRecommendationElements.has(element)) return
  const metadata = recommendationMetadata(placement, resource, exclude)
  if (!metadata) return
  const key = `${metadata.recommendation_token}:${resource.id}`
  if (recommendationExposures.has(key)) return
  const record = () => {
    if (!claim.value || selected.value?.id !== exclude || recommendationExposures.has(key)) return
    recommendationExposures.add(key)
    track('recommendation_impression', resource.id, metadata)
  }
  if (!('IntersectionObserver' in window)) {
    record();
    return
  }
  const observer = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.isIntersecting)) {
      record();
      observer.disconnect();
      recommendationObservers.delete(observer)
    }
  })
  recommendationObservers.add(observer)
  observedRecommendationElements.add(element)
  observer.observe(element)
}

const observedRecommendationElements = new WeakSet<HTMLElement>()
const recommendationObservers = new Set<IntersectionObserver>()

async function loadRecommendations(placement: Placement, exclude = '', refresh = false) {
  if (!claim.value || selected.value?.id !== exclude) return
  const key = recommendationKey(placement, exclude)
  if (recommendationLoading.value[key] || (!refresh && recommendationBatches.value[key] && !recommendationExpired(recommendationBatches.value[key]))) return
  recommendationLoading.value[key] = true
  recommendationErrors.value[key] = ''
  const sourceEntry = entryId
  try {
    const query = new URLSearchParams({placement})
    if (exclude) query.set('exclude_video_id', exclude)
    const response = await apiFetch(`/api/public/entry/${encodeURIComponent(entryId)}/recommendations?${query}`, {signal: AbortSignal.timeout(15000)})
    if (!response.ok) throw new Error()
    const data = await response.json() as RecommendationBatch
    if (sourceEntry === entryId) recommendationBatches.value[key] = data
  } catch {
    if (sourceEntry === entryId) recommendationErrors.value[key] = '推荐暂不可用，请重试。'
  } finally {
    if (sourceEntry === entryId) recommendationLoading.value[key] = false
  }
}

let recommendationClickContext: RecommendationClick | undefined

async function openRecommended(placement: Placement, resource: Resource, exclude = '') {
  const sourceEntry = entryId
  const key = recommendationKey(placement, exclude)
  if (recommendationExpired(recommendationBatches.value[key])) await loadRecommendations(placement, exclude)
  if (sourceEntry !== entryId) return
  const metadata = recommendationMetadata(placement, resource, exclude)
  if (resource.entry && /^[A-Za-z0-9_-]{16}$/.test(resource.entry)) {
    if (!resource.toy_url) return
    const target = new URL(resource.toy_url)
    if (target.protocol !== 'https:' && !(target.protocol === 'http:' && ['localhost', '127.0.0.1', '[::1]'].includes(target.hostname))) return
    if (target.searchParams.get('entry') !== resource.entry) return
    if (metadata) await track('recommendation_click', resource.id, metadata)
    if (sourceEntry !== entryId) return
    if (target.origin === window.location.origin) window.location.assign(target.href)
    else await copyLink(target.href)
    return
  }
  openModal(resource)
  if (metadata && !recommendationExpired(recommendationBatches.value[key])) {
    const context = anonymousContext()
    recommendationClickContext = {video_id: resource.id, ...metadata, recommendation_click_id: context.event_id}
    void track('recommendation_click', resource.id, metadata, context)
  }
}

const creator = ref<Creator | null>(null)
const promo = ref<Promo | null>(null)
const fromBvid = ref('')
const resources = ref<Resource[]>([])
const status = ref('正在加载作者和资源…')
const search = ref('')
const submittedSearch = ref('')
const category = ref('全部资源')
const pageSize = 6
const currentPage = ref(1)
const resourceTotal = ref(0)
const allResourceTotal = ref(0)
const resourceCategories = ref<string[]>([])
const libraryLoading = ref(false)
const libraryError = ref('')
let libraryRequest = 0
const categories = computed(() => ['全部资源', ...resourceCategories.value.filter(name => name && name !== '全部资源')])
const totalPages = computed(() => Math.max(1, Math.ceil(resourceTotal.value / pageSize)))
const visibleResources = computed(() => resources.value)
const visiblePages = computed(() => {
  const start = Math.max(1, Math.min(currentPage.value - 2, totalPages.value - 4))
  return Array.from({length: Math.min(5, totalPages.value)}, (_, index) => start + index)
})
function submitSearch() {
  submittedSearch.value = search.value.trim()
  currentPage.value = 1
  resources.value = []
  void loadLibrary()
}
function selectCategory(value: string) {
  category.value = value
  currentPage.value = 1
  resources.value = []
  void loadLibrary()
}
function resetLibrary() {
  search.value = ''
  submittedSearch.value = ''
  category.value = '全部资源'
  currentPage.value = 1
  resources.value = []
  void loadLibrary()
}
const entryHeaders = {Accept: 'application/x-ndjson'}

function restoreOriginal(event: Event) {
  const image = event.currentTarget as HTMLImageElement
  const original = image.src.replace(/@(?:128w_128h|480w_270h)_1c_75q\.webp$/, '')
  if (original !== image.src) image.src = original
}

type EntryHeader = Pick<PublicData, 'creator' | 'promo' | 'from_bvid' | 'source_video'>
type EntryPage = Pick<PublicData, 'page' | 'total' | 'all_total' | 'categories'>
type EntryFrame = ({type: 'header'} & EntryHeader) | ({type: 'page'} & EntryPage)
  | {type: 'video'; video: Resource} | {type: 'done'}

async function* entryFrames(response: Response): AsyncGenerator<EntryFrame> {
  if (!response.headers.get('content-type')?.includes('application/x-ndjson')) {
    const data = await response.json() as PublicData
    if (!data.creator || !Array.isArray(data.videos)) throw new Error('Invalid entry')
    yield {type: 'header', ...data, source_video: data.source_video ?? data.videos.find(v => v.bvid === data.from_bvid)}
    yield {type: 'page', ...data}
    for (const video of data.videos) yield {type: 'video', video}
    return
  }
  const decoder = new TextDecoder()
  const reader = response.body?.getReader()
  let pending = reader ? '' : await response.text()
  try {
    while (true) {
      const chunk = await reader?.read()
      const done = !chunk || chunk.done
      pending += decoder.decode(chunk?.value, {stream: !done})
      const lines = pending.split('\n')
      pending = done ? '' : lines.pop()!
      for (const line of lines) {
        if (!line.trim()) continue
        const frame = JSON.parse(line) as EntryFrame
        if (frame.type === 'done') return
        yield frame
      }
      if (done) throw new Error('Incomplete entry stream')
    }
  } finally {
    await reader?.cancel().catch(() => {})
    reader?.releaseLock()
  }
}

async function displayEntry(response: Response, version: number, initial: boolean, openSource = true, verified?: {video_id: string; unlock_token: string}) {
  let tracked = false
  for await (const frame of entryFrames(response)) {
    if (version !== libraryRequest) return
    if (frame.type === 'header') {
      resources.value = []
      if (!initial) continue
      creator.value = frame.creator
      promo.value = frame.promo || null
      fromBvid.value = frame.from_bvid || ''
      status.value = ''
      if (frame.source_video) {
        track('page_view', frame.source_video.id)
        tracked = true
        if (openSource) openModal(frame.source_video)
        else if (verified && phraseOpen.value && verified.video_id === frame.source_video.id) {
          openModal(frame.source_video)
          acceptUnlock(verified.unlock_token)
        }
      }
      if (!localPreview) void ensureSdk().catch(() => {})
    } else if (frame.type === 'page') {
      resourceTotal.value = frame.total
      allResourceTotal.value = frame.all_total
      resourceCategories.value = frame.categories
      currentPage.value = frame.page
    } else if (frame.type === 'video') {
      resources.value.push(frame.video)
      if (initial && !tracked) {
        track('page_view', frame.video.id)
        tracked = true
      }
    }
  }
}

onBeforeUnmount(() => { ++libraryRequest })
async function loadLibrary() {
  const version = ++libraryRequest
  libraryLoading.value = true
  libraryError.value = ''
  const query = new URLSearchParams({entry: entryId, page: String(currentPage.value), page_size: String(pageSize), search: submittedSearch.value})
  if (category.value !== '全部资源') query.set('category', category.value)
  try {
    const response = await apiFetch(`/api/public/entry?${query}`, {headers: entryHeaders, signal: AbortSignal.timeout(15000)})
    if (!response.ok) throw new Error()
    await displayEntry(response, version, false)
  } catch {
    if (version === libraryRequest) { resources.value = []; libraryError.value = '资源列表加载失败，请重试。' }
  } finally {
    if (version === libraryRequest) libraryLoading.value = false
  }
}
function changePage(page: number) {
  currentPage.value = Math.max(1, Math.min(page, totalPages.value))
  resources.value = []
  void loadLibrary()
  void nextTick(() => document.getElementById('library')?.scrollIntoView({block: 'start'}))
}

onMounted(async () => {
  const parameters = new URLSearchParams(window.location.search)
  const hasEntry = parameters.has('entry')
  const entry = parameters.get('entry') || ''
  if (!hasEntry) {
    status.value = '请通过资源分享入口访问，或点击“浏览资源”输入口令。';
    phraseOpen.value = true
    return
  }
  if (!/^[A-Za-z0-9_-]{16}$/.test(entry)) {
    status.value = '资源链接无效，请重新获取。';
    return
  }
  await loadInitialEntry(entry)
})

async function loadResolvedEntry(result: {entry: string; video_id: string; unlock_token: string}) {
  if (selected.value) {
    if (selected.value.id === result.video_id) acceptUnlock(result.unlock_token)
    return
  }
  if (creator.value && resources.value.length) {
    const match = resources.value.find(item => item.id === result.video_id)
    if (match) { openModal(match); acceptUnlock(result.unlock_token); return }
  }
  entryId = result.entry
  rankingOpen.value = false
  ++rankingVersion
  ranking.value = []
  recommendationBatches.value = {}
  recommendationLoading.value = {}
  recommendationErrors.value = {}
  search.value = ''
  submittedSearch.value = ''
  category.value = '全部资源'
  currentPage.value = 1
  resources.value = []
  creator.value = null
  promo.value = null
  fromBvid.value = ''
  status.value = '正在加载作者和资源…'
  await loadInitialEntry(result.entry, false, result)
}

async function loadInitialEntry(entry: string, openSource = true, verified?: {video_id: string; unlock_token: string}) {
  const version = ++libraryRequest
  libraryLoading.value = true
  libraryError.value = ''
  try {
    const response = await apiFetch(`/api/public/entry?entry=${encodeURIComponent(entry)}`, {
      headers: entryHeaders, signal: AbortSignal.timeout(15000),
    })
    if (version !== libraryRequest) return
    if ([400, 422].includes(response.status)) {
      status.value = '资源链接无效或已失效，请重新获取。';
      return
    }
    if (response.status === 404) {
      status.value = '资源链接对应的视频或作者已失效（404）。';
      return
    }
    if (response.status === 409) {
      status.value = '作者公开数据存在冲突，暂时无法展示（409）。';
      return
    }
    if (!response.ok) {
      status.value = `加载失败（${response.status}），请稍后重试。`;
      return
    }
    await displayEntry(response, version, true, openSource, verified)
  } catch {
    if (version !== libraryRequest) return
    if (creator.value) libraryError.value = '资源列表加载中断，请重试。'
    else status.value = '加载失败，请检查网络或稍后重试。'
  } finally {
    if (version === libraryRequest) libraryLoading.value = false
  }
}

function formatDuration(value: number | string) {
  if (typeof value !== 'number') return value || ''
  const seconds = Math.max(0, Math.floor(value))
  const hours = Math.floor(seconds / 3600)
  const minutes = Math.floor(seconds % 3600 / 60)
  return `${hours ? `${hours}:` : ''}${hours ? String(minutes).padStart(2, '0') : minutes}:${String(seconds % 60).padStart(2, '0')}`
}

async function goBilibili(type: 'space' | 'video', id: string) {
  try {
    await share.navigate({type, id});
    return
  } catch { /* 回退到浏览器打开 */
  }
  window.open(type === 'space' ? `https://space.bilibili.com/${encodeURIComponent(id)}` : `https://www.bilibili.com/video/${encodeURIComponent(id)}/`, '_blank', 'noopener,noreferrer')
}

const selected = ref<Resource | null>(null)
const dialog = ref<HTMLElement | null>(null)
const claim = ref<Claim | null>(null)
const claimStatus = ref('')
const toastMessage = ref('')
let toastTimer: ReturnType<typeof setTimeout> | undefined
function showToast(message: string) {
  toastMessage.value = message
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toastMessage.value = '' }, 5000)
}
watch(claimStatus, message => {
  if (!message) return
  showToast(message)
  claimStatus.value = ''
}, {flush: 'sync'})
watch(claim, value => {
  if (value) showToast(value.local_preview ? '本地调试，已跳过三连检测' : '关注与三连检查已通过，领取成功')
})
const claiming = ref(false)
const downloading = ref<string | null>(null)
const downloadOS = ref<'windows' | 'macos'>('windows')
const claimDownloadUrl = computed(() => safeLink((downloadOS.value === 'macos' ? claim.value?.download_url_macos : claim.value?.download_url) || ''))

function detectedDownloadOS(): 'windows' | 'macos' {
  const userAgentData = (navigator as Navigator & { userAgentData?: { platform?: unknown } }).userAgentData
  const platform = typeof userAgentData?.platform === 'string' && userAgentData.platform
      ? userAgentData.platform
      : `${navigator.platform || ''} ${navigator.userAgent || ''}`
  const normalized = platform.toLowerCase()
  return /mac|macintosh/.test(normalized) && !/iphone|ipad|ipod/.test(normalized) ? 'macos' : 'windows'
}

const unlocked = ref<Record<string, Task>>({})
let modalVersion = 0

const localPreview = import.meta.env.DEV
const checks = ref<{ followed: boolean; liked: boolean; coined: boolean; favorited: boolean } | null>(null)
const checklist = computed(() => checks.value ? [
  {label: '关注 UP 主', done: checks.value.followed},
  {label: '点赞视频', done: checks.value.liked},
  {label: '投币视频', done: checks.value.coined},
  {label: '收藏视频', done: checks.value.favorited},
] : [])
let sdkLoading: Promise<void> | null = null

function withTimeout<T>(pending: Promise<T>, milliseconds = 10000): Promise<T> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error('检测或请求超时，请重新检测。')), milliseconds)
    pending.then(value => {
      window.clearTimeout(timer);
      resolve(value)
    }, error => {
      window.clearTimeout(timer);
      reject(error)
    })
  })
}

async function ensureSdk() {
  if (toy.isAvailable()) return
  if (!sdkLoading) {
    const metadataWindow = window as Window & { __TOY_META__?: { toy_id?: number; author_mid?: unknown } }
    const toyId = Number(import.meta.env.VITE_TOY_ID)
    if (!metadataWindow.__TOY_META__?.toy_id && Number.isSafeInteger(toyId) && toyId > 0) {
      metadataWindow.__TOY_META__ = {...metadataWindow.__TOY_META__, toy_id: toyId}
    }
    sdkLoading = new Promise<void>((resolve, reject) => {
      const script = document.createElement('script')
      script.src = 'https://s1.hdslb.com/bfs/seed/toy/app/sdk/toy-sdk.js'
      script.async = true
      const timer = window.setTimeout(() => {
        script.remove()
        reject(new Error('SDK 加载超时，请稍后重新检测。'))
      }, 8000)
      script.onload = () => {
        window.clearTimeout(timer);
        resolve()
      }
      script.onerror = () => {
        window.clearTimeout(timer);
        script.remove();
        reject(new Error('SDK 加载失败，请稍后重试。'))
      }
      document.head.appendChild(script)
    }).catch(error => {
      sdkLoading = null;
      throw error
    })
  }
  await withTimeout(sdkLoading)
  await toy.ready(3000)
}

function checkStatus(status: string) {
  const messages: Record<string, string> = {
    unauthorized: '请先登录 B 站账号，返回后重新检测。',
    denied: '未获准读取互动状态，请允许后重新检测。',
    unsupported: '当前 SDK 环境暂不支持领取检测，仍可正常浏览页面。',
    toy_context_unavailable: '宿主上下文尚未就绪，请稍后重新检测。',
    author_mismatch: '当前宿主作者与资源作者不匹配，请从对应作者的 Toy 入口领取。',
  }
  if (status !== 'ok') throw new Error(messages[status] || '互动状态暂不可用，请稍后重新检测。')
}

async function checkEligibility(bvid: string, uid: string) {
  await ensureSdk()
  const metadata = (window as Window & { __TOY_META__?: { author_mid?: unknown } }).__TOY_META__
  const hostUid = String(metadata?.author_mid ?? '').trim()
  if (!/^[1-9]\d*$/.test(uid)) throw new Error('资源所属账号的 UID 无效，请联系资源提供者。')
  if (hostUid && hostUid !== uid) {
    throw new Error('当前宿主作者与资源作者不匹配，请从对应作者的 Toy 入口领取。')
  }
  // relation() 只查询当前 Toy 作者，先确认该视频属于当前 Toy 的可查询范围。
  const actions = await withTimeout(video.actions({videos: [{bvid}]}))
  if (actions.status !== 'partial') checkStatus(actions.status)
  const item = actions.items?.find(item => item.bvid === bvid)
  if (!item) throw new Error('未获取到当前视频的互动记录，请重新检测。')
  checkStatus(item.status)
  const relation = await withTimeout(author.relation())
  checkStatus(relation.status)
  if (!relation.data || typeof relation.data.isFollowing !== 'boolean' || typeof relation.data.isAuthor !== 'boolean') {
    throw new Error('关注状态字段缺失，请重新检测。')
  }
  if (relation.data.isAuthor === true) return {
    followed: true,
    liked: true,
    coined: true,
    favorited: true,
    is_author: true
  }
  if (typeof item.liked !== 'boolean' || typeof item.favorited !== 'boolean'
      || typeof item.coinCount !== 'number' || !Number.isFinite(item.coinCount) || item.coinCount < 0) {
    throw new Error('视频互动状态字段缺失，请重新检测。')
  }
  return {
    followed: relation.data.isFollowing,
    liked: item.liked,
    coined: item.coinCount > 0,
    favorited: item.favorited,
    is_author: false
  }
}

async function previewRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await apiFetch(path, {
    method: 'POST',
    credentials: 'same-origin',
    signal: AbortSignal.timeout(15000),
    headers: {'X-Requested-With': 'BilibiliToyTools', 'Content-Type': 'application/json'},
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(response.status === 401 ? '请先在同一主机的后台登录，再返回领取。' : data.message || `请求失败（${response.status}）`)
  return data as T
}

function optionalProfile() {
  try {
    return withTimeout(user.profile(), 5000).catch(() => null)
  } catch {
    return Promise.resolve(null)
  }
}

let claimProfile: ReturnType<typeof optionalProfile> | null = null
let claimAttemptContext: ReturnType<typeof anonymousContext> | null = null

async function claimResource(withIdentity = false) {
  if (!selected.value || claiming.value || !unlockToken.value) return
  if (!localPreview && withIdentity) claimProfile = optionalProfile()
  const profile = claimProfile || Promise.resolve(null)
  const version = modalVersion
  claiming.value = true
  claimStatus.value = ''
  const resource = selected.value
  claimAttemptContext ||= anonymousContext()
  const attemptContext = {...claimAttemptContext, unlock_token: unlockToken.value}
  const uid = String(creator.value?.uid || '')
  checks.value = null
  try {
    if (localPreview) {
      const result = await previewRequest<Claim>(`/api/local-preview/videos/${encodeURIComponent(resource.id)}/claim`, attemptContext)
      if (version === modalVersion) {
        claim.value = result
        track('claim_received', resource.id)
        void loadRecommendations('claim', resource.id)
      }
      return
    }
    const eligibility = await checkEligibility(resource.bvid, uid)
    if (version !== modalVersion) return
    const {is_author, ...interactions} = eligibility
    checks.value = interactions
    if (!Object.values(interactions).every(value => value === true)) {
      track('claim_failed', resource.id, {reason: 'requirements_unmet'})
      claimStatus.value = '请完成下方缺项，返回页面后重新检测。状态同步可能需要几秒。'
      return
    }
    track('eligibility_pass', resource.id)
    const identity = claimIdentity(is_author ? null : await profile, is_author)
    const recommendation = clickedRecommendation(recommendationClickContext, resource.id)
    if (version !== modalVersion) return
    const result = await previewRequest<Claim>(`/api/public/videos/${encodeURIComponent(resource.id)}/claim`, {
      uid,
      bvid: resource.bvid, channel: analyticsChannel, ...interactions, ...attemptContext, ...identity, ...recommendation
    })
    if (version === modalVersion) {
      claim.value = result
      track('claim_received', resource.id)
      void loadRecommendations('claim', resource.id)
    }
  } catch (error) {
    if (version === modalVersion) {
      if (error instanceof Error && error.message.includes('重新输入当前视频的口令')) resetUnlock()
      const kind = error && typeof error === 'object' ? (error as { type?: string }).type : ''
      track('claim_failed', resource.id, {reason: kind === 'not_logged_in' ? 'not_logged_in' : kind === 'user_denied' ? 'user_denied' : checks.value ? 'request_failed' : 'sdk_error'})
      claimStatus.value = kind === 'not_logged_in' ? '请先登录 B 站账号，返回后重新检测。'
          : kind === 'user_denied' ? '未获准读取互动状态，请允许后重新检测。'
              : error instanceof Error ? error.message : '领取失败，请稍后重试。'
    }
  } finally {
    if (version === modalVersion) claiming.value = false
  }
}

function safeLink(value: string) {
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : undefined
  } catch {
    return undefined
  }
}

async function copyLink(value: string) {
  const url = safeLink(value)
  if (!url) {
    showToast('链接无效，无法复制。')
    return false
  }
  let copied = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(url)
      copied = true
    }
  } catch { /* 使用兼容复制方式 */ }
  if (!copied) {
    const field = document.createElement('textarea')
    const focused = document.activeElement as HTMLElement | null
    field.value = url
    field.setAttribute('readonly', '')
    field.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0'
    ;(dialog.value || document.body).appendChild(field)
    try {
      field.focus()
      field.select()
      copied = document.execCommand('copy')
    } catch { copied = false }
    finally {
      field.remove()
      focused?.focus()
    }
  }
  showToast(copied ? '链接已复制，请粘贴到浏览器中打开。' : '复制失败，请检查剪贴板权限后重试。')
  return copied
}

async function copyPromoLink(value: string) {
  if (await copyLink(value)) trackDownload()
}

async function copyResourceLink(value: string, task: Task) {
  const resource = selected.value
  if (await copyLink(value) && resource) track('download_click', resource.id, {task_id: task.id})
}

function taskDetails(task: Task) {
  return unlocked.value[task.id] || (Object.prototype.hasOwnProperty.call(task, 'instruction') ? task : undefined)
}

async function copyTaskGuide(task: Task, automatic = false) {
  const text = taskDetails(task)?.instruction
  if (!text) return
  const expires = taskDetails(task)?.skill_expires_at
  if (expires && expires * 1000 <= Date.now()) {
    claimStatus.value = 'Skill 链接已到期，请重新领取。'
    return
  }
  const version = modalVersion
  let copied = false
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text)
      copied = true
    }
  } catch { /* 使用兼容复制方式 */
  }
  if (!copied && version === modalVersion) {
    const field = document.createElement('textarea')
    const focused = document.activeElement as HTMLElement | null
    field.value = text
    field.setAttribute('readonly', '')
    field.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0'
    ;(dialog.value || document.body).appendChild(field)
    try {
      field.focus()
      field.select()
      copied = document.execCommand('copy')
    } catch {
      copied = false
    } finally {
      field.remove();
      focused?.focus()
    }
  }
  if (copied && version === modalVersion && selected.value) track('prompt_copy', selected.value.id, {task_id: task.id})
  if (version === modalVersion) {
    claimStatus.value = ''
    showToast(copied
        ? '已复制完整提示词，请粘贴到千问办公电脑端新任务中。'
        : automatic ? '已获取提示词，自动复制未完成，请点击「点击复制」。' : '复制失败，请检查浏览器剪贴板权限后点击「点击复制」重试。')
  }
}

async function downloadAndUnlock(task: Task) {
  if (downloading.value || !selected.value || !claim.value?.two_step_unlock) return
  if (claim.value.claim_expires_at && claim.value.claim_expires_at * 1000 <= Date.now()) {
    claimStatus.value = '领取凭据已到期，请点击重新检测并领取。'
    return
  }
  const os = downloadOS.value
  const url = claimDownloadUrl.value
  if (!url) {
    claimStatus.value = '安装包下载地址尚未配置或无效，暂不能获取提示词。';
    return
  }
  const version = modalVersion
  downloading.value = task.id
  if (!await copyLink(url) || version !== modalVersion) {
    if (version === modalVersion) downloading.value = null
    return
  }
  track('download_click', selected.value.id, {task_id: task.id})
  claimStatus.value = ''
  try {
    const result = localPreview
        ? await previewRequest<Task>(`/api/local-preview/tasks/${encodeURIComponent(task.id)}/download-click?os=${os}`, {claim_token: claim.value.claim_token})
        : await previewRequest<Task>(`/api/public/videos/${encodeURIComponent(selected.value!.id)}/tasks/${encodeURIComponent(task.id)}/download-click?os=${os}`, {claim_token: claim.value.claim_token})
    if (version === modalVersion) {
      unlocked.value = {...unlocked.value, [task.id]: result}
      showToast('下载地址已复制，请粘贴到浏览器中打开。提示词已领取，请点击「点击复制」。')
    }
  } catch (error) {
    if (version === modalVersion) claimStatus.value = error instanceof Error ? error.message : '提示词获取失败，请重试。'
  } finally {
    if (version === modalVersion) downloading.value = null
  }
}

let previousFocus: HTMLElement | null = null

function openModal(resource: Resource) {
  claimProfile = null
  resetUnlock()
  phraseOpen.value = false
  claimAttemptContext = null
  recommendationClickContext = undefined
  modalVersion += 1
  claim.value = null
  checks.value = null
  unlocked.value = {}
  claimStatus.value = ''
  claiming.value = false
  downloading.value = null
  downloadOS.value = detectedDownloadOS()
  if (!selected.value) previousFocus = document.activeElement as HTMLElement | null
  selected.value = resource
  track('video_view', resource.id)
  track('claim_open', resource.id)
  void nextTick(() => dialog.value?.focus())
}

function closeModal() {
  resetUnlock()
  phraseOpen.value = false
  claimProfile = null
  claimAttemptContext = null
  recommendationClickContext = undefined
  modalVersion += 1;
  selected.value = null;
  claim.value = null
  checks.value = null
  previousFocus?.focus()
}

function openPhraseDialog() {
  closeModal()
  previousFocus = document.activeElement as HTMLElement | null
  phraseOpen.value = true
  void nextTick(() => dialog.value?.querySelector('textarea')?.focus())
}

function handleDialogKey(event: KeyboardEvent) {
  if (event.key === 'Escape') {
    if (rankingOpen.value) closeRanking()
    else closeModal()
  }
  const activeDialog = rankingOpen.value ? rankingDialog.value : dialog.value
  if (event.key !== 'Tab' || !activeDialog) return
  const elements = Array.from(activeDialog.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input, textarea, select, [tabindex="0"]'))
  const first = elements[0], last = elements.at(-1)
  if (!first || !last) return
  if (event.shiftKey && (document.activeElement === first || document.activeElement === activeDialog)) {
    event.preventDefault();
    last.focus()
  } else if (!event.shiftKey && (document.activeElement === last || document.activeElement === activeDialog)) {
    event.preventDefault();
    first.focus()
  }
}

function refreshRecommendations() {
  if (document.visibilityState === 'visible') {
    if (selected.value && claim.value) void loadRecommendations('claim', selected.value.id)
  }
}

function recheckOnReturn() {
  refreshRecommendations()
  if (document.visibilityState === 'visible' && selected.value && !claim.value && !claiming.value && checks.value) {
    void claimResource()
  }
}

let recommendationRefreshTimer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  recommendationRefreshTimer = setInterval(refreshRecommendations, 60000)
  document.addEventListener('visibilitychange', recheckOnReturn)
  window.addEventListener('focus', recheckOnReturn)
})
watch([selected, rankingOpen, phraseOpen], ([resource, showRanking, showPhrase]) => {
  document.body.style.overflow = resource || showRanking || showPhrase ? 'hidden' : ''
})
onBeforeUnmount(() => {
  resetUnlock()
  clearInterval(recommendationRefreshTimer)
  if (toastTimer) clearTimeout(toastTimer)
  modalVersion += 1
  rankingVersion += 1
  recommendationObservers.forEach(observer => observer.disconnect())
  recommendationObservers.clear()
  document.removeEventListener('visibilitychange', recheckOnReturn)
  window.removeEventListener('focus', recheckOnReturn)
  document.body.style.overflow = ''
})
</script>

<template>
  <ToastNotice v-model:message="toastMessage" />
  <svg class="icon-definitions" aria-hidden="true" xmlns="http://www.w3.org/2000/svg">
    <defs>
      <symbol id="i-arrow" viewBox="0 0 24 24">
        <path d="M5 12h14m-5-5 5 5-5 5"/>
      </symbol>
      <symbol id="i-search" viewBox="0 0 24 24">
        <circle cx="10.5" cy="10.5" r="6.5"/>
        <path d="m16 16 4.5 4.5"/>
      </symbol>
      <symbol id="i-gift" viewBox="0 0 24 24">
        <rect x="3" y="8" width="18" height="4" rx="1"/>
        <path d="M5 12v9h14v-9M12 8v13"/>
        <path d="M12 8C5 8 5 2 8 3c2 0 4 5 4 5Zm0 0c7 0 7-6 4-5-2 0-4 5-4 5Z"/>
      </symbol>
      <symbol id="i-play" viewBox="0 0 24 24">
        <path d="m9 5 11 7-11 7Z"/>
      </symbol>
      <symbol id="i-download" viewBox="0 0 24 24">
        <path d="M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5"/>
      </symbol>
      <symbol id="i-check" viewBox="0 0 24 24">
        <path d="m5 12 4 4L19 6"/>
      </symbol>
      <symbol id="i-close" viewBox="0 0 24 24">
        <path d="m6 6 12 12M6 18 18 6"/>
      </symbol>
      <symbol id="i-grid" viewBox="0 0 24 24">
        <rect x="3" y="3" width="7" height="7" rx="2"/>
        <rect x="14" y="3" width="7" height="7" rx="2"/>
        <rect x="3" y="14" width="7" height="7" rx="2"/>
        <rect x="14" y="14" width="7" height="7" rx="2"/>
      </symbol>
    </defs>
  </svg>

  <div v-if="localPreview" role="status" class="preview-notice">本地调试，已跳过三连检测</div>
  <header class="site-header">
    <div class="header-inner">
      <a v-if="creator" class="creator-profile" href="#library" :aria-label="`${creator.name}的资源库`"><img
          v-if="creator.avatar_url" class="profile-avatar" @error="restoreOriginal" decoding="async" :src="creator.avatar_url" referrerpolicy="no-referrer"
          :alt="`${creator.name}的头像`"/><span class="profile-details"><strong>{{ creator.name }}<span
          class="up-badge">UP 主</span></strong><small>{{ creator.signature }}</small></span></a>
      <span v-else class="creator-profile">作者资源库</span>
      <nav aria-label="主导航"><a class="nav-active" href="#library" @click="!creator && openPhraseDialog()">资源广场</a></nav>
      <button v-if="creator" class="button header-ranking" aria-haspopup="dialog" aria-controls="ranking-dialog"
              :aria-expanded="rankingOpen" @click="openRanking">热门领取榜
      </button>
      <button v-if="creator" class="button header-follow" @click="goBilibili('space', String(creator.uid))">UP 主主页
        <svg class="icon">
          <use href="#i-arrow"/>
        </svg>
      </button>
    </div>
  </header>

  <main class="page-container">
    <section class="hero-section">
      <div class="hero-content">
        <div class="eyebrow"><span class="status-dot"></span> 作者公开资源</div>
        <h1><span class="headline-sticker">别找了！</span><span class="headline-outline">资源在这！</span></h1>
        <p>浏览视频与公开资源介绍。</p>
        <div class="hero-actions"><a class="button primary" href="#library" @click="!creator && openPhraseDialog()">
          <svg class="icon">
            <use href="#i-gift"/>
          </svg>
          浏览资源
          <svg class="icon">
            <use href="#i-arrow"/>
          </svg>
        </a>
          <button v-if="creator" class="text-link" @click="goBilibili('space', String(creator.uid))">+ 去 UP 主主页
          </button>
          <div v-if="creator" class="hero-counts"><span><strong>{{
              allResourceTotal
            }}</strong> 个视频</span><span><strong>{{ categories.length - 1 }}</strong> 个分类</span></div>
        </div>
      </div>
      <div class="hero-art" aria-hidden="true">
        <div class="art-grid"></div>
        <div class="orbit orbit-one"></div>
        <div class="orbit orbit-two"></div>
        <span class="art-label art-label-top"><svg class="icon"><use href="#i-check"/></svg> 精选实用资源</span>
        <div class="tool-stack stack-back"></div>
        <div class="tool-stack stack-front">
          <div class="tool-window"><span></span><span></span><span></span><i>TOOLBOX</i></div>
          <div class="mascot">
            <div class="antenna"></div>
            <div class="mascot-eyes"><i></i><i></i></div>
            <div class="mascot-mouth"></div>
          </div>
          <div class="tool-caption"><span>你的灵感补给站</span><small>GOOD TOOLS, GOOD IDEAS.</small></div>
          <div class="art-line"></div>
        </div>
        <span class="floating-tile tile-grid"><svg class="icon"><use href="#i-grid"/></svg></span><span
          class="floating-tile tile-gift"><svg class="icon"><use href="#i-gift"/></svg></span><span
          class="art-label art-label-bottom"><span class="status-dot"></span> 好用 · 有趣 · 分享</span></div>
    </section>

    <section v-if="promo?.enabled && promo.banner_enabled" class="promo-wrap" :aria-label="`${promo.brand_name}推荐`">
      <div class="promo-pc">
        <div class="pp-left">
          <div class="pp-brand"><span class="pp-mini"><img :src="qwenworkLogo" width="16" height="16"
                                                           alt=""/></span><span>{{ promo.brand_name }}</span></div>
          <h2 class="pp-hl">{{ promo.banner_headline }}</h2>
          <div class="pp-pills"><span class="pp-pill g">{{ promo.banner_pill1 }}</span><span
              class="pp-pill y">{{ promo.banner_pill2 }}</span></div>
          <div class="pp-foot">{{ promo.banner_foot }}</div>
          <svg class="pp-art" viewBox="0 0 210 210" fill="none" aria-hidden="true">
            <g transform="translate(48 34) rotate(-8 54 54)">
              <rect x="4" y="4" width="102" height="102" rx="26" fill="#fff"/>
              <image :href="qwenworkLogo" x="21" y="21" width="68" height="68" preserveAspectRatio="xMidYMid meet"/>
            </g>
          </svg>
        </div>
        <div class="pp-right"><span class="pp-tag">{{ promo.banner_tag }}</span>
          <h3 class="pp-title">{{ promo.banner_title }}</h3>
          <p class="pp-desc">{{ promo.banner_desc }}</p>
          <div class="pp-acts"><button v-if="safeLink(promo.download_url)" class="pp-btn" type="button"
                                  @click="copyPromoLink(promo.download_url)">
            <svg class="icon">
              <use href="#i-download"/>
            </svg>
            复制 Windows 下载地址</button>
            <button v-else class="pp-btn" type="button" disabled>Windows 下载暂不可用</button>
            <button v-if="safeLink(promo.download_url_macos || '')" class="pp-btn" type="button"
               @click="copyPromoLink(promo.download_url_macos || '')">复制 macOS 下载地址</button>
          </div>
        </div>
      </div>
      <div class="promo-mob">
        <div class="pm-ic"><img :src="qwenworkLogo" width="25" height="25" alt=""/></div>
        <div class="pm-body">
          <div class="pm-top"><span class="pm-tag">{{ promo.banner_tag }}</span><span
              class="pm-brand">{{ promo.brand_name }}</span></div>
          <div class="pm-title">{{ promo.banner_title }}</div>
          <div class="pm-sub">{{ promo.banner_desc }}</div>
        </div>
        <div class="pm-acts"><button v-if="safeLink(promo.h5_url) || safeLink(promo.download_url)" class="pm-btn" type="button"
                                @click="copyPromoLink(safeLink(promo.h5_url) || promo.download_url)">复制链接</button>
          <button v-else class="pm-btn" type="button" disabled>暂不可用</button>
        </div>
      </div>
    </section>

    <section id="library" class="library-section">
      <div class="section-heading">
        <div>
          <div class="section-kicker">{{ creator ? `${creator.name}的资源库` : '作者资源库' }}</div>
          <h2>最新收录 <span v-if="creator">{{ allResourceTotal }} 个视频</span></h2>
          <p>浏览视频与公开资源介绍。</p></div>
        <div v-if="creator" class="search-box">
          <svg class="icon">
            <use href="#i-search"/>
          </svg>
          <input v-model="search" maxlength="200" placeholder="搜索工具、教程或关键词" aria-label="搜索资源"/>
          <button v-if="search || submittedSearch" type="button" class="icon-button" aria-label="清空搜索" @click="search = ''; submitSearch()">
            <svg class="icon">
              <use href="#i-close"/>
            </svg>
          </button>
          <button type="button" class="search-submit" @click="submitSearch">搜索</button></div></div>
      <div v-if="status" class="empty-state" role="status"><h3>{{ status }}</h3></div>
      <template v-else-if="creator">
        <div class="filter-row">
          <div class="category-tabs" aria-label="资源分类">
            <button v-for="item in categories" :key="item" :class="{ active: category === item }"
                    :aria-pressed="category === item" @click="selectCategory(item)">{{ item }}<span
                v-if="item === '全部资源'">{{ allResourceTotal }}</span></button>
          </div>
        </div>
        <p v-if="!libraryLoading && !libraryError" class="results-note" aria-live="polite">共 {{ resourceTotal }} 个资源<span v-if="resourceTotal">第 {{ currentPage }} / {{ totalPages }} 页 · 每页 {{ pageSize }} 个</span></p>
        <p v-if="libraryLoading" class="helper" role="status">正在加载资源…</p>
        <p v-else-if="libraryError" class="helper" role="alert">{{ libraryError }} <button class="text-link" @click="loadLibrary">重试</button></p>
        <div v-if="visibleResources.length" class="resource-grid">
          <article v-for="(item, index) in visibleResources" :key="item.id" class="resource-card" role="link"
                   tabindex="0" :aria-label="`观看视频：${item.title}`" @click="goBilibili('video', item.bvid)"
                   @keydown.enter.self.prevent="goBilibili('video', item.bvid)">
            <button class="cover-button" :aria-label="`观看视频：${item.title}`"
                    @click.stop="goBilibili('video', item.bvid)"><img v-if="item.cover_url" @error="restoreOriginal" decoding="async" :src="item.cover_url"
                                                                      referrerpolicy="no-referrer"
                                                                      :alt="`${item.title}封面`" loading="lazy"/><span
                v-if="item.categories.length" class="cover-tag">{{ item.categories.join(' / ') }}</span><span
                v-if="item.duration != null" class="duration">{{ formatDuration(item.duration) }}</span><span
                class="cover-play"><svg class="icon"><use href="#i-play"/></svg></span></button>
            <div class="card-content">
              <div class="card-meta"><span v-if="item.categories.length" class="category-label"
                                           :class="`category-${index % 4}`">{{ item.categories.join(' / ') }}</span>
                <time :datetime="item.published_at">{{ formatDateTime(item.published_at) }}</time>
              </div>
              <h3>
                <button @click.stop="goBilibili('video', item.bvid)">{{ item.title }}</button>
              </h3>
              <p>{{ item.description }}</p>
              <div class="card-actions">
                <button class="claim-button" @click.stop="openModal(item)">
                  <svg class="icon">
                    <use href="#i-gift"/>
                  </svg>
                  查看资源
                </button>
                <button class="watch-button" @click.stop="goBilibili('video', item.bvid)">看视频
                  <svg class="icon">
                    <use href="#i-arrow"/>
                  </svg>
                </button>
              </div>
            </div>
          </article>
        </div>
        <div v-else-if="!libraryLoading && !libraryError" class="empty-state">
          <svg class="icon">
            <use href="#i-search"/>
          </svg>
          <h3>{{ allResourceTotal ? '暂时没有找到相关资源' : '该作者暂无公开视频资源' }}</h3>
          <p v-if="allResourceTotal">换个关键词，或看看其他分类吧。</p>
          <button v-if="allResourceTotal" class="button" @click="resetLibrary">查看全部资源
          </button>
        </div>
        <nav v-if="resourceTotal && !libraryLoading && !libraryError" class="resource-pagination" aria-label="资源列表分页">
          <button class="button" :disabled="currentPage === 1" @click="changePage(currentPage - 1)">上一页</button>
          <template v-if="(visiblePages[0] ?? 1) > 1">
            <button class="button page-number" aria-label="第 1 页" @click="changePage(1)">1</button>
            <span v-if="(visiblePages[0] ?? 1) > 2" class="page-ellipsis" aria-hidden="true">…</span>
          </template>
          <button v-for="page in visiblePages" :key="page" class="button page-number" :class="{active: currentPage === page}" :aria-label="`第 ${page} 页`" :aria-current="currentPage === page ? 'page' : undefined" @click="changePage(page)">{{ page }}</button>
          <template v-if="(visiblePages[visiblePages.length - 1] ?? totalPages) < totalPages">
            <span v-if="(visiblePages[visiblePages.length - 1] ?? totalPages) < totalPages - 1" class="page-ellipsis" aria-hidden="true">…</span>
            <button class="button page-number" :aria-label="`第 ${totalPages} 页`" @click="changePage(totalPages)">{{ totalPages }}</button>
          </template>
          <button class="button" :disabled="currentPage === totalPages" @click="changePage(currentPage + 1)">下一页</button>
        </nav>
      </template>
    </section>
    <section v-if="creator" class="creator-strip"><img v-if="creator.avatar_url" class="creator-avatar" @error="restoreOriginal" decoding="async"
                                                       :src="creator.avatar_url" referrerpolicy="no-referrer"
                                                       :alt="`${creator.name}的头像`"/>
      <div><h2>关注 {{ creator.name }}，不错过下一份好资源。</h2>
        <p>{{ creator.signature }}</p></div>
      <button class="button" @click="goBilibili('space', String(creator.uid))">去 UP 主主页
        <svg class="icon">
          <use href="#i-arrow"/>
        </svg>
      </button>
    </section>
    <footer class="site-footer"><span>关注 UP 主并完成对应视频的点赞、投币、收藏后领取资源，页面可自由浏览</span></footer>
  </main>

  <Teleport to="body">
    <div v-if="rankingOpen" class="modal-backdrop" @click.self="closeRanking">
      <section id="ranking-dialog" ref="rankingDialog" class="modal ranking-modal" role="dialog" aria-modal="true"
               aria-labelledby="ranking-title" tabindex="-1" @keydown="handleDialogKey">
        <button class="icon-button modal-close" aria-label="关闭热门领取榜" @click="closeRanking">
          <svg class="icon">
            <use href="#i-close"/>
          </svg>
        </button>
        <div class="growth-heading"><h2 id="ranking-title">热门领取榜</h2></div>
        <div class="category-tabs" aria-label="排行榜时间范围">
          <button v-for="days in [1, 3, 7, 30, 90]" :key="days" :class="{active: rankingDays === days}"
                  :aria-pressed="rankingDays === days" @click="rankingDays = days">近 {{ days }} 天
          </button>
        </div>
        <p v-if="rankingStatus" class="helper" role="status">{{ rankingStatus }}
          <button class="text-link" @click="loadRanking">重试</button>
        </p>
        <ol v-else class="ranking-list">
          <li v-for="(item, index) in ranking.slice(0, 10)" :key="item.video_id">
            <button @click="openRanked(item)">
              <span class="ranking-number">{{ index + 1 }}</span><strong>{{ item.title }}</strong><span>{{
                item.claims
              }} 人领取</span></button>
          </li>
        </ol>
        <p class="helper">按所选时间范围内的领取人数排序，同一访客领取同一视频只计一次。</p>
      </section>
    </div>
    <div v-if="selected || phraseOpen" class="modal-backdrop" @click.self="closeModal">
      <section ref="dialog" class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title"
               aria-describedby="modal-description" tabindex="-1" @keydown="handleDialogKey">
        <button class="icon-button modal-close" aria-label="关闭弹窗" @click="closeModal">
          <svg class="icon">
            <use href="#i-close"/>
          </svg>
        </button>
        <div v-if="selected" class="modal-head"><span class="modal-cover"><img v-if="selected.cover_url" @error="restoreOriginal" decoding="async" :src="selected.cover_url"
                                                               referrerpolicy="no-referrer"
                                                               :alt="`${selected.title}封面`"/></span>
          <div><h2 id="modal-title">{{ selected.title }}</h2>
            <p id="modal-description">{{
                !unlockToken && !claim ? '请先输入该视频的口令。' : localPreview ? '本地调试，已跳过三连检测' : '关注 UP 主，并点赞、投币、收藏当前视频后即可领取。'
              }}</p></div>
        </div>
        <div v-else class="modal-head"><div><h2 id="modal-title">输入口令</h2>
          <p id="modal-description">粘贴完整文案，自动获取对应资源。</p></div></div>
        <ResourcePhraseDecoder v-if="!unlockToken && !(selected && claim)" :key="selected?.id" :video-id="selected?.id"
                               @resolved="loadResolvedEntry" @copy="copyLink" />
        <template v-if="selected && (unlockToken || claim)">
        <div class="go-actions">
          <button class="button" @click="goBilibili('video', selected.bvid)">
            <svg class="icon">
              <use href="#i-play"/>
            </svg>
            观看视频
          </button>
          <button v-if="!claim" class="button primary" :disabled="claiming" @click="claimResource(true)">
            {{ claiming ? '正在检测并领取…' : localPreview ? '领取资源' : '检测并领取 / 重新检测' }}
          </button>
        </div>
        <div v-if="!claim && checks" class="prompt-panel">
          <ul>
            <li v-for="item in checklist" :key="item.label">{{ item.label }} · {{
                item.done ? '已完成' : '待完成'
              }}
            </li>
          </ul>
          <div class="go-actions">
            <button v-if="!checks.followed && creator" class="button" @click="goBilibili('space', String(creator.uid))">
              去关注
            </button>
            <button v-if="!checks.liked || !checks.coined || !checks.favorited" class="button"
                    @click="goBilibili('video', selected.bvid)">去三连
            </button>
          </div>
          <p class="helper">完成后返回页面可自动重检，也可点击上方按钮重新检测。</p>
        </div>
        <template v-if="claim">
          <p class="helper">累计三连 {{ claim.triple_count ?? '暂不可用' }}<span
              v-if="claim.triple_count !== null"> 次</span> ·
            {{ claim.identity_available ? '身份可用，可累计去重三连' : '身份不可用，本次不关联累计身份' }}</p>
          <button class="button" :disabled="claiming || downloading !== null"
                  @click="claim = null; unlocked = {}; claimAttemptContext = null; claimResource(true)">重新检测并领取
          </button>
          <div class="task-list">
            <article v-for="task in claim.tasks" :key="task.id" class="task-block">
              <h3 v-if="task.kind !== 'cloud_drive'" class="task-head">{{ task.title }}</h3>
              <p v-if="task.kind !== 'cloud_drive' && task.intro" class="task-intro">{{ task.intro }}</p>
              <template v-if="task.kind === 'cloud_drive'">
                <p class="task-intro">{{ task.description }}</p>
                <div class="pan-links">
                  <ul>
                    <li v-for="link in task.links" :key="link.id"><button v-if="safeLink(link.url)" type="button"
                                                                     class="button primary download-address-button"
                                                                     @click="copyResourceLink(link.url, task)">复制下载地址</button><span
                        v-else>链接无效</span>
                      <div v-if="link.code" class="extraction-code"><span
                          class="extraction-code-label">提取码</span><strong class="extraction-code-value">{{
                          link.code
                        }}</strong></div>
                    </li>
                  </ul>
                </div>
              </template>
              <template v-else>
                <div v-if="!taskDetails(task) && claim.two_step_unlock" class="prompt-panel locked">
                  <template v-if="promo"><strong>{{ promo.modal_title }}</strong>
                    <p>{{ promo.modal_sub }}</p>
                    <ul>
                      <li>{{ promo.perk1_top }} {{ promo.perk1_bot }}</li>
                      <li>{{ promo.perk2_top }} {{ promo.perk2_bot }}</li>
                      <li>{{ promo.perk3_top }} {{ promo.perk3_bot }}</li>
                    </ul>
                    <p>{{ promo.os_text }}</p></template>
                  <strong v-else>提示词待领取</strong>
                  <label class="download-os-field">安装包版本
                    <select v-model="downloadOS" :disabled="downloading !== null" aria-label="选择安装包系统">
                      <option value="windows">Windows</option>
                      <option value="macos">macOS</option>
                    </select>
                  </label>
                  <p v-if="!claimDownloadUrl">所选系统的安装包下载地址尚未配置或无效，暂不能获取提示词。</p>
                  <button class="button" :disabled="!claimDownloadUrl || downloading !== null"
                          @click="downloadAndUnlock(task)">{{
                      downloading === task.id ? '正在复制地址并领取提示词…' : '复制下载地址并领取提示词'
                    }}
                  </button>
                </div>
                <div v-else class="prompt-panel">
                  <button v-if="taskDetails(task)?.instruction" class="button primary"
                          :disabled="downloading === task.id" @click="copyTaskGuide(task)">点击复制
                  </button>
                  <div v-if="taskDetails(task)?.skill_url" class="prompt-warning" role="note">
                    请将完整引导粘贴到千问办公电脑端新任务中。链接过期或任务更新后请重新领取。
                  </div>
                </div>
              </template>
            </article>
          </div>
          <p v-if="!claim.tasks.length" class="helper">该视频暂无可领取任务。</p>
        </template>
        <section v-if="claim" :key="selected.id" class="growth-panel claim-recommendations"
                 aria-labelledby="claim-recommendations-title">
          <div class="growth-heading"><h3 id="claim-recommendations-title">为你推荐</h3>
            <button class="button" :disabled="recommendationLoading[recommendationKey('claim', selected.id)]"
                    @click="loadRecommendations('claim', selected.id, true)">
              {{ recommendationLoading[recommendationKey('claim', selected.id)] ? '加载中…' : '换一批' }}
            </button>
          </div>
          <p v-if="recommendationErrors[recommendationKey('claim', selected.id)]" class="helper" role="status">
            {{ recommendationErrors[recommendationKey('claim', selected.id)] }}</p>
          <div class="recommendation-grid">
            <button v-for="item in recommended('claim', selected.id)"
                    :key="`${recommendationBatches[recommendationKey('claim', selected.id)]?.recommendation_token}:${item.id}`"
                    :ref="element => exposeRecommendation(element, 'claim', item, selected?.id)"
                    class="recommendation-card" @click="openRecommended('claim', item, selected.id)">
              <strong>{{ item.title }}</strong><span>查看资源 →</span></button>
          </div>
          <p v-if="!recommendationLoading[recommendationKey('claim', selected.id)] && !recommended('claim', selected.id).length && !recommendationErrors[recommendationKey('claim', selected.id)]"
             class="helper">暂无其他推荐资源</p>
        </section>
        </template>
      </section>
    </div>
  </Teleport>
</template>

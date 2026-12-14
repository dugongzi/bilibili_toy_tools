<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { formatDuration, videoStatistics, displayStat, statLabels, syncProgressText, type SyncProgress } from '../utils/api'
import type { BenchmarkVideo } from '../utils/benchmark'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { createBenchmarkStore, creatorName, parseCreatorUid, updateBenchmarkVideo, deleteBenchmarkVideo } from '../utils/benchmark'
const { addBenchmarkCreator, createBenchmarkCreatorManually, refreshBenchmarkCreator, benchmarkVideoCategories, benchmarkCategories, benchmarkCreators, benchmarkIdentity, benchmarkVideos, loadBenchmarkData, loadVideos, syncBenchmarkCreator, importBenchmarkVideo,
  deleteBenchmarkCreator, updateBenchmarkCreator, summary, resourceErrors, videoTotal } = createBenchmarkStore()

const route = useRoute()
const router = useRouter()
const search = ref('')
const videoSearchDraft = ref('')
const creatorSearchDraft = ref('')
const adderSearchDraft = ref('')
const selectedVideo = ref<BenchmarkVideo | null>(null)
const failedImages = ref<Record<string, boolean>>({})
const notice = ref('')
const failedAvatars = ref<Record<string, string>>({})
const error = ref('')
const creatorLink = ref('')
const manualCreator = ref(false)
const manualName = ref('')
const manualAvatar = ref('')
const videoCategoryFilter = ref('')
const creatorFilter = ref('')
const categoryFilter = ref('')
const editingCreator = ref<string | null>(null)
const deletingCreator = ref<string | null>(null)
const creatorDraft = ref({ name: '', categoryIds: [] as string[] })
const page = computed(() => route.path.split('/').pop())
const selectedUid = computed({
  get: () => typeof route.query.up === 'string' ? route.query.up : '',
  set: (uid: string) => {
    const query = { ...route.query }
    if (uid) query.up = uid
    else delete query.up
    void router.replace({ query })
  },
})
const videoPage = ref(1)
const sortBy = ref('published_at')
const sortDirection = ref('desc')
const creatorPage = ref(1)
const creatorSearch = ref('')
const adderSearch = ref('')
const filteredVideos = computed(() => benchmarkVideos.value)
const filteredCreators = computed(() => benchmarkCreators.value.filter(creator =>
  (!creatorFilter.value || creatorFilter.value === 'mine' && creator.createdBy === benchmarkIdentity.value.id || creator.createdBy === creatorFilter.value)
  && (!categoryFilter.value || creator.categoryIds.includes(categoryFilter.value))
  && (!creatorSearch.value.trim() || `${creator.name} ${creator.uid}`.toLocaleLowerCase().includes(creatorSearch.value.trim().toLocaleLowerCase())),
))
const pagedCreators = computed(() => filteredCreators.value.slice((creatorPage.value - 1) * 50, creatorPage.value * 50))
watch([creatorSearch, creatorFilter, categoryFilter], () => { creatorPage.value = 1 })
watch(() => filteredCreators.value.length, count => { creatorPage.value = Math.max(1, Math.min(creatorPage.value, Math.ceil(count / 50))) })
const accountStats = computed(() => new Map(summary.value?.creators.map(item => [item.uid, item]) ?? []))
const creatorNames = computed(() => new Map(benchmarkCreators.value.map(creator => [creator.uid, creator.name])))
const adders = computed(() => [...new Map(benchmarkCreators.value.map(creator => [creator.createdBy, { id: creator.createdBy, name: creatorName(creator) }])).values()].filter(item => item.id === creatorFilter.value || `${item.name} ${item.id}`.toLocaleLowerCase().includes(adderSearch.value.trim().toLocaleLowerCase())))
const metrics = computed(() => [
  { title: '对标 UP 主', value: summary.value?.creator_count },
  { title: '已收录视频', value: summary.value?.video_count },
  { title: '收录视频播放合计', value: summary.value?.views },
  { title: '收录视频点赞合计', value: summary.value?.likes },
])

const loading = ref(false)
const busy = ref(false)
const syncEvents = ref<SyncProgress[]>([])
const syncingName = ref('')
const syncCollapsed = ref(false)
const syncFailed = ref(false)
const lastSync = ref<{ uid: string; limit: number } | null>(null)
let syncController: AbortController | undefined
onBeforeUnmount(() => syncController?.abort())
const syncUid = ref<string | null>(null)
const syncLimit = ref(5)
function openSync(uid: string) {
  syncUid.value = uid
  syncLimit.value = 5
  error.value = ''
}
async function syncCreator() {
  const uid = syncUid.value
  if (!uid || !Number.isInteger(syncLimit.value) || syncLimit.value < 1 || syncLimit.value > 1000) {
    error.value = '请输入 1–1000 之间的整数。'
    return
  }
  const limit = syncLimit.value
  let count = 0
  await mutate(async () => {
    syncingName.value = creatorNames.value.get(uid) ?? uid
    syncEvents.value = []
    syncCollapsed.value = false
    syncFailed.value = false
    lastSync.value = { uid, limit }
    const controller = new AbortController()
    syncController = controller
    try {
      syncUid.value = null
      count = await syncBenchmarkCreator(uid, limit, event => syncEvents.value.push(event), controller.signal)
      if (controller.signal.aborted) throw new Error('同步已中止')
    } catch (cause) {
      syncFailed.value = true
      throw cause
    } finally { syncController = undefined }
  }, () => `服务端已确认事务提交，本次同步 ${count} 条视频（含已有视频更新），跳过 ${syncEvents.value.filter(e => e.stage === 'detail_failed').length} 条。`)
}
async function retrySync() {
  if (!lastSync.value) return
  await reload()
  if (resourceErrors.value['账号']) return
  syncUid.value = lastSync.value.uid
  syncLimit.value = lastSync.value.limit
  await syncCreator()
}
const videoBvid = ref('')
const showImportVideo = ref(false)
const importUid = ref('')
function openVideoImport() {
  if (busy.value || loading.value) return
  importUid.value = ''
  videoBvid.value = ''
  error.value = ''
  showImportVideo.value = true
}
function closeVideoImport() {
  if (busy.value) return
  showImportVideo.value = false
  error.value = ''
}
let reloadSequence = 0
let videoLoadSequence = 0
async function refreshVideos() {
  const sequence = ++videoLoadSequence
  loading.value = true
  try {
    await loadVideos(videoPage.value, { uid: selectedUid.value, search: search.value.trim(), sort: sortBy.value, direction: sortDirection.value, ...(videoCategoryFilter.value ? { category_id: videoCategoryFilter.value } : {}) })
    if (sequence === videoLoadSequence && !resourceErrors.value['视频'] && videoPage.value > 1 && (videoPage.value - 1) * 50 >= videoTotal.value) {
      videoPage.value = Math.max(1, Math.ceil(videoTotal.value / 50))
      await refreshVideos()
    }
  } finally { if (sequence === videoLoadSequence) loading.value = false }
}
async function reload() {
  const sequence = ++reloadSequence
  selectedVideo.value = null
  loading.value = true
  error.value = ''
  await loadBenchmarkData()
  if (sequence !== reloadSequence) return
  if (page.value === 'videos') await refreshVideos()
  else loading.value = false
}
function applyVideoFilters() {
  if (videoPage.value !== 1) videoPage.value = 1
  else if (page.value === 'videos') void refreshVideos()
}
function searchVideos() {
  search.value = videoSearchDraft.value.trim()
  applyVideoFilters()
}
watch([selectedUid, sortBy, sortDirection, videoCategoryFilter], applyVideoFilters)
watch(videoPage, () => { if (page.value === 'videos') void refreshVideos() })
watch(page, () => { if (page.value === 'videos') void refreshVideos() })
async function mutate(action: () => Promise<void>, message: string | (() => string)) {
  if (busy.value || loading.value) return
  busy.value = true
  error.value = ''
  notice.value = ''
  try {
    await action()
    closeDialogs()
    notice.value = typeof message === 'function' ? message() : message
    await reload()
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '操作失败，请刷新后重试。'
  } finally { busy.value = false }
}
async function importCreator() {
  await mutate(async () => {
    const uid = parseCreatorUid(creatorLink.value)
    if (manualCreator.value) {
      if (!manualName.value.trim()) throw new Error('请填写 UP 主昵称。')
      await createBenchmarkCreatorManually(uid, manualName.value.trim(), manualAvatar.value.trim())
    } else await addBenchmarkCreator(uid)
    creatorLink.value = ''
  }, '账号已导入，重复导入会保留首次添加人。')
}
async function importVideo() {
  await mutate(async () => {
    const uid = importUid.value
    const bvid = videoBvid.value.trim()
    if (!uid || !benchmarkCreators.value.some(creator => creator.uid === uid)) throw new Error('请选择有效的导入目标 UP 主。')
    if (!/^BV[0-9A-Za-z]{10}$/.test(bvid)) throw new Error('请输入有效的 BV 号（BV 开头，共 12 位）。')
    await importBenchmarkVideo(uid, bvid)
    videoBvid.value = ''
  }, '视频已导入，列表筛选、搜索和排序保持不变。若未显示，请调整筛选或搜索条件。')
}
function openCreatorEdit(uid: string, name: string, categoryIds: string[]) {
  editingCreator.value = uid
  creatorDraft.value = { name, categoryIds: [...categoryIds] }
  error.value = ''
}
function saveCreator() {
  const name = creatorDraft.value.name.trim()
  if (!name) { error.value = '请输入显示名称。'; return }
  const uid = editingCreator.value
  if (!uid) return
  void mutate(() => updateBenchmarkCreator(uid, name, creatorDraft.value.categoryIds), 'UP 主信息已更新。')
}
const editingVideo = ref<BenchmarkVideo | null>(null)
const deletingVideo = ref<BenchmarkVideo | null>(null)
const videoDraft = ref({ title: '', category: '', categoryIds: [] as string[] })
function openVideoEdit(video: BenchmarkVideo) {
  editingVideo.value = video
  videoDraft.value = { title: video.title, category: video.category, categoryIds: [...video.categoryIds] }
  error.value = ''
}
async function saveVideo() {
  const video = editingVideo.value
  const title = videoDraft.value.title.trim()
  const category = videoDraft.value.category.trim()
  if (!video || !title || !category) { error.value = '请填写标题和分区，内容不能只有空白。'; return }
  await mutate(() => updateBenchmarkVideo(video, title, category, videoDraft.value.categoryIds), '视频标题、B站分区和自定义分类已更新。')
}
async function confirmDeleteCreator() {
  const uid = deletingCreator.value
  if (!uid) return
  let count = 0
  await mutate(async () => { count = (await deleteBenchmarkCreator(uid)).deleted_videos }, () => `已删除 1 个 UP 主及 ${count} 条关联视频。`)
}
function closeDialogs() {
  showImportVideo.value = false
  editingVideo.value = null
  deletingVideo.value = null
  syncUid.value = null
  editingCreator.value = null
  deletingCreator.value = null
  error.value = ''
}
const menuVideo = ref<BenchmarkVideo | null>(null)
const videoMenu = ref<HTMLDivElement | null>(null)
function closeVideoMenu() {
  videoMenu.value?.hidePopover()
  menuVideo.value = null
}
async function toggleVideoMenu(video: BenchmarkVideo, event: MouseEvent) {
  if (busy.value || loading.value) return
  const wasOpen = menuVideo.value?.id === video.id
  closeVideoMenu()
  if (wasOpen) return
  const rect = (event.currentTarget as HTMLButtonElement).getBoundingClientRect()
  menuVideo.value = video
  await nextTick()
  const menu = videoMenu.value
  if (!menu || menuVideo.value?.id !== video.id) return
  menu.showPopover()
  menu.style.left = `${Math.max(8, Math.min(rect.right - menu.offsetWidth, window.innerWidth - menu.offsetWidth - 8))}px`
  menu.style.top = `${Math.max(8, Math.min(rect.bottom + 4, window.innerHeight - menu.offsetHeight - 8))}px`
}
function closeMenuOutside(event: MouseEvent) {
  const target = event.target as Element
  if (!target.closest('[aria-controls="benchmark-video-menu"]') && !videoMenu.value?.contains(target)) closeVideoMenu()
}
function closeMenuOnEscape(event: KeyboardEvent) {
  if (event.key === 'Escape') closeVideoMenu()
}
watch([filteredVideos, search, selectedUid, () => route.fullPath, busy, loading], closeVideoMenu)
onMounted(() => {
  void reload()
  window.addEventListener('click', closeMenuOutside)
  window.addEventListener('keydown', closeMenuOnEscape)
  window.addEventListener('scroll', closeVideoMenu, true)
  window.addEventListener('resize', closeVideoMenu)
})
onBeforeUnmount(() => {
  window.removeEventListener('click', closeMenuOutside)
  window.removeEventListener('keydown', closeMenuOnEscape)
  window.removeEventListener('scroll', closeVideoMenu, true)
  window.removeEventListener('resize', closeVideoMenu)
})
</script>

<template>
  <div class="benchmark-page">
    <header class="page-heading"><h1>{{ route.meta.title }}</h1><button type="button" class="secondary-button" :disabled="loading || busy" @click="reload">刷新数据</button></header>
    <div v-if="error" class="storage-error" role="alert">{{ error }}</div>
    <div v-for="(message, resource) in resourceErrors" :key="resource" class="storage-error" role="alert">{{ resource }}加载失败 · {{ message }}。已成功加载的数据仍保留。<button type="button" class="text-button" :disabled="busy || loading" @click="resource === '视频' ? refreshVideos() : reload()">重试</button></div>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="loading || (busy && !syncController)" class="notice" role="status">{{ busy ? '正在提交，请稍候…' : '正在加载共享数据…' }}</p>
    <section v-if="syncingName" class="notice sync-progress" aria-label="同步进度">
      <strong>{{ syncingName }} · 同步进度</strong><button type="button" class="text-button" @click="syncCollapsed = !syncCollapsed">{{ syncCollapsed ? '展开日志' : '收起日志' }}</button>
      <p v-if="busy">收起日志不会取消同步。详情读取数量不代表写入数量，只有服务端完成确认才表示事务已提交。离开页面后如连接中断，请刷新确认结果。</p>
      <ol v-show="!syncCollapsed" role="log" aria-live="polite"><li v-for="(event, index) in syncEvents" :key="index">{{ syncProgressText(event) }}</li></ol>
      <p v-if="syncFailed">未收到成功提交确认，不能确认本次写入数量。请刷新确认服务端结果后重试。</p>
      <button v-if="syncFailed" type="button" class="text-button" :disabled="busy || loading" @click="reload">刷新确认结果</button>
      <button v-if="syncFailed" type="button" class="text-button" :disabled="busy || loading" @click="retrySync">刷新账号后重试同步</button>
      <button type="button" class="text-button" :disabled="busy" @click="syncingName = ''; syncEvents = []">关闭日志</button>
    </section>
    <fieldset :disabled="busy" style="border: 0; padding: 0; margin: 0; min-width: 0">
    <template v-if="page === 'dashboard'">
      <div class="metrics"><section v-for="metric in metrics" :key="metric.title" class="panel metric"><h2>{{ metric.title }}</h2><strong>{{ metric.value?.toLocaleString('zh-CN') ?? '—' }}</strong></section></div>
      <section class="panel"><h2>对标账号表现 · 已收录视频统计快照</h2><p class="snapshot-note">仅统计服务端已收录视频的最近保存数据，不代表 UP 主全部投稿的实时总量。</p><div class="table-wrap"><table><thead><tr><th>UP 主</th><th>粉丝</th><th>本地收录数</th><th>累计播放</th></tr></thead><tbody><tr v-for="creator in benchmarkCreators" :key="creator.uid"><td>{{ creator.name }}</td><td>{{ creator.followers.toLocaleString('zh-CN') }}</td><td>{{ accountStats.get(creator.uid)?.video_count ?? '—' }}</td><td>{{ accountStats.get(creator.uid)?.views.toLocaleString('zh-CN') ?? '—' }}</td></tr></tbody></table></div></section>
    </template>
    <section v-else-if="page === 'accounts'" class="panel">
      <div class="section-heading"><h2>对标 UP 主列表</h2></div>
      <form class="toolbar" @submit.prevent="importCreator"><label>UP 主主页链接<input v-model="creatorLink" placeholder="https://space.bilibili.com/数字UID"></label><button class="primary-button" type="submit">导入 UP 主</button><label><input v-model="manualCreator" type="checkbox">手动创建</label><template v-if="manualCreator"><label>昵称<input v-model="manualName" required maxlength="200"></label><label>头像（可选）<input v-model="manualAvatar" type="url" maxlength="2048"></label></template><span>自动读取失败时可手动创建</span></form>
      <div class="filters"><label>搜索账号<input v-model="creatorSearchDraft" type="search" placeholder="名称或 UID"></label><button type="button" class="primary-button" @click="creatorSearch = creatorSearchDraft.trim(); creatorPage = 1">搜索账号</button><label>搜索添加人选项<input v-model="adderSearchDraft" type="search" placeholder="输入添加人名称或 ID"></label><button type="button" class="primary-button" @click="adderSearch = adderSearchDraft.trim()">搜索添加人</button><label>添加人<select v-model="creatorFilter"><option value="">全部用户</option><option value="mine">我添加的</option><option v-for="adder in adders" :key="adder.id" :value="adder.id">{{ adder.name }}</option></select></label><label>分类<select v-model="categoryFilter"><option value="">全部分类</option><option v-if="categoryFilter && !benchmarkCategories.some(item => item.id === categoryFilter)" :value="categoryFilter">原筛选分类已删除</option><option v-for="category in benchmarkCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label></div>
      <div class="table-wrap"><table><thead><tr><th>UP 主</th><th>UID</th><th>分类</th><th>粉丝</th><th>B站投稿数</th><th>B站获赞数</th><th>本地收录数</th><th>添加人</th><th>添加时间</th><th>操作</th></tr></thead><tbody><tr v-for="creator in pagedCreators" :key="creator.uid"><td class="creator-name"><div class="creator-heading"><span class="avatar"><img v-if="creator.avatar_url && failedAvatars[creator.id] !== creator.avatar_url" :src="creator.avatar_url" :alt="`${creator.name}的头像`" referrerpolicy="no-referrer" @error="failedAvatars[creator.id] = creator.avatar_url"><template v-else>{{ Array.from(creator.name)[0] }}</template></span><a :href="`https://space.bilibili.com/${creator.uid}`" target="_blank" rel="noopener noreferrer">{{ creator.name }}</a></div><p class="profile-text">{{ creator.signature || '暂无签名' }}</p><p class="profile-text official">{{ creator.official_title || (creator.official_type >= 0 || creator.official_role > 0 ? 'B站认证' : '暂无认证') }}<span v-if="creator.official_description"> · {{ creator.official_description }}</span></p></td><td>{{ creator.uid }}</td><td><span v-for="id in creator.categoryIds" :key="id" class="category-chip">{{ benchmarkCategories.find(category => category.id === id)?.name }}</span><span v-if="!creator.categoryIds.length">—</span></td><td>{{ creator.followers.toLocaleString('zh-CN') }}</td><td>{{ creator.archive_count.toLocaleString('zh-CN') }}</td><td>{{ creator.total_likes.toLocaleString('zh-CN') }}</td><td>{{ accountStats.get(creator.uid)?.video_count ?? '—' }}</td><td>{{ creatorName(creator) }}</td><td>{{ new Date(creator.createdAt).toLocaleString('zh-CN') }}</td><td class="row-actions"><RouterLink class="action-link" :to="{ path: '/benchmark/videos', query: { up: creator.uid } }">查看视频</RouterLink><button class="text-button" type="button" @click="openSync(creator.uid)">视频同步配置</button><button class="text-button" type="button" @click="mutate(() => refreshBenchmarkCreator(creator.uid), '账号完整资料已刷新。')">刷新资料</button><button class="text-button" type="button" @click="openCreatorEdit(creator.uid, creator.name, creator.categoryIds)">编辑</button><button class="text-button" type="button" @click="deletingCreator = creator.uid">删除</button></td></tr></tbody></table><p v-if="!loading && !filteredCreators.length && !resourceErrors['账号']" class="empty-state">没有符合筛选条件的对标 UP 主。</p></div>
      <nav class="pagination" aria-label="账号分页"><button type="button" class="secondary-button" :disabled="creatorPage <= 1" @click="creatorPage--">上一页</button><span>共 {{ filteredCreators.length }} 个账号，第 {{ creatorPage }} / {{ Math.max(1, Math.ceil(filteredCreators.length / 50)) }} 页</span><button type="button" class="secondary-button" :disabled="creatorPage * 50 >= filteredCreators.length" @click="creatorPage++">下一页</button></nav>
    </section>
    <section v-else class="panel">
      <div class="section-heading video-list-heading">
        <div><h2>对标视频</h2><p class="snapshot-note">当前筛选共 {{ videoTotal }} 条，每页 50 条</p><p v-if="!benchmarkCreators.some(creator => creator.uid === selectedUid)" class="snapshot-note">选择一位 UP 主后可配置视频同步</p></div>
        <div class="video-list-actions">
          <button class="secondary-button" type="button" :disabled="loading || busy || !benchmarkCreators.some(creator => creator.uid === selectedUid)" @click="openSync(selectedUid)">视频同步配置</button>
          <button class="primary-button" type="button" :disabled="loading || busy" @click="openVideoImport">导入视频</button>
        </div>
      </div>
      <div class="filters video-filters" aria-label="视频筛选">
        <label>筛选 UP 主<select v-model="selectedUid"><option value="">全部 UP 主</option><option v-if="selectedUid && !benchmarkCreators.some(item => item.uid === selectedUid)" :value="selectedUid">UID {{ selectedUid }}（原筛选账号）</option><option v-for="creator in benchmarkCreators" :key="creator.uid" :value="creator.uid">{{ creator.name }}</option></select></label>
        <label>搜索视频<input v-model="videoSearchDraft" type="search" placeholder="搜索标题或 BV 号"></label>
        <button type="button" class="primary-button" @click="searchVideos">搜索视频</button>
        <label>视频分类<select v-model="videoCategoryFilter"><option value="">全部分类</option><option v-if="videoCategoryFilter && !benchmarkVideoCategories.some(item => item.id === videoCategoryFilter)" :value="videoCategoryFilter">原筛选分类已删除</option><option v-for="category in benchmarkVideoCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
      </div>
      <div class="filters video-sort" aria-label="视频排序">
        <label>排序字段<select v-model="sortBy"><option value="published_at">发布时间</option><option value="views">播放量</option><option value="likes">点赞数</option><option value="favorite">收藏数</option></select></label>
        <label>排序方向<select v-model="sortDirection"><option value="desc">{{ sortBy === 'published_at' ? '最新优先' : '从高到低' }}</option><option value="asc">{{ sortBy === 'published_at' ? '最早优先' : '从低到高' }}</option></select></label>
      </div>
      <p v-if="resourceErrors['视频']" class="snapshot-note">当前显示上次成功加载的视频，可能与当前筛选不同，请重试。</p>
      <div v-if="filteredVideos.length" class="table-wrap"><table><thead><tr><th>视频</th><th>自定义分类</th><th>UP 主</th><th>核心统计</th><th>发布时间</th><th>操作</th></tr></thead><tbody><tr v-for="video in filteredVideos" :key="video.id"><td><div class="video-cell"><span class="video-cover"><img v-if="video.cover_url && !failedImages[video.cover_url]" :src="video.cover_url" :alt="video.title" referrerpolicy="no-referrer" @error="failedImages[video.cover_url] = true"><span v-else>暂无封面</span><small>{{ formatDuration(video.duration) }}</small></span><div class="video-info"><strong>{{ video.title }}</strong><span>{{ video.bvid }} · B站分区 {{ video.category }}</span></div></div></td><td><span v-for="id in video.categoryIds" :key="id" class="category-chip">{{ benchmarkVideoCategories.find(category => category.id === id)?.name }}</span><span v-if="!video.categoryIds.length">—</span></td><td>{{ creatorNames.get(video.uid) }}</td><td><div class="core-stats"><span>播放 {{ video.views.toLocaleString('zh-CN') }} · 点赞 {{ video.likes.toLocaleString('zh-CN') }}</span><span>收藏 {{ video.favorite.toLocaleString('zh-CN') }} · 投币 {{ video.coin.toLocaleString('zh-CN') }}</span><span>弹幕 {{ video.danmaku.toLocaleString('zh-CN') }} · 评论 {{ video.reply.toLocaleString('zh-CN') }} · 分享 {{ video.share.toLocaleString('zh-CN') }}</span></div></td><td>{{ new Date(video.publishedAt).toLocaleString('zh-CN') }}</td><td><button class="text-button more-button" type="button" :aria-label="`${video.title}的更多操作`" :aria-expanded="menuVideo?.id === video.id" aria-controls="benchmark-video-menu" @click.stop="toggleVideoMenu(video, $event)">⋯</button></td></tr></tbody></table></div>
      <p v-else-if="!loading && !resourceErrors['视频']" class="empty-state" role="status">没有找到匹配的视频，请调整 UP 主或搜索关键词。</p>
      <nav class="pagination" aria-label="视频分页"><button type="button" class="secondary-button" :disabled="videoPage <= 1 || !!resourceErrors['视频']" @click="videoPage--">上一页</button><span>第 {{ videoPage }} / {{ Math.max(1, Math.ceil(videoTotal / 50)) }} 页</span><button type="button" class="secondary-button" :disabled="videoPage * 50 >= videoTotal || !!resourceErrors['视频']" @click="videoPage++">下一页</button></nav>
    </section>
    <div v-if="showImportVideo" class="modal-backdrop">
      <section class="dialog import-video-dialog" role="dialog" aria-modal="true" aria-labelledby="import-video-title">
        <header class="dialog-heading"><h2 id="import-video-title">导入视频</h2><button class="text-button" type="button" :disabled="busy" @click="closeVideoImport">关闭</button></header>
        <form @submit.prevent="importVideo">
          <label>导入目标 UP 主<select v-model="importUid" required :disabled="busy || loading"><option disabled value="">请选择导入目标 UP 主</option><option v-for="creator in benchmarkCreators" :key="creator.uid" :value="creator.uid">{{ creator.name }}（{{ creator.uid }}）</option></select></label>
          <label>BV 号<input v-model="videoBvid" placeholder="请输入 BV 号，如 BV1xx411c7mD" required :disabled="busy || loading" autocomplete="off"></label>
          <p>导入目标独立于列表 UP 主筛选，导入后保留当前筛选、搜索和排序。</p>
          <p v-if="!benchmarkCreators.length">暂无可选 UP 主，请先在对标账号页导入 UP 主。</p>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <p v-if="busy" role="status">正在导入，请稍候…</p>
          <footer class="dialog-actions"><button class="secondary-button" type="button" :disabled="busy" @click="closeVideoImport">取消</button><button class="primary-button" type="submit" :disabled="busy || loading || !benchmarkCreators.length">确认导入</button></footer>
        </form>
      </section>
    </div>
    <div v-if="syncUid !== null" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="sync-title">
        <header class="dialog-heading"><div><h2 id="sync-title">视频同步配置</h2><p>{{ creatorNames.get(syncUid) }}</p></div><button class="text-button" type="button" @click="syncUid = null">关闭</button></header>
        <form @submit.prevent="syncCreator">
          <label>本次同步数量<input v-model.number="syncLimit" type="number" min="1" max="1000" step="1" required :disabled="busy"></label>
          <p>默认 5 条，可输入 1–1000 的整数。单条详情失败会跳过并记录，成功视频继续保存。完整账号资料可单独刷新。</p>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <footer class="dialog-actions"><button class="secondary-button" type="button" @click="syncUid = null">取消</button><button class="primary-button" type="submit" :disabled="busy">开始同步</button></footer>
        </form>
      </section>
    </div>
    <div v-if="selectedVideo" class="modal-backdrop"><section class="dialog video-dialog" role="dialog" aria-modal="true" aria-labelledby="benchmark-video-title"><header class="dialog-heading"><div><h2 id="benchmark-video-title">{{ selectedVideo.title }}</h2><p>{{ selectedVideo.bvid }} · B站分区 {{ selectedVideo.category }}</p></div><button class="text-button" type="button" @click="selectedVideo = null">关闭</button></header>
      <div class="profile-cover"><img v-if="selectedVideo.cover_url && !failedImages[selectedVideo.cover_url]" :src="selectedVideo.cover_url" :alt="selectedVideo.title" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.cover_url] = true"><span v-else>暂无封面</span></div>
      <p>时长 {{ formatDuration(selectedVideo.duration) }} · {{ new Date(selectedVideo.publishedAt).toLocaleString('zh-CN') }}</p>
      <p>自定义分类 <span v-for="id in selectedVideo.categoryIds" :key="id" class="category-chip">{{ benchmarkVideoCategories.find(category => category.id === id)?.name }}</span><span v-if="!selectedVideo.categoryIds.length">—</span></p>
      <p class="owner-line"><img v-if="selectedVideo.owner_avatar_url && !failedImages[selectedVideo.owner_avatar_url]" :src="selectedVideo.owner_avatar_url" alt="作者头像" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.owner_avatar_url] = true"><span v-else class="avatar">{{ Array.from(selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) || '?')[0] }}</span>作者 {{ selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) }}（{{ selectedVideo.owner_uid || selectedVideo.uid }}）</p>
      <h3>视频简介</h3><p class="video-description">{{ selectedVideo.description || '暂无简介' }}</p>
      <h3>全部统计</h3><dl class="stats-grid"><template v-for="(value, key) in videoStatistics(selectedVideo)" :key="key"><dt>{{ statLabels[key] || key }} <small>{{ key }}</small></dt><dd>{{ displayStat(value) }}</dd></template></dl>
      <details><summary>原始统计与作者快照</summary><pre>{{ JSON.stringify({ stat: selectedVideo.stat, owner: selectedVideo.owner }, null, 2) }}</pre></details>
    </section></div>
    <div v-if="editingCreator !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="creator-edit-title"><header class="dialog-heading"><h2 id="creator-edit-title">编辑对标 UP 主</h2><button class="text-button" type="button" @click="closeDialogs">关闭</button></header><form @submit.prevent="saveCreator"><label>显示名称<input v-model="creatorDraft.name"></label><fieldset class="category-options" aria-label="账号分类，可多选"><legend>账号分类，可多选</legend><label v-for="category in benchmarkCategories" :key="category.id" class="check-option"><input v-model="creatorDraft.categoryIds" type="checkbox" :value="category.id">{{ category.name }}</label><p v-if="!benchmarkCategories.length">暂无账号分类，请先在分类管理页创建。</p></fieldset><p v-if="error" class="form-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="submit">保存</button></footer></form></section></div>
    <div v-if="deletingCreator !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true"><h2>删除对标 UP 主</h2><p>确认删除 {{ creatorNames.get(deletingCreator) }} 及其 {{ accountStats.get(deletingCreator)?.video_count ?? '数量待刷新确认的' }} 条关联视频？此操作无法撤销。</p><p v-if="error" class="form-error">{{ error }}</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="button" @click="confirmDeleteCreator">确认删除</button></footer></section></div>
    <div v-if="editingVideo" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="video-edit-title"><header class="dialog-heading"><h2 id="video-edit-title">编辑视频</h2><button type="button" class="text-button" @click="closeDialogs">关闭</button></header><form @submit.prevent="saveVideo"><p>{{ editingVideo.bvid }} · {{ creatorNames.get(editingVideo.uid) }}</p><label>视频标题<input v-model="videoDraft.title" maxlength="500" required></label><label>B站分区<input v-model="videoDraft.category" maxlength="120" required></label><fieldset class="category-options" aria-label="视频分类，可多选"><legend>视频分类，可多选</legend><label v-for="category in benchmarkVideoCategories" :key="category.id" class="check-option"><input v-model="videoDraft.categoryIds" type="checkbox" :value="category.id">{{ category.name }}</label><p v-if="!benchmarkVideoCategories.length">暂无视频分类，请先在分类管理页创建。</p></fieldset><p>保存标题、B站分区与自定义分类，封面、作者快照、简介与统计数据保持不变。</p><p v-if="error" class="form-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button type="button" class="secondary-button" @click="closeDialogs">取消</button><button type="submit" class="primary-button">保存</button></footer></form></section></div>
    <div v-if="deletingVideo" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="video-delete-title"><h2 id="video-delete-title">删除对标视频</h2><p>确认删除“{{ deletingVideo.title }}”（{{ deletingVideo.bvid }}）？此操作无法撤销。</p><p v-if="error" class="form-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button type="button" class="secondary-button" @click="closeDialogs">取消</button><button type="button" class="primary-button" @click="mutate(() => deleteBenchmarkVideo(deletingVideo!), '已删除 1 条对标视频。')">确认删除</button></footer></section></div>
    </fieldset>
    <div id="benchmark-video-menu" ref="videoMenu" popover="manual" class="video-menu" @click="closeVideoMenu">
      <template v-if="menuVideo">
        <button class="text-button" type="button" :disabled="busy || loading" @click="selectedVideo = menuVideo">视频详情</button>
        <button class="text-button" type="button" :disabled="busy || loading" @click="openVideoEdit(menuVideo)">编辑视频与分类</button>
        <button class="text-button" type="button" :disabled="busy || loading" @click="error = ''; deletingVideo = menuVideo">删除视频</button>
        <a :href="`https://www.bilibili.com/video/${menuVideo.bvid}`" target="_blank" rel="noopener noreferrer">在 B 站打开</a>
      </template>
    </div>
  </div>
</template>

<style scoped>
.benchmark-page { max-width: 1560px; margin: 0 auto; }
.video-list-heading { flex-wrap: wrap; }
.video-list-heading .snapshot-note { margin-top: 6px; }
.video-list-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.filters.video-filters { margin: 0; padding-bottom: 18px; border-bottom: 1px solid #f0f1f5; }
.filters.video-sort { margin: 18px 0; }
.video-sort select { width: 180px; }
.import-video-dialog select { box-sizing: border-box; min-height: 37px; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: #555b69; background: white; font: inherit; }
.dialog.import-video-dialog form input, .dialog.import-video-dialog select { width: 100%; min-width: 0; }
.pagination { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 12px; margin-top: 18px; color: #888f9e; font-size: 12px; }
.snapshot-note { margin-top: 12px; color: #888f9e; font-size: 12px; line-height: 1.7; }
.video-menu a { padding: 6px 9px; border-radius: 5px; background: #f0fbff; color: #5eb9d6; text-decoration: none; font-size: 12px; }
.sync-progress > button { margin-left: 12px; }
.dialog form > label { margin-top: 14px; }
button:disabled { opacity: .5; cursor: not-allowed; }
.sync-progress { overflow-wrap: anywhere; }
.sync-progress ol { margin: 10px 0; padding-left: 20px; line-height: 1.8; }
.sync-progress p { margin-top: 6px; }
.sync-progress button:disabled { opacity: .5; cursor: not-allowed; }
.video-cell { display: flex; align-items: center; gap: 12px; }
.video-cover { position: relative; display: grid; place-items: center; flex: none; width: 112px; height: 63px; overflow: hidden; border-radius: 6px; background: #f4f5f8; color: #9299a6; font-size: 11px; }
.video-cover img, .profile-cover img { width: 100%; height: 100%; object-fit: cover; }
.video-cover small { position: absolute; right: 4px; bottom: 4px; color: white; background: #262532b0; padding: 2px 4px; border-radius: 3px; }
.core-stats { display: grid; gap: 6px; font-size: 11px; }
.video-info strong { display: block; max-width: 320px; overflow: hidden; text-overflow: ellipsis; }
.dialog.video-dialog { width: min(100%, 680px); overflow-wrap: anywhere; color: #505767; }
.profile-cover { display: grid; place-items: center; width: min(100%, 420px); aspect-ratio: 16 / 9; overflow: hidden; border-radius: 8px; background: #f4f5f8; color: #9299a6; }
.owner-line { display: flex; align-items: center; gap: 8px; }
.owner-line img { width: 32px; height: 32px; border-radius: 50%; object-fit: cover; }
.video-description { white-space: pre-wrap; }
.video-dialog h3 { margin-top: 20px; font-size: 13px; }
.stats-grid { display: grid; grid-template-columns: minmax(100px, 1fr) minmax(0, 1fr); gap: 10px; font-size: 12px; }
.stats-grid dt { color: #9299a6; }.stats-grid dd { margin: 0; overflow-wrap: anywhere; }
.video-dialog pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 12px; background: #f7f8fb; border-radius: 6px; font-size: 12px; }
h1, h2, p { margin: 0; }
.page-heading, .section-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 20px; }
h1 { color: #383d4b; font-size: 24px; font-weight: 650; }
h2 { color: #737b8b; font-size: 13px; font-weight: 550; }
.demo-badge { padding: 5px 9px; border-radius: 5px; color: #78b3c5; background: #f0fbff; font-size: 10px; }
.panel { min-width: 0; padding: 23px 24px; border: 1px solid #eceef3; border-radius: 11px; background: white; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 18px; margin-bottom: 24px; }
.metric strong { display: block; margin-top: 16px; color: #5eb9d6; font-size: 28px; font-weight: 650; }
.table-wrap { overflow-x: auto; margin-top: 18px; }
table { width: 100%; border-collapse: collapse; text-align: left; white-space: nowrap; }
th { padding: 12px 13px; color: #949ba9; background: #f8f9fb; font-size: 11px; font-weight: 400; }
td { padding: 14px 13px; border-bottom: 1px solid #f0f1f5; color: #737b8b; font-size: 12px; }
tbody tr:last-child td { border-bottom: 0; }
.creator-heading { display: flex; align-items: center; gap: 10px; }
.avatar { display: grid; flex: none; width: 38px; height: 38px; place-items: center; border-radius: 10px; color: #6d919d; background: #e4f3f8; font-size: 16px; }
.avatar img { width: 100%; height: 100%; border-radius: inherit; object-fit: cover; }
.profile-text { min-width: 180px; max-width: 300px; margin-top: 8px; color: #858c9a; font-size: 11px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.official { margin-top: 4px; color: #78b3c5; }
.creator-name a, .action-link, .text-button { color: #5eb9d6; text-decoration: none; }
.row-actions { display: flex; align-items: center; gap: 12px; }
.text-button { border: 0; padding: 4px 0; background: transparent; font: inherit; cursor: pointer; }
.more-button { min-width: 32px; padding: 6px 9px; border-radius: 5px; background: #f0fbff; font-size: 22px; line-height: 1; }
.video-menu { position: fixed; inset: auto; margin: 0; min-width: 140px; max-width: calc(100vw - 16px); max-height: calc(100dvh - 16px); overflow: auto; padding: 6px; border: 1px solid #eceef3; border-radius: 8px; background: white; box-shadow: 0 8px 24px #26253224; }
.video-menu:popover-open { display: grid; gap: 4px; }
.video-menu button { padding: 6px 9px; border-radius: 5px; background: #f0fbff; text-align: left; font-size: 12px; }
.video-menu button:disabled, .more-button:disabled { opacity: .5; cursor: not-allowed; }
.action-link { display: inline-block; border-radius: 5px; padding: 7px 10px; background: #f0fbff; }
.filters, .toolbar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 14px; margin: 14px 0; }
.filters label, .toolbar label, .dialog label { display: flex; flex-direction: column; gap: 7px; color: #888f9e; font-size: 11px; }
.filters select, .filters input, .toolbar input, .dialog input:not([type=checkbox]) { box-sizing: border-box; min-height: 37px; width: 250px; max-width: 100%; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: #555b69; background: white; font: inherit; }
.toolbar span { padding-bottom: 10px; color: #999fac; font-size: 10px; }
.primary-button, .secondary-button { min-height: 36px; border: 0; border-radius: 6px; padding: 0 13px; cursor: pointer; font: inherit; font-size: 11px; }
.primary-button { color: white; background: #7dcee7; }.secondary-button { color: #717989; background: #f4f5f8; }
.category-list { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 18px 0; color: #888f9e; font-size: 11px; }
.category-chip { display: inline-block; margin: 0 5px 4px 0; padding: 6px 8px; border-radius: 5px; color: #777f8e; background: #f5f6f9; }
.category-chip button { margin-left: 8px; border: 0; padding: 0; color: #66b5ce; background: transparent; cursor: pointer; font: inherit; }
.video-info strong { color: #4d5260; font-weight: 550; }.video-info span { display: block; margin-top: 6px; color: #a6acb8; font-size: 10px; }
.empty-state { padding: 42px 12px; color: #9296a2; text-align: center; }
.notice, .storage-error { margin-bottom: 14px; padding: 10px 13px; border-radius: 7px; font-size: 11px; }.notice { color: #56886c; background: #f5fbf7; }.storage-error { color: #4491a9; background: #fff5f5; }
.modal-backdrop { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; padding: 16px; background: #26253270; }
.dialog { box-sizing: border-box; width: min(100%, 430px); max-height: calc(100dvh - 32px); overflow: auto; padding: 22px; border: 1px solid #edf0f1; border-radius: 12px; background: white; box-shadow: 0 20px 60px #17151e24; }
.dialog-heading, .dialog-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
.dialog-actions { justify-content: flex-end; margin: 20px 0 0; }.dialog fieldset { display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0 0; padding: 12px; border: 1px solid #eceef3; border-radius: 7px; }.dialog legend { color: #888f9e; font-size: 11px; }.dialog .check-option { flex-direction: row; align-items: center; }.dialog p { margin-top: 14px; color: #717989; font-size: 12px; line-height: 1.6; }.form-error { color: #5fb8d4 !important; }
.dialog .category-options { display: block; min-width: 0; max-height: 180px; overflow-y: auto; padding: 8px; }
.dialog .category-options .check-option { align-items: flex-start; gap: 8px; padding: 8px; line-height: 1.6; overflow-wrap: anywhere; cursor: pointer; }
.dialog .category-options input { flex: none; width: 14px; height: 14px; margin: 2px 0 0; accent-color: #7dcee7; }
@media (max-width: 900px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) { .panel { padding: 18px 14px; }.metrics { gap: 12px; }.metric strong { font-size: 23px; }.page-heading { align-items: flex-start; flex-direction: column; }.filters { flex-direction: column; align-items: stretch; }.filters select, .filters input, .toolbar input { width: 100%; }.toolbar { align-items: stretch; flex-direction: column; }.toolbar span { padding: 0; } }
</style>

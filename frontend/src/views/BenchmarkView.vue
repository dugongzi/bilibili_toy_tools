<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { formatDuration, videoStatistics, displayStat, statLabels, syncProgressText, type SyncProgress } from '../utils/api'
import type { BenchmarkVideo } from '../utils/benchmark'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import {
  addBenchmarkCreator, benchmarkCategories, benchmarkCreators, benchmarkIdentity, benchmarkVideos, clearBenchmarkData, loadBenchmarkData, syncBenchmarkCreator, importBenchmarkVideo,
  createBenchmarkCategory, creatorName, deleteBenchmarkCategory, deleteBenchmarkCreator, parseCreatorUid,
  renameBenchmarkCategory, updateBenchmarkCreator,
} from '../utils/benchmark'

const route = useRoute()
const router = useRouter()
const search = ref('')
const selectedVideo = ref<BenchmarkVideo | null>(null)
const failedImages = ref<Record<string, boolean>>({})
const notice = ref('')
const failedAvatars = ref<Record<string, string>>({})
const error = ref('')
const creatorLink = ref('')
const categoryName = ref('')
const creatorFilter = ref('')
const categoryFilter = ref('')
const editingCreator = ref<string | null>(null)
const editingCategory = ref<string | null>(null)
const deletingCreator = ref<string | null>(null)
const deletingCategory = ref<string | null>(null)
const creatorDraft = ref({ name: '', categoryIds: [] as string[] })
const categoryDraft = ref('')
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
const filteredVideos = computed(() => {
  const keyword = search.value.trim().toLocaleLowerCase()
  return benchmarkVideos.value.filter(video => (!selectedUid.value || video.uid === selectedUid.value)
    && (!keyword || `${video.title} ${video.bvid}`.toLocaleLowerCase().includes(keyword)))
})
const filteredCreators = computed(() => benchmarkCreators.value.filter(creator =>
  (!creatorFilter.value || creatorFilter.value === 'mine' && creator.createdBy === benchmarkIdentity.value.id || creator.createdBy === creatorFilter.value)
  && (!categoryFilter.value || creator.categoryIds.includes(categoryFilter.value)),
))
const creatorNames = computed(() => new Map(benchmarkCreators.value.map(creator => [creator.uid, creator.name])))
const adders = computed(() => [...new Map(benchmarkCreators.value.map(creator => [creator.createdBy, { id: creator.createdBy, name: creatorName(creator) }])).values()])
const metrics = computed(() => [
  { title: '对标 UP 主', value: benchmarkCreators.value.length },
  { title: '对标视频', value: benchmarkVideos.value.length },
  { title: '累计播放', value: benchmarkVideos.value.reduce((sum, video) => sum + video.views, 0) },
  { title: '累计点赞', value: benchmarkVideos.value.reduce((sum, video) => sum + video.likes, 0) },
])

const loading = ref(false)
const busy = ref(false)
const syncEvents = ref<SyncProgress[]>([])
const syncingName = ref('')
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
    const controller = new AbortController()
    syncController = controller
    try {
      syncUid.value = null
      count = await syncBenchmarkCreator(uid, limit, event => syncEvents.value.push(event), controller.signal)
      if (controller.signal.aborted) throw new Error('同步已中止')
    } finally { syncController = undefined }
  }, () => `已同步 ${count} 条视频。`)
}
const videoBvid = ref('')
async function reload() {
  selectedVideo.value = null
  loading.value = true
  error.value = ''
  try { await loadBenchmarkData() }
  catch (cause) {
    clearBenchmarkData()
    error.value = cause instanceof Error ? cause.message : '数据加载失败。'
  } finally { loading.value = false }
}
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
    await addBenchmarkCreator(parseCreatorUid(creatorLink.value))
    creatorLink.value = ''
  }, '账号已导入，重复导入会保留首次添加人。')
}
async function createCategory() {
  await mutate(async () => {
    await createBenchmarkCategory(categoryName.value)
    categoryName.value = ''
  }, '分类已创建。')
}
async function importVideo() {
  await mutate(async () => {
    if (!selectedUid.value) throw new Error('请选择 UP 主。')
    await importBenchmarkVideo(selectedUid.value, videoBvid.value.trim())
    videoBvid.value = ''
  }, '视频已导入。')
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
function openCategoryEdit(id: string, name: string) {
  editingCategory.value = id
  categoryDraft.value = name
  error.value = ''
}
function saveCategory() {
  const id = editingCategory.value
  if (!id) return
  void mutate(() => renameBenchmarkCategory(id, categoryDraft.value), '分类已更新。')
}
function closeDialogs() {
  syncUid.value = null
  editingCreator.value = null
  editingCategory.value = null
  deletingCreator.value = null
  deletingCategory.value = null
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
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="loading || (busy && !syncController)" class="notice" role="status">{{ busy ? '正在提交，请稍候…' : '正在加载共享数据…' }}</p>
    <section v-if="syncingName" class="notice sync-progress" aria-label="同步进度">
      <strong>{{ syncingName }} · 同步进度</strong><p v-if="busy">离开页面会中止同步，已提交的数据会保留。</p>
      <ol role="log" aria-live="polite"><li v-for="(event, index) in syncEvents" :key="index">{{ syncProgressText(event) }}</li></ol>
      <button type="button" class="text-button" :disabled="busy" @click="syncingName = ''; syncEvents = []">关闭</button>
    </section>
    <fieldset :disabled="loading || busy" style="border: 0; padding: 0; margin: 0; min-width: 0">
    <template v-if="!loading && page === 'dashboard'">
      <div class="metrics"><section v-for="metric in metrics" :key="metric.title" class="panel metric"><h2>{{ metric.title }}</h2><strong>{{ metric.value.toLocaleString('zh-CN') }}</strong></section></div>
      <section class="panel"><h2>对标账号表现</h2><div class="table-wrap"><table><thead><tr><th>UP 主</th><th>粉丝</th><th>本地收录数</th><th>累计播放</th></tr></thead><tbody><tr v-for="creator in benchmarkCreators" :key="creator.uid"><td>{{ creator.name }}</td><td>{{ creator.followers.toLocaleString('zh-CN') }}</td><td>{{ benchmarkVideos.filter(video => video.uid === creator.uid).length }}</td><td>{{ benchmarkVideos.filter(video => video.uid === creator.uid).reduce((sum, video) => sum + video.views, 0).toLocaleString('zh-CN') }}</td></tr></tbody></table></div></section>
    </template>
    <section v-else-if="!loading && page === 'accounts'" class="panel">
      <div class="section-heading"><h2>对标 UP 主列表</h2></div>
      <form class="toolbar" @submit.prevent="importCreator"><label>UP 主主页链接<input v-model="creatorLink" placeholder="https://space.bilibili.com/数字UID"></label><button class="primary-button" type="submit">导入 UP 主</button><span>从 B 站读取账号资料</span></form>
      <form class="toolbar" @submit.prevent="createCategory"><label>新增分类<input v-model="categoryName" placeholder="输入分类名称"></label><button class="secondary-button" type="submit">创建分类</button></form>
      <div class="category-list"><span>分类管理</span><span v-for="category in benchmarkCategories" :key="category.id" class="category-chip">{{ category.name }} <button type="button" :aria-label="`编辑${category.name}`" @click="openCategoryEdit(category.id, category.name)">编辑</button><button type="button" :aria-label="`删除${category.name}`" @click="deletingCategory = category.id">删除</button></span></div>
      <div class="filters"><label>添加人<select v-model="creatorFilter"><option value="">全部用户</option><option value="mine">我添加的</option><option v-for="adder in adders" :key="adder.id" :value="adder.id">{{ adder.name }}</option></select></label><label>分类<select v-model="categoryFilter"><option value="">全部分类</option><option v-for="category in benchmarkCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label></div>
      <div class="table-wrap"><table><thead><tr><th>UP 主</th><th>UID</th><th>分类</th><th>粉丝</th><th>B站投稿数</th><th>B站获赞数</th><th>本地收录数</th><th>添加人</th><th>添加时间</th><th>操作</th></tr></thead><tbody><tr v-for="creator in filteredCreators" :key="creator.uid"><td class="creator-name"><div class="creator-heading"><span class="avatar"><img v-if="creator.avatar_url && failedAvatars[creator.id] !== creator.avatar_url" :src="creator.avatar_url" :alt="`${creator.name}的头像`" referrerpolicy="no-referrer" @error="failedAvatars[creator.id] = creator.avatar_url"><template v-else>{{ Array.from(creator.name)[0] }}</template></span><a :href="`https://space.bilibili.com/${creator.uid}`" target="_blank" rel="noopener noreferrer">{{ creator.name }}</a></div><p class="profile-text">{{ creator.signature || '暂无签名' }}</p><p class="profile-text official">{{ creator.official_title || (creator.official_type >= 0 || creator.official_role > 0 ? 'B站认证' : '暂无认证') }}<span v-if="creator.official_description"> · {{ creator.official_description }}</span></p></td><td>{{ creator.uid }}</td><td>{{ creator.categoryIds.map(id => benchmarkCategories.find(category => category.id === id)?.name).filter(Boolean).join('、') || '—' }}</td><td>{{ creator.followers.toLocaleString('zh-CN') }}</td><td>{{ creator.archive_count.toLocaleString('zh-CN') }}</td><td>{{ creator.total_likes.toLocaleString('zh-CN') }}</td><td>{{ benchmarkVideos.filter(video => video.uid === creator.uid).length }}</td><td>{{ creatorName(creator) }}</td><td>{{ new Date(creator.createdAt).toLocaleString('zh-CN') }}</td><td class="row-actions"><RouterLink class="action-link" :to="{ path: '/benchmark/videos', query: { up: creator.uid } }">查看视频</RouterLink><button class="text-button" type="button" @click="openSync(creator.uid)">视频同步配置</button><button class="text-button" type="button" @click="openCreatorEdit(creator.uid, creator.name, creator.categoryIds)">编辑</button><button class="text-button" type="button" @click="deletingCreator = creator.uid">删除</button></td></tr></tbody></table><p v-if="!filteredCreators.length" class="empty-state">没有符合筛选条件的对标 UP 主。</p></div>
    </section>
    <section v-else-if="!loading" class="panel">
      <div class="filters"><label>UP 主<select v-model="selectedUid"><option value="">全部 UP 主</option><option v-for="creator in benchmarkCreators" :key="creator.uid" :value="creator.uid">{{ creator.name }}</option></select></label><label>搜索视频<input v-model="search" type="search" placeholder="搜索标题或 BV 号"></label></div>
      <form class="toolbar" @submit.prevent="importVideo"><label>BV 号<input v-model="videoBvid" placeholder="选择 UP 主后输入 BV 号"></label><button class="primary-button" type="submit">导入视频</button></form>
      <h2>对标视频 · {{ filteredVideos.length }}</h2>
      <div v-if="filteredVideos.length" class="table-wrap"><table><thead><tr><th>视频</th><th>UP 主</th><th>核心统计</th><th>发布时间</th><th>操作</th></tr></thead><tbody><tr v-for="video in filteredVideos" :key="video.id"><td><div class="video-cell"><span class="video-cover"><img v-if="video.cover_url && !failedImages[video.cover_url]" :src="video.cover_url" :alt="video.title" referrerpolicy="no-referrer" @error="failedImages[video.cover_url] = true"><span v-else>暂无封面</span><small>{{ formatDuration(video.duration) }}</small></span><div class="video-info"><strong>{{ video.title }}</strong><span>{{ video.bvid }} · {{ video.category }}</span></div></div></td><td>{{ creatorNames.get(video.uid) }}</td><td><div class="core-stats"><span>播放 {{ video.views.toLocaleString('zh-CN') }} · 点赞 {{ video.likes.toLocaleString('zh-CN') }}</span><span>收藏 {{ video.favorite.toLocaleString('zh-CN') }} · 投币 {{ video.coin.toLocaleString('zh-CN') }}</span><span>弹幕 {{ video.danmaku.toLocaleString('zh-CN') }} · 评论 {{ video.reply.toLocaleString('zh-CN') }} · 分享 {{ video.share.toLocaleString('zh-CN') }}</span></div></td><td>{{ new Date(video.publishedAt).toLocaleString('zh-CN') }}</td><td><button class="text-button more-button" type="button" :aria-label="`${video.title}的更多操作`" :aria-expanded="menuVideo?.id === video.id" aria-controls="benchmark-video-menu" @click.stop="toggleVideoMenu(video, $event)">⋯</button></td></tr></tbody></table></div>
      <p v-else class="empty-state" role="status">没有找到匹配的视频，请调整 UP 主或搜索关键词。</p>
    </section>
    <div v-if="syncUid !== null" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="sync-title">
        <header class="dialog-heading"><div><h2 id="sync-title">视频同步配置</h2><p>{{ creatorNames.get(syncUid) }}</p></div><button class="text-button" type="button" @click="syncUid = null">关闭</button></header>
        <form @submit.prevent="syncCreator">
          <label>本次同步数量<input v-model.number="syncLimit" type="number" min="1" max="1000" step="1" required :disabled="busy"></label>
          <p>默认 5 条，可输入 1–1000 的整数。仅同步最新视频，不更新账号资料。实际数量以可获取的视频为准，无视频时同步 0 条。</p>
          <p v-if="error" class="form-error" role="alert">{{ error }}</p>
          <footer class="dialog-actions"><button class="secondary-button" type="button" @click="syncUid = null">取消</button><button class="primary-button" type="submit" :disabled="busy">开始同步</button></footer>
        </form>
      </section>
    </div>
    <div v-if="selectedVideo" class="modal-backdrop"><section class="dialog video-dialog" role="dialog" aria-modal="true" aria-labelledby="benchmark-video-title"><header class="dialog-heading"><div><h2 id="benchmark-video-title">{{ selectedVideo.title }}</h2><p>{{ selectedVideo.bvid }} · {{ selectedVideo.category }}</p></div><button class="text-button" type="button" @click="selectedVideo = null">关闭</button></header>
      <div class="profile-cover"><img v-if="selectedVideo.cover_url && !failedImages[selectedVideo.cover_url]" :src="selectedVideo.cover_url" :alt="selectedVideo.title" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.cover_url] = true"><span v-else>暂无封面</span></div>
      <p>时长 {{ formatDuration(selectedVideo.duration) }} · {{ new Date(selectedVideo.publishedAt).toLocaleString('zh-CN') }}</p>
      <p class="owner-line"><img v-if="selectedVideo.owner_avatar_url && !failedImages[selectedVideo.owner_avatar_url]" :src="selectedVideo.owner_avatar_url" alt="作者头像" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.owner_avatar_url] = true"><span v-else class="avatar">{{ Array.from(selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) || '?')[0] }}</span>作者 {{ selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) }}（{{ selectedVideo.owner_uid || selectedVideo.uid }}）</p>
      <h3>视频简介</h3><p class="video-description">{{ selectedVideo.description || '暂无简介' }}</p>
      <h3>全部统计</h3><dl class="stats-grid"><template v-for="(value, key) in videoStatistics(selectedVideo)" :key="key"><dt>{{ statLabels[key] || key }} <small>{{ key }}</small></dt><dd>{{ displayStat(value) }}</dd></template></dl>
      <details><summary>原始统计与作者快照</summary><pre>{{ JSON.stringify({ stat: selectedVideo.stat, owner: selectedVideo.owner }, null, 2) }}</pre></details>
    </section></div>
    <div v-if="editingCreator !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="creator-edit-title"><header class="dialog-heading"><h2 id="creator-edit-title">编辑对标 UP 主</h2><button class="text-button" type="button" @click="closeDialogs">关闭</button></header><form @submit.prevent="saveCreator"><label>显示名称<input v-model="creatorDraft.name"></label><fieldset><legend>分类，可多选</legend><label v-for="category in benchmarkCategories" :key="category.id" class="check-option"><input v-model="creatorDraft.categoryIds" type="checkbox" :value="category.id">{{ category.name }}</label></fieldset><p v-if="error" class="form-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="submit">保存</button></footer></form></section></div>
    <div v-if="editingCategory !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="category-edit-title"><header class="dialog-heading"><h2 id="category-edit-title">重命名分类</h2><button class="text-button" type="button" @click="closeDialogs">关闭</button></header><form @submit.prevent="saveCategory"><label>分类名称<input v-model="categoryDraft"></label><p v-if="error" class="form-error" role="alert">{{ error }}</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="submit">保存</button></footer></form></section></div>
    <div v-if="deletingCreator !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true"><h2>删除对标 UP 主</h2><p>确认删除 {{ creatorNames.get(deletingCreator) }} 及其关联视频？</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="button" @click="mutate(() => deleteBenchmarkCreator(deletingCreator!), 'UP 主及关联视频已删除。')">确认删除</button></footer></section></div>
    <div v-if="deletingCategory !== null" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true"><h2>删除分类</h2><p>删除分类只会解除账号关联，不会删除对标 UP 主和视频。</p><footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="button" @click="mutate(() => deleteBenchmarkCategory(deletingCategory!), '分类及其关联已删除。')">确认删除</button></footer></section></div>
    </fieldset>
    <div id="benchmark-video-menu" ref="videoMenu" popover="manual" class="video-menu" @click="closeVideoMenu">
      <button v-if="menuVideo" class="text-button" type="button" :disabled="busy || loading" @click="selectedVideo = menuVideo">视频详情</button>
    </div>
  </div>
</template>

<style scoped>
.benchmark-page { max-width: 1560px; margin: 0 auto; }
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
.demo-badge { padding: 5px 9px; border-radius: 5px; color: #c57893; background: #fff0f5; font-size: 10px; }
.panel { min-width: 0; padding: 23px 24px; border: 1px solid #eceef3; border-radius: 11px; background: white; }
.metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 18px; margin-bottom: 24px; }
.metric strong { display: block; margin-top: 16px; color: #d65e84; font-size: 28px; font-weight: 650; }
.table-wrap { overflow-x: auto; margin-top: 18px; }
table { width: 100%; border-collapse: collapse; text-align: left; white-space: nowrap; }
th { padding: 12px 13px; color: #949ba9; background: #f8f9fb; font-size: 11px; font-weight: 400; }
td { padding: 14px 13px; border-bottom: 1px solid #f0f1f5; color: #737b8b; font-size: 12px; }
tbody tr:last-child td { border-bottom: 0; }
.creator-heading { display: flex; align-items: center; gap: 10px; }
.avatar { display: grid; flex: none; width: 38px; height: 38px; place-items: center; border-radius: 10px; color: #9d6d82; background: #f8e4ec; font-size: 16px; }
.avatar img { width: 100%; height: 100%; border-radius: inherit; object-fit: cover; }
.profile-text { min-width: 180px; max-width: 300px; margin-top: 8px; color: #858c9a; font-size: 11px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.official { margin-top: 4px; color: #c57893; }
.creator-name a, .action-link, .text-button { color: #d65e84; text-decoration: none; }
.row-actions { display: flex; align-items: center; gap: 12px; }
.text-button { border: 0; padding: 4px 0; background: transparent; font: inherit; cursor: pointer; }
.more-button { min-width: 32px; padding: 6px 9px; border-radius: 5px; background: #fff0f5; font-size: 22px; line-height: 1; }
.video-menu { position: fixed; inset: auto; margin: 0; min-width: 140px; max-width: calc(100vw - 16px); max-height: calc(100dvh - 16px); overflow: auto; padding: 6px; border: 1px solid #eceef3; border-radius: 8px; background: white; box-shadow: 0 8px 24px #26253224; }
.video-menu:popover-open { display: grid; gap: 4px; }
.video-menu button { padding: 6px 9px; border-radius: 5px; background: #fff0f5; text-align: left; font-size: 12px; }
.video-menu button:disabled, .more-button:disabled { opacity: .5; cursor: not-allowed; }
.action-link { display: inline-block; border-radius: 5px; padding: 7px 10px; background: #fff0f5; }
.filters, .toolbar { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 14px; margin: 14px 0; }
.filters label, .toolbar label, .dialog label { display: flex; flex-direction: column; gap: 7px; color: #888f9e; font-size: 11px; }
.filters select, .filters input, .toolbar input, .dialog input:not([type=checkbox]) { box-sizing: border-box; min-height: 37px; width: 250px; max-width: 100%; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: #555b69; background: white; font: inherit; }
.toolbar span { padding-bottom: 10px; color: #999fac; font-size: 10px; }
.primary-button, .secondary-button { min-height: 36px; border: 0; border-radius: 6px; padding: 0 13px; cursor: pointer; font: inherit; font-size: 11px; }
.primary-button { color: white; background: #e77d9d; }.secondary-button { color: #717989; background: #f4f5f8; }
.category-list { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 18px 0; color: #888f9e; font-size: 11px; }
.category-chip { padding: 6px 8px; border-radius: 5px; color: #777f8e; background: #f5f6f9; }
.category-chip button { margin-left: 8px; border: 0; padding: 0; color: #ce6686; background: transparent; cursor: pointer; font: inherit; }
.video-info strong { color: #4d5260; font-weight: 550; }.video-info span { display: block; margin-top: 6px; color: #a6acb8; font-size: 10px; }
.empty-state { padding: 42px 12px; color: #9296a2; text-align: center; }
.notice, .storage-error { margin-bottom: 14px; padding: 10px 13px; border-radius: 7px; font-size: 11px; }.notice { color: #56886c; background: #f5fbf7; }.storage-error { color: #a94455; background: #fff5f5; }
.modal-backdrop { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; padding: 16px; background: #26253270; }
.dialog { box-sizing: border-box; width: min(100%, 430px); max-height: calc(100dvh - 32px); overflow: auto; padding: 22px; border: 1px solid #f0edf1; border-radius: 12px; background: white; box-shadow: 0 20px 60px #17151e24; }
.dialog-heading, .dialog-actions { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 18px; }
.dialog-actions { justify-content: flex-end; margin: 20px 0 0; }.dialog fieldset { display: flex; flex-wrap: wrap; gap: 12px; margin: 16px 0 0; padding: 12px; border: 1px solid #eceef3; border-radius: 7px; }.dialog legend { color: #888f9e; font-size: 11px; }.dialog .check-option { flex-direction: row; align-items: center; }.dialog p { margin-top: 14px; color: #717989; font-size: 12px; line-height: 1.6; }.form-error { color: #d45f76 !important; }
@media (max-width: 900px) { .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) { .panel { padding: 18px 14px; }.metrics { gap: 12px; }.metric strong { font-size: 23px; }.page-heading { align-items: flex-start; flex-direction: column; }.filters { flex-direction: column; align-items: stretch; }.filters select, .filters input, .toolbar input { width: 100%; }.toolbar { align-items: stretch; flex-direction: column; }.toolbar span { padding: 0; } }
</style>

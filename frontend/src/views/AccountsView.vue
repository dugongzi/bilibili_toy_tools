<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { RouterLink } from 'vue-router'
import { creatorCategories, creators, videos, loading, loadError, refreshWorkData, loadWorkData, errorMessage, importWorkCreator, createWorkCreatorManually, refreshWorkCreator, renameWorkCreator, deleteWorkCreator, syncWorkLatestVideos } from '../utils/demo'
import { parseCreatorUid } from '../utils/benchmark'
import { createSyncToast, watchToast } from '../utils/toast'

const busy = ref(false)
let syncErrorReported = false
let syncController: AbortController | undefined
onBeforeUnmount(() => syncController?.abort())
const failedAvatars = ref<Record<string, string>>({})
async function operate(action: () => Promise<void>, reportError = true) {
  if (busy.value || loading.value) return
  busy.value = true
  syncErrorReported = false
  error.value = ''
  try {
    await action()
    closeDialogs()
    await loadWorkData()
  } catch (cause) {
    if (reportError || !syncErrorReported) error.value = errorMessage(cause)
  } finally { busy.value = false }
}

const showImport = ref(false)
const form = reactive({ link: '', manual: false, name: '', avatar: '' })
const error = ref('')
const notice = ref('')
watchToast(notice, 'success', {clear: true})
watchToast(error, 'error')
const editingUid = ref<string | null>(null)
const deletingUid = ref<string | null>(null)
const editName = ref('')
const editToyUrl = ref('')
const editCategoryIds = ref<string[]>([])
const categoryFilter = ref('')
const filteredCreators = computed(() => creators.value.filter(creator => !categoryFilter.value || creator.categoryIds.includes(categoryFilter.value)))
const selectedIds = ref<string[]>([])
const batchLimit = ref(1)
const batchRunning = ref(false)
const batchStatus = ref('')
const batchResults = ref<{ id: string; name: string; message: string; failed: boolean }[]>([])
const allVisibleSelected = computed(() => filteredCreators.value.length > 0 && filteredCreators.value.every(row => selectedIds.value.includes(row.id)))
function toggleVisible() {
  const visible = new Set(filteredCreators.value.map(row => row.id))
  selectedIds.value = allVisibleSelected.value
    ? selectedIds.value.filter(id => !visible.has(id))
    : [...new Set([...selectedIds.value, ...visible])]
}
async function syncSelected() {
  if (busy.value || loading.value) return
  const targets = creators.value.filter(row => selectedIds.value.includes(row.id))
  if (!targets.length) return
  if (!Number.isInteger(batchLimit.value) || batchLimit.value < 1 || batchLimit.value > 1000) {
    error.value = '请输入 1–1000 之间的整数。'
    return
  }
  const limit = batchLimit.value
  const controller = new AbortController()
  syncController = controller
  busy.value = true
  batchRunning.value = true
  batchResults.value = []
  error.value = ''
  try {
    for (const [index, creator] of targets.entries()) {
      if (controller.signal.aborted) break
      batchStatus.value = `正在同步 ${index + 1} / ${targets.length} · ${creator.name}`
      const toast = createSyncToast(creator.name)
      let skipped = 0
      try {
        const count = await syncWorkLatestVideos(creator, limit, event => {
          if (event.stage === 'detail_failed') skipped++
          toast.progress(event)
        }, controller.signal)
        toast.finish(count)
        batchResults.value.push({id: creator.id, name: creator.name, message: `已同步 ${count} 条，跳过 ${skipped} 条`, failed: skipped > 0})
      } catch (cause) {
        toast.fail(cause)
        batchResults.value.push({id: creator.id, name: creator.name, message: errorMessage(cause), failed: true})
      }
    }
    const failed = batchResults.value.filter(row => row.failed)
    selectedIds.value = failed.map(row => row.id)
    batchStatus.value = controller.signal.aborted ? '批量同步已停止，请刷新确认服务端结果。' : `同步完成，共处理 ${batchResults.value.length} 个账号，${failed.length} 个账号需要核对。`
    await loadWorkData()
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false; batchRunning.value = false; syncController = undefined }
}
const selectedCreator = computed(() => creators.value.find(creator => creator.uid === deletingUid.value))
const videoCounts = computed(() => new Map(creators.value.map((creator) => [creator.uid, videos.value.filter((video) => video.uid === creator.uid).length])))

function openImport() {
  form.link = ''
  form.manual = false
  form.name = ''
  form.avatar = ''
  error.value = ''
  showImport.value = true
}

async function importCreator() {
  let uid: string
  try { uid = parseCreatorUid(form.link) } catch (cause) {
    error.value = errorMessage(cause)
    return
  }
  await operate(async () => {
    if (form.manual) {
      if (!form.name.trim()) throw new Error('请填写 UP 主昵称。')
      await createWorkCreatorManually(uid, form.name.trim(), form.avatar.trim())
    } else await importWorkCreator(uid)
    notice.value = `UID ${uid} 已导入，重复导入会返回已有账号。`
  })
}

function closeDialogs() {
  syncUid.value = null
  showImport.value = false
  editingUid.value = null
  deletingUid.value = null
  error.value = ''
}

onMounted(() => { void refreshWorkData() })

function openEdit(uid: string, name: string) {
  editingUid.value = uid
  editName.value = name
  const creator = creators.value.find(item => item.uid === uid)
  editToyUrl.value = creator?.toyUrl ?? ''
  editCategoryIds.value = [...(creator?.categoryIds ?? [])]
  error.value = ''
}

async function saveName() {
  const name = editName.value.trim()
  if (!name) {
    error.value = '请输入显示名称。'
    return
  }
  const creator = creators.value.find(item => item.uid === editingUid.value)
  if (!creator) return
  await operate(async () => {
    await renameWorkCreator(creator, name, editCategoryIds.value, editToyUrl.value)
    notice.value = '账号信息和 Toy 入口已保存。'
  })
}

async function deleteCreator() {
  const creator = selectedCreator.value
  if (!creator) return
  await operate(async () => {
    await deleteWorkCreator(creator)
    notice.value = 'UP 主及其关联视频、任务已删除。'
  })
}

const syncUid = ref<string | null>(null)
const syncLimit = ref(1)
function openSync(uid: string) {
  syncUid.value = uid
  syncLimit.value = 1
  error.value = ''
}
async function syncCreator() {
  const creator = creators.value.find(item => item.uid === syncUid.value)
  if (!creator || !Number.isInteger(syncLimit.value) || syncLimit.value < 1 || syncLimit.value > 1000) {
    error.value = '请输入 1–1000 之间的整数。'
    return
  }
  const name = creator.name
  const limit = syncLimit.value
  await operate(async () => {
    const syncToast = createSyncToast(name)
    notice.value = ''
    const controller = new AbortController()
    syncController = controller
    try {
      syncUid.value = null
      const count = await syncWorkLatestVideos(creator, limit, syncToast.progress, controller.signal)
      if (controller.signal.aborted) throw new Error('同步已中止')
      syncToast.finish(count)
    } catch (cause) {
      syncErrorReported = true
      syncToast.fail(cause)
      throw cause
    } finally { syncController = undefined }
  }, false)
}
</script>

<template>
  <main class="accounts-page">
    <header class="page-heading">
      <div><h1>账号管理</h1><p>管理当前账号的 UP 主与最新视频</p></div>
      <button class="primary-button" type="button" :disabled="loading || busy" @click="openImport">＋ 导入 UP 主</button>
    </header>
    <p v-if="loading || (busy && !syncController)" role="status">{{ busy ? '正在处理，请稍候…' : '正在加载…' }}</p>
    <div v-if="loadError" class="storage-error" role="alert">{{ loadError }} <button :disabled="loading || busy" @click="closeDialogs(); refreshWorkData()">刷新数据</button></div>
    <fieldset :disabled="loading || busy" style="border: 0; padding: 0; margin: 0">
    <label class="category-filter">账号分类 <select v-model="categoryFilter"><option value="">全部分类</option><option v-if="categoryFilter && !creatorCategories.some(item => item.id === categoryFilter)" :value="categoryFilter">原筛选分类已删除</option><option v-for="category in creatorCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
    <section class="batch-panel" aria-label="批量同步视频">
      <label class="batch-select"><input type="checkbox" :checked="allVisibleSelected" :indeterminate="!allVisibleSelected && filteredCreators.some(row => selectedIds.includes(row.id))" @change="toggleVisible">全选当前列表</label>
      <span>已选 {{ creators.filter(row => selectedIds.includes(row.id)).length }} 个账号</span>
      <button class="secondary-button" type="button" :disabled="!selectedIds.length" @click="selectedIds = []">清空选择</button>
      <label class="batch-count">每个账号最近 <input v-model.number="batchLimit" type="number" min="1" max="1000" step="1" aria-label="每个账号同步的视频数量"> 个视频</label>
      <button class="primary-button" type="button" :disabled="!selectedIds.length || busy || loading" @click="syncSelected">{{ batchRunning ? '正在批量同步…' : '一键同步选中账号' }}</button>
      <p v-if="batchStatus" class="batch-status" role="status">{{ batchStatus }}</p>
      <ul v-if="batchResults.length" class="batch-results"><li v-for="result in batchResults" :key="result.id" :class="{ failed: result.failed }"><strong>{{ result.name }}</strong> · {{ result.message }}</li></ul>
    </section>
    <section class="account-grid" aria-label="UP 主列表">
      <article v-for="creator in filteredCreators" :key="creator.uid" class="account-card">
        <div class="card-heading">
          <input v-model="selectedIds" type="checkbox" :value="creator.id" :aria-label="`选择账号 ${creator.name}`">
          <span class="avatar" :style="{ background: creator.color }"><img v-if="creator.avatar_url && failedAvatars[creator.id] !== creator.avatar_url" :src="creator.avatar_url" :alt="`${creator.name}的头像`" referrerpolicy="no-referrer" @error="failedAvatars[creator.id] = creator.avatar_url"><template v-else>{{ creator.initials }}</template></span>
          <div class="creator-name"><h2>{{ creator.name }}</h2><p>{{ creator.uid.startsWith('demo-') ? 'UID 待解析' : `UID ${creator.uid}` }}</p></div>

        </div>
        <p class="profile-text"><span v-for="id in creator.categoryIds" :key="id" class="category-tag">{{ creatorCategories.find(category => category.id === id)?.name }}</span><span v-if="!creator.categoryIds.length">暂无账号分类</span></p>
        <p class="profile-text">{{ creator.signature || '暂无签名' }}</p>
        <p class="profile-text official">{{ creator.official_title || (creator.official_type >= 0 || creator.official_role > 0 ? 'B站认证' : '暂无认证') }}<span v-if="creator.official_description"> · {{ creator.official_description }}</span></p>
        <p class="profile-text" :title="creator.toyUrl">{{ creator.toyUrl ? 'Toy 入口已配置' : '未配置 Toy 入口，请编辑账号' }}</p>
        <div class="stats">
          <div><strong>{{ creator.followers.toLocaleString('zh-CN') }}</strong><span>粉丝数</span></div>
          <div><strong>{{ creator.archive_count.toLocaleString('zh-CN') }}</strong><span>B站投稿数</span></div>
          <div><strong>{{ creator.total_likes.toLocaleString('zh-CN') }}</strong><span>B站获赞数</span></div>
          <div><strong>{{ videoCounts.get(creator.uid) ?? 0 }}</strong><span>本地收录数</span></div>
        </div>
        <p class="sync-time"><span class="sync-dot"></span>资料同步 {{ creator.profile_synced_at ? new Date(creator.profile_synced_at).toLocaleString('zh-CN') : '暂无记录' }} · 视频拉取 {{ creator.videos_synced_at ? new Date(creator.videos_synced_at).toLocaleString('zh-CN') : '暂无记录' }}</p>
        <div class="card-actions">
          <RouterLink class="text-button" :to="`/videos?up=${creator.uid}`">查看视频 <span>↗</span></RouterLink>
          <button class="text-button sync-button" type="button" @click="openSync(creator.uid)">视频同步配置</button>
          <button class="text-button sync-button" type="button" @click="operate(async () => { await refreshWorkCreator(creator); notice = '账号完整资料已刷新。' })">刷新资料</button>
          <button class="text-button sync-button" type="button" @click="openEdit(creator.uid, creator.name)">编辑</button>
          <button class="text-button" type="button" @click="deletingUid = creator.uid">删除</button>
        </div>
      </article>
      <p v-if="!loading && !loadError && creators.length > 0 && !filteredCreators.length" class="profile-text">没有符合分类筛选的账号。</p>
      <div v-if="!loading && !loadError && creators.length === 0" class="empty-state"><span class="empty-icon">♙</span><h2>还没有导入 UP 主</h2><p>导入一个账号后，即可在这里查看同步信息。</p><button class="text-button" type="button" @click="openImport">导入 UP 主</button></div>
    </section>
    <div v-if="syncUid !== null" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="sync-title">
        <header class="dialog-heading"><div><h2 id="sync-title">视频同步配置</h2><p>{{ creators.find(item => item.uid === syncUid)?.name }}</p></div><button class="close-button" type="button" aria-label="关闭视频同步配置" @click="syncUid = null">×</button></header>
        <form @submit.prevent="syncCreator">
          <label for="sync-limit">本次同步数量</label>
          <input id="sync-limit" v-model.number="syncLimit" type="number" min="1" max="1000" step="1" required :disabled="busy">
          <p class="demo-hint">默认 1 条，可输入 1–1000 的整数。详情失败会跳过并记录，成功的视频继续保存。完整账号资料请使用“刷新资料”。</p>

          <footer class="dialog-actions"><button class="secondary-button" type="button" @click="syncUid = null">取消</button><button class="primary-button" type="submit" :disabled="busy">开始同步</button></footer>
        </form>
      </section>
    </div>
    <div v-if="showImport" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="dialog-title">
        <header class="dialog-heading"><div><h2 id="dialog-title">导入 UP 主</h2><p>粘贴 UP 主链接，导入账号数据。</p></div><button class="close-button" type="button" aria-label="关闭" @click="showImport = false">×</button></header>
        <form @submit.prevent="importCreator">
          <label for="creator-link">UP 主链接</label>
          <input id="creator-link" v-model="form.link" type="text" autocomplete="off" placeholder="https://space.bilibili.com/数字UID">
          <label><input v-model="form.manual" type="checkbox">手动创建（自动获取失败时使用）</label>
          <template v-if="form.manual">
            <label for="manual-name">UP 主昵称</label>
            <input id="manual-name" v-model="form.name" required maxlength="200">
            <label for="manual-avatar">头像地址（可选）</label>
            <input id="manual-avatar" v-model="form.avatar" type="url" maxlength="2048">
          </template>

          <p class="demo-hint">支持 UID 或 UP 主主页链接。自动获取失败可勾选手动创建，后续可单独刷新完整资料。</p>
          <footer class="dialog-actions"><button class="secondary-button" type="button" @click="showImport = false">取消</button><button class="primary-button" type="submit">确认导入</button></footer>
        </form>
      </section>
    </div>
    <div v-if="editingUid !== null" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="edit-title">
        <button v-if="error" type="button" @click="closeDialogs(); refreshWorkData()">刷新数据并重新编辑</button>
        <header class="dialog-heading"><h2 id="edit-title">编辑账号</h2><button class="close-button" type="button" aria-label="关闭" @click="closeDialogs">×</button></header>
        <form @submit.prevent="saveName">
          <label for="creator-name">显示名称</label>
          <input id="creator-name" v-model="editName" type="text" autocomplete="off">
          <label for="creator-toy-url">Toy 入口地址</label>
          <input id="creator-toy-url" v-model.trim="editToyUrl" type="url" maxlength="2048" placeholder="https://…" autocomplete="off">
          <p class="demo-hint">填写该 UP 主发布的 Toy 地址，无需添加 entry 参数。留空时无法复制视频链接，其他作者也不会推荐此账号的资源。</p>
          <fieldset class="category-options" aria-label="账号分类，可多选">
            <legend>账号分类，可多选</legend>
            <label v-for="category in creatorCategories" :key="category.id" class="category-option"><input v-model="editCategoryIds" type="checkbox" :value="category.id">{{ category.name }}</label>
            <p v-if="!creatorCategories.length" class="demo-hint">暂无账号分类，请先在分类管理页创建。</p>
          </fieldset>
          <p class="demo-hint">分类在独立的分类管理页维护。</p>

          <footer class="dialog-actions"><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="submit">确认</button></footer>
        </form>
      </section>
    </div>
    <div v-if="selectedCreator" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="delete-title" aria-describedby="delete-description">
        <header class="dialog-heading"><h2 id="delete-title">删除 UP 主</h2><button class="close-button" type="button" aria-label="关闭" @click="closeDialogs">×</button></header>
        <p id="delete-description" class="delete-description">确认删除 {{ selectedCreator.name }}？其关联的 {{ videoCounts.get(selectedCreator.uid) ?? 0 }} 条视频也将被删除。</p>

        <footer class="dialog-actions"><button v-if="error" class="secondary-button" type="button" @click="closeDialogs(); refreshWorkData()">刷新数据</button><button class="secondary-button" type="button" @click="closeDialogs">取消</button><button class="primary-button" type="button" @click="deleteCreator">确认删除</button></footer>
      </section>
    </div>
    </fieldset>
  </main>
</template>

<style scoped>
.accounts-page { max-width: 1560px; margin: 0 auto; }
.category-filter { display: block; margin-bottom: 18px; font-size: 12px; color: #858c9a; }
select { padding: 8px; border: 1px solid #e8eaf0; border-radius: 6px; background: white; color: #555b69; font: inherit; }
.category-tag { display: inline-block; margin: 0 6px 4px 0; padding: 4px 7px; border-radius: 4px; color: #5898ac; background: #f0fbff; }
.sync-progress { margin: 0 0 17px; align-items: flex-start; overflow-wrap: anywhere; }
.sync-progress ol { margin: 10px 0 0; padding-left: 20px; line-height: 1.8; }
.sync-progress p { margin-top: 6px; }
.sync-progress button { font: inherit; }
.sync-progress button:disabled { opacity: .5; cursor: not-allowed; }
h1, h2, p { margin: 0; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 18px; margin-bottom: 24px; }
h1 { color: #383d4b; font-size: 24px; font-weight: 650; letter-spacing: -.5px; }
.page-heading p { margin-top: 7px; color: #969ba7; font-size: 12px; }
button, input { font: inherit; }
.primary-button, .secondary-button { min-height: 36px; border: 0; border-radius: 7px; padding: 0 15px; cursor: pointer; font-size: 11px; }
.primary-button { color: white; background: #7dcee7; box-shadow: 0 4px 10px #7dcee726; }
.primary-button:hover { background: #6cc0db; }
.secondary-button { color: #717989; background: #f4f5f8; }
.account-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
.account-card { min-width: 0; padding: 21px; border: 1px solid #eceef3; border-radius: 11px; background: #fff; }
.card-heading { display: flex; align-items: center; gap: 12px; min-width: 0; }
.avatar { display: grid; flex: none; width: 46px; height: 46px; place-items: center; border-radius: 13px; color: #6d919d; font-size: 19px; font-weight: 600; }
.avatar img { width: 100%; height: 100%; border-radius: inherit; object-fit: cover; }
.profile-text { margin-top: 12px; color: #858c9a; font-size: 11px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.official { margin-top: 5px; color: #78b3c5; }
.creator-name { min-width: 0; }
.creator-name h2 { overflow: hidden; color: #444957; font-size: 13px; font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
.creator-name p { margin-top: 5px; color: #a2a8b4; font-size: 10px; }
.demo-badge { flex: none; margin-left: auto; padding: 4px 7px; border-radius: 5px; color: #78b3c5; background: #f0fbff; font-size: 9px; }
.stats { display: grid; grid-template-columns: 1fr 1fr; gap: 16px 0; margin-top: 21px; padding: 15px 0; border-top: 1px solid #f1f2f5; border-bottom: 1px solid #f1f2f5; }
.stats div { display: flex; flex-direction: column; gap: 5px; }
.stats div:nth-child(even) { padding-left: 20px; border-left: 1px solid #f0f1f5; }
.stats strong { color: #424756; font-size: 17px; font-weight: 600; }
.stats span, .sync-time { color: #9ba1ae; font-size: 10px; }
.sync-time { display: flex; align-items: center; gap: 7px; margin-top: 15px; }
.sync-time time { margin-left: auto; color: #777f8e; }
.sync-dot { width: 6px; height: 6px; border-radius: 50%; background: #8bceb1; }
.card-actions { display: flex; flex-wrap: wrap; gap: 8px 12px; justify-content: space-between; align-items: center; margin-top: 16px; padding-top: 13px; border-top: 1px solid #f1f2f5; }
.text-button { border: 0; padding: 4px 0; color: #78c6df; background: transparent; text-decoration: none; font-size: 10px; cursor: pointer; }
.sync-button { color: #858c9a; }
.notice { display: flex; align-items: center; justify-content: space-between; margin: -7px 0 17px; padding: 10px 13px; border: 1px solid #e5f2eb; border-radius: 7px; color: #56886c; background: #f5fbf7; font-size: 11px; }
.storage-error { margin: 0 0 17px; padding: 10px 13px; border: 1px solid #c9e7f1; border-radius: 7px; color: #4491a9; background: #fff5f5; font-size: 11px; }
.delete-description { color: #717989; font-size: 12px; line-height: 1.6; overflow-wrap: anywhere; }
.notice button, .close-button { border: 0; color: #8c93a0; background: transparent; cursor: pointer; font-size: 18px; line-height: 1; }
.empty-state { grid-column: 1 / -1; display: flex; min-height: 300px; align-items: center; flex-direction: column; justify-content: center; border: 1px solid #eceef3; border-radius: 11px; background: white; text-align: center; }
.empty-icon { margin-bottom: 12px; color: #a5c9d5; font-size: 30px; }
.empty-state h2 { color: #747e8f; font-size: 14px; font-weight: 500; }
.empty-state p { margin: 8px 0 14px; color: #aab0bc; font-size: 11px; }
.modal-backdrop { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; padding: 20px; background: #26253270; }
.dialog { width: min(100%, 420px); padding: 23px; border: 1px solid #edf0f1; border-radius: 12px; background: white; box-shadow: 0 20px 60px #17151e24; }
.dialog-heading { display: flex; justify-content: space-between; gap: 12px; margin-bottom: 22px; }
.dialog-heading h2 { color: #3e4351; font-size: 16px; font-weight: 600; }
.dialog-heading p { margin-top: 6px; color: #9ca2ae; font-size: 10px; }
.dialog form { display: flex; flex-direction: column; }
.dialog label { margin: 13px 0 7px; color: #555b69; font-size: 11px; }
.dialog input { width: 100%; box-sizing: border-box; min-height: 39px; padding: 0 11px; border: 1px solid #e8eaf0; border-radius: 6px; outline: none; color: #4b5060; font-size: 11px; }
.dialog input:focus { border-color: #9ad5e7; box-shadow: 0 0 0 3px #eef9fc; }
.dialog input::placeholder { color: #b6bbc5; }
.dialog .category-options { min-width: 0; max-height: 180px; overflow-y: auto; margin: 16px 0 0; padding: 8px; border: 1px solid #e8eaf0; border-radius: 6px; }
.category-options legend { padding: 0 4px; color: #555b69; font-size: 11px; }
.dialog .category-option { display: flex; align-items: flex-start; gap: 8px; margin: 0; padding: 8px; line-height: 1.6; overflow-wrap: anywhere; cursor: pointer; }
.dialog .category-option input { flex: none; width: 14px; height: 14px; min-height: 0; margin: 2px 0 0; padding: 0; accent-color: #7dcee7; }
.form-error { margin-top: 10px; color: #5fb8d4; font-size: 10px; }
.demo-hint { margin-top: 13px; color: #a4aab6; font-size: 10px; line-height: 1.6; }
.dialog-actions { display: flex; justify-content: flex-end; gap: 9px; margin-top: 23px; }
@media (max-width: 980px) { .account-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 600px) { .page-heading { align-items: flex-start; } h1 { font-size: 22px; } .account-grid { grid-template-columns: 1fr; gap: 12px; } .account-card { padding: 18px; } }
.batch-panel {display:flex; align-items:center; flex-wrap:wrap; gap:14px; padding:18px; margin-bottom:22px; background:#e4f9ff; font-size:13px;}
.batch-select,.batch-count {display:flex; align-items:center; gap:8px;}
.batch-count {margin-left:auto; flex-wrap:wrap;}
.batch-count input {width:84px; padding:8px; border:var(--outline); border-radius:5px; background:white; color:var(--ink);}
.batch-status,.batch-results {flex-basis:100%; overflow-wrap:anywhere;}
.batch-status {font-weight:700;}
.batch-results {margin:0; padding-left:20px; max-height:240px; overflow:auto; line-height:1.9;}
.batch-results .failed {color:#963c26;}
.account-card:has(.card-heading>input:checked) {background:#fffde3; outline:2px solid #007ca9; outline-offset:3px;}
@media(max-width:700px) {.batch-count {margin-left:0; width:100%;} .batch-panel>.primary-button {width:100%;}}
</style>

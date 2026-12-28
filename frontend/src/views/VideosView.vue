<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { request, createResourceLink, createResourcePhrase, formatDuration, videoStatistics, displayStat, statLabels } from '../utils/api'
import { useRoute, useRouter } from 'vue-router'
import { videoCategories, creators, videos, loading, loadError, refreshWorkData, loadWorkData, errorMessage, previewWorkVideo, importWorkVideo, syncWorkLatestVideos, updateWorkVideo, replaceWorkTasks, deleteWorkVideo } from '../utils/demo'
import type { DemoVideo, ParsedDemoVideo, VideoTask } from '../utils/demo'
import BatchVideoImport from '../components/BatchVideoImport.vue'
import { createSyncToast, watchToast } from '../utils/toast'

interface MatrixGroup { id: string; name: string; version: number }
const matrixGroups = ref<MatrixGroup[]>([])
const checkedVideos = ref<string[]>([])
const matrixName = ref('')
const matrixSource = ref('')
const matrixSourceManuallyChosen = ref(false)
const returnToMatrixCreate = ref(false)
const matrixTarget = ref('')
const matrixFilter = ref('')
const matrixMode = ref(false)
const matrixDialog = ref<'groups' | 'create' | 'join' | 'manage' | null>(null)
const matrixError = ref('')
watchToast(matrixError, 'error')
const matrixAddIds = ref<string[]>([])
const matrixSearch = ref('')
const matrixCreatorFilter = ref('')
const matrixSelected = computed(() => videos.value.filter(v => checkedVideos.value.includes(v.id)))
const activeGroup = computed(() => matrixGroups.value.find(g => g.id === matrixTarget.value))
const groupMembers = computed(() => videos.value.filter(v => v.matrixGroupId === matrixTarget.value))
const selectedDuplicates = computed(() => {
  const counts = new Map<string, number>()
  for (const video of matrixSelected.value) counts.set(video.creatorId, (counts.get(video.creatorId) ?? 0) + 1)
  return new Set([...counts].filter(([, count]) => count > 1).map(([id]) => id))
})
const groupCandidates = computed(() => {
  const keyword = matrixSearch.value.trim().toLowerCase()
  return videos.value.filter(v => !v.matrixGroupId && !groupMembers.value.some(member => member.creatorId === v.creatorId) && (!keyword ||
    [v.title, v.bvid, creatorNames.value.get(v.uid) ?? '', v.uid].some(x => x.toLowerCase().includes(keyword))))
})
const createCandidates = computed(() => {
  const keyword = matrixSearch.value.trim().toLowerCase()
  const source = matrixSelected.value.find(v => v.id === matrixSource.value) ?? matrixSelected.value[0]
  const sourceTime = source ? Date.parse(source.publishedAt) : NaN
  return videos.value.filter(video => !video.matrixGroupId && !checkedVideos.value.includes(video.id)
    && !matrixSelected.value.some(item => item.creatorId === video.creatorId)
    && (!matrixCreatorFilter.value || video.creatorId === matrixCreatorFilter.value)
    && (!keyword || [video.title, video.bvid, authorName(video), video.uid].some(value => value.toLowerCase().includes(keyword))))
    .sort((a, b) => {
      const aTime = Date.parse(a.publishedAt), bTime = Date.parse(b.publishedAt)
      if (Number.isFinite(sourceTime) && Number.isFinite(aTime) && Number.isFinite(bTime)) {
        const distance = Math.abs(aTime - sourceTime) - Math.abs(bTime - sourceTime)
        if (distance) return distance
      }
      return a.title.localeCompare(b.title, 'zh-CN') || a.id.localeCompare(b.id)
    })
})
const createCandidateCreators = computed(() => creators.value.filter(creator =>
  !matrixSelected.value.some(video => video.creatorId === creator.id)
  && videos.value.some(video => video.creatorId === creator.id && !video.matrixGroupId)))
const createReady = computed(() => matrixSelected.value.length >= 2 && !selectedDuplicates.value.size
  && matrixSelected.value.every(video => !video.matrixGroupId) && !!matrixName.value.trim()
  && matrixSelected.value.some(video => video.id === matrixSource.value))
const selectedHasTasks = computed(() => matrixSelected.value.some(video => video.tasks.length > 0))
const createSourceVideo = computed(() => matrixSelected.value.find(video => video.id === matrixSource.value))
function updateDefaultTaskSource() {
  const selected = matrixSelected.value
  const current = selected.find(video => video.id === matrixSource.value)
  if (matrixSourceManuallyChosen.value && current) return
  matrixSourceManuallyChosen.value = false
  matrixSource.value = (selected.find(video => video.tasks.length > 0) ?? selected[0])?.id ?? ''
}
function chooseCreateCandidate(video: DemoVideo) {
  if (matrixSelected.value.some(item => item.creatorId === video.creatorId)) return
  checkedVideos.value = [...checkedVideos.value, video.id]
  updateDefaultTaskSource()
  if (matrixCreatorFilter.value === video.creatorId) matrixCreatorFilter.value = ''
  matrixError.value = ''
}
const addDuplicates = computed(() => {
  const counts = new Map<string, number>()
  for (const video of videos.value.filter(v => matrixAddIds.value.includes(v.id))) {
    counts.set(video.creatorId, (counts.get(video.creatorId) ?? 0) + 1)
  }
  return new Set([...counts].filter(([, count]) => count > 1).map(([id]) => id))
})
function authorName(video: DemoVideo) {
  return creatorNames.value.get(video.uid) ?? `UID ${video.uid}`
}
function candidateDate(video: DemoVideo) {
  const date = new Date(video.publishedAt)
  return Number.isNaN(date.getTime()) ? '发布时间未知' : date.toLocaleDateString('zh-CN')
}
function removeSelected(id: string) {
  checkedVideos.value = checkedVideos.value.filter(value => value !== id)
  updateDefaultTaskSource()
}
function openMatrix(dialog: 'groups' | 'create' | 'join' | 'manage', groupId = '') {
  matrixError.value = ''
  matrixDialog.value = dialog
  if (groupId) matrixTarget.value = groupId
  if (dialog === 'create') {
    matrixSearch.value = ''
    matrixCreatorFilter.value = ''
    matrixName.value = ''
    matrixSourceManuallyChosen.value = false
    updateDefaultTaskSource()
  }
  if (dialog === 'join') matrixTarget.value = groupId
  if (dialog === 'manage') { matrixSearch.value = ''; matrixAddIds.value = [] }
}
function enterMatrixMode() {
  if (selectedDuplicates.value.size) return
  matrixMode.value = true
  const selected = matrixSelected.value
  if (selected.length === 1 && selected[0]!.matrixGroupId) {
    openMatrix('manage', selected[0]!.matrixGroupId!)
  } else if (selected.length) {
    openMatrix('create')
  }
}
function exitMatrixMode() {
  matrixMode.value = false
  matrixFilter.value = ''
  matrixDialog.value = null
}
function editGroupTasks() {
  const video = groupMembers.value[0]
  if (!video) { matrixError.value = '该组暂无视频，请先添加视频。'; return }
  matrixDialog.value = null
  openEditor(video, 'tasks')
}
function configureCreateSource() {
  const video = matrixSelected.value.find(item => item.id === matrixSource.value) ?? matrixSelected.value[0]
  if (!video) return
  returnToMatrixCreate.value = true
  matrixDialog.value = null
  openEditor(video, 'tasks')
}
function closeEditor() {
  editingVideo.value = null
  if (returnToMatrixCreate.value) {
    returnToMatrixCreate.value = false
    matrixDialog.value = 'create'
  }
}
async function loadMatrix() {
  matrixGroups.value = await request<MatrixGroup[]>('/work/matrix-groups')
}
onMounted(() => { void loadMatrix().catch(cause => { error.value = errorMessage(cause) }) })
async function matrixAction(kind: 'create' | 'join' | 'leave' | 'delete', ids = checkedVideos.value) {
  const selected = videos.value.filter(v => ids.includes(v.id))
  const video_versions = Object.fromEntries(selected.map(v => [v.id, v.version]))
  const group = activeGroup.value
  matrixError.value = ''
  if (kind !== 'delete' && (!selected.length || selected.length !== ids.length)) { matrixError.value = '选择的视频已变化，请刷新后重试。'; return }
  if (kind === 'create' && (!matrixName.value.trim() || !selected.some(v => v.id === matrixSource.value))) {
    matrixError.value = '请填写组名并选择任务来源。'; return
  }
  if ((kind === 'join' || kind === 'delete' || kind === 'leave') && !group) { matrixError.value = '请选择视频组。'; return }
  if (kind === 'create' && selected.length < 2) { matrixError.value = '至少需要两位不同 UP 主的视频。'; return }
  if (kind === 'create' || kind === 'join') {
    if (selected.some(v => v.matrixGroupId)) { matrixError.value = '已加入其他组的视频请先退出原组。'; return }
    const authors = [...(kind === 'join' ? groupMembers.value : []), ...selected].map(v => v.creatorId)
    if (new Set(authors).size !== authors.length) { matrixError.value = '每位 UP 主在同一组内只能有一个视频。'; return }
  }
  if (kind === 'leave' && selected.some(v => v.matrixGroupId !== group!.id)) {
    matrixError.value = '所选视频不属于当前组，请刷新后重试。'; return
  }
  const confirmation = kind === 'delete'
    ? `确认解散“${group!.name}”？组内视频将恢复加入前的独立任务，旧 Skill 链接可能失效。`
    : kind === 'leave'
      ? `确认移出 ${selected.map(v => v.title).join('、')}？移出后恢复原独立任务，旧 Skill 链接可能失效。`
      : `确认让 ${selected.length} 个视频使用共享任务？原独立任务会保留，原 Skill 链接可能失效。`
  if (!window.confirm(confirmation)) return
  if (busy.value || batchBusy.value || loading.value) return
  busy.value = true
  try {
    if (kind === 'create') {
      const created = await request<MatrixGroup>('/work/matrix-groups', 'POST', {
        name: matrixName.value.trim(), source_video_id: matrixSource.value, video_versions })
      matrixTarget.value = created.id
    }
    if (kind === 'join') await request(`/work/matrix-groups/${group!.id}/members`, 'POST', {version: group!.version, video_versions})
    if (kind === 'leave') await request('/work/matrix-groups/leave', 'POST', {version: group!.version, video_versions})
    if (kind === 'delete') await request(`/work/matrix-groups/${group!.id}?version=${group!.version}`, 'DELETE')
    checkedVideos.value = []
    matrixAddIds.value = []
    await Promise.all([loadWorkData(), loadMatrix()])
    if (kind === 'delete') { if (matrixFilter.value === group!.id) matrixFilter.value = ''; matrixTarget.value = ''; matrixDialog.value = 'groups' }
    else matrixDialog.value = 'manage'
    notice.value = '视频组已更新。'
  } catch (cause) { matrixError.value = errorMessage(cause) }
  finally { busy.value = false }
}

interface BatchDraft { video: DemoVideo; tasks: VideoTask[]; original: string; status: string }
const batchTasksOpen = ref(false)
const batchDrafts = ref<BatchDraft[]>([])
const batchTaskError = ref('')
watchToast(batchTaskError, 'error')
const batchSaving = ref(false)

function invertVisibleSelection() {
  const visible = new Set(pagedVideos.value.map(v => v.id))
  const next = checkedVideos.value.filter(id => !visible.has(id))
  for (const video of pagedVideos.value) if (!checkedVideos.value.includes(video.id)) next.push(video.id)
  checkedVideos.value = next
}
function openBatchTasks() {
  const shared = new Map<string, VideoTask[]>()
  batchDrafts.value = matrixSelected.value.map(video => {
    const key = video.matrixGroupId || video.id
    if (!shared.has(key)) shared.set(key, copyTasks(video.tasks))
    const tasks = shared.get(key)!
    return {video, tasks, original: JSON.stringify(tasks), status: ''}
  })
  batchTaskError.value = ''
  batchTasksOpen.value = true
}
function addBatchTask(draft: BatchDraft, kind: VideoTask['kind']) {
  draft.tasks.push(kind === 'qwen-office'
    ? {kind, title: '千问办公', intro: '', skillName: '', skillDescription: '', instruction: ''}
    : {kind, title: '网盘资料', description: '', links: [{label: '下载地址', url: '', code: ''}]})
}
async function saveBatchTasks() {
  if (batchSaving.value) return
  const unique = new Map<string, BatchDraft>()
  for (const draft of batchDrafts.value) {
    if (JSON.stringify(draft.tasks) === draft.original) continue
    const key = draft.video.matrixGroupId || draft.video.id
    if (!unique.has(key)) unique.set(key, draft)
    for (const task of draft.tasks) {
      if (task.kind === 'qwen-office' && !task.instruction.trim()) { batchTaskError.value = `${draft.video.title}：请填写执行指引。`; return }
      if (task.kind === 'cloud-drive' && (!task.description.trim() || !task.links.length || task.links.some(l => !isHttpUrl(l.url.trim())))) {
        batchTaskError.value = `${draft.video.title}：请填写资料描述和有效的下载地址。`; return
      }
    }
  }
  if (!unique.size) { batchTaskError.value = '没有需要保存的修改。'; return }
  if ([...unique.values()].some(d => d.video.matrixGroupId) && !window.confirm('包含共享任务，修改将同步到对应组内所有视频。确认保存？')) return
  batchSaving.value = true
  batchTaskError.value = ''
  let saved = 0
  try {
    for (const [key, draft] of unique) {
      try {
        await replaceWorkTasks(draft.video, draft.tasks)
        saved++
        for (const item of batchDrafts.value.filter(d => (d.video.matrixGroupId || d.video.id) === key)) item.status = '已保存'
      } catch (cause) {
        for (const item of batchDrafts.value.filter(d => (d.video.matrixGroupId || d.video.id) === key)) item.status = errorMessage(cause)
      }
    }
    const failed = [...unique.keys()].filter(key => batchDrafts.value.find(d => (d.video.matrixGroupId || d.video.id) === key)?.status !== '已保存').length
    try {
      await Promise.all([loadWorkData(), loadMatrix()])
      for (const draft of batchDrafts.value) {
        const fresh = videos.value.find(v => v.id === draft.video.id)
        if (fresh && draft.status === '已保存') { draft.video = fresh; draft.original = JSON.stringify(draft.tasks) }
      }
    } catch { batchTaskError.value = '保存结果已保留，刷新列表失败，请关闭后手动刷新。'; return }
    batchTaskError.value = failed ? `已保存 ${saved} 项，${failed} 项失败，请查看对应视频的提示。` : ''
    if (!failed) { batchTasksOpen.value = false; notice.value = `已保存 ${saved} 项任务配置。` }
  } finally { batchSaving.value = false }
}
async function deleteSelectedVideos() {
  const selected = [...matrixSelected.value]
  if (!selected.length || !window.confirm(`确认删除选中的 ${selected.length} 个视频及其任务？此操作无法撤销。`)) return
  if (busy.value || batchBusy.value || loading.value) return
  busy.value = true
  const failed: string[] = []
  try {
    for (const video of selected) {
      try { await deleteWorkVideo(video); checkedVideos.value = checkedVideos.value.filter(id => id !== video.id) }
      catch (cause) { failed.push(`${video.bvid}：${errorMessage(cause)}`) }
    }
    try { await Promise.all([loadWorkData(), loadMatrix()]) }
    catch { error.value = '删除已处理，刷新列表失败，请手动刷新。'; return }
    if (failed.length) error.value = `已删除 ${selected.length - failed.length} 个，以下删除失败：${failed.join('；')}`
    else notice.value = `已删除 ${selected.length} 个视频。`
  } finally { busy.value = false }
}

const batchBusy = ref(false)

const failedImages = ref<Record<string, boolean>>({})
const busy = ref(false)
let syncErrorReported = false
let syncController: AbortController | undefined
onBeforeUnmount(() => syncController?.abort())
async function operate(action: () => Promise<void>, target = error, reportError = true) {
  if (busy.value || batchBusy.value || batchSaving.value || loading.value) return
  busy.value = true
  syncErrorReported = false
  target.value = ''
  try { await action() } catch (cause) { if (reportError || !syncErrorReported) target.value = errorMessage(cause) }
  finally { busy.value = false }
}
function refresh() {
  if (batchBusy.value) return
  editingVideo.value = null
  deletingVideo.value = null
  selectedVideo.value = null
  error.value = ''
  editorError.value = ''
  void refreshWorkData()
}

const route = useRoute()
const router = useRouter()
const selectedUid = ref(typeof route.query.up === 'string' ? route.query.up : '')
const search = ref('')
const searchDraft = ref('')
function clearSearch() {
  searchDraft.value = ''
  search.value = ''
}
const categoryFilter = ref('')
const sortBy = ref('published')
const selectedVideo = ref<DemoVideo | null>(null)
const showAdd = ref(false)
const importTab = ref<'single' | 'batch'>('single')
const error = ref('')
const videoInput = ref('')
const preview = ref<ParsedDemoVideo | null>(null)
const notice = ref('')
watchToast(notice, 'success', {clear: true})
watchToast(error, 'error')
const selectedCreator = computed(() => creators.value.find(creator => creator.uid === selectedUid.value))

function openAdd() {
  importTab.value = 'single'
  videoInput.value = ''
  preview.value = null
  error.value = ''
  showAdd.value = true
}

async function parseVideo() {
  preview.value = null
  const input = videoInput.value.trim()
  await operate(async () => {
    const result = await previewWorkVideo(input)
    if (videoInput.value.trim() === input) preview.value = result
  })
}

async function addVideo() {
  if (!preview.value) return
  const input = preview.value.video.bvid
  await operate(async () => {
    const imported = await importWorkVideo(input)
    await loadWorkData()
    selectedUid.value = videos.value.find(video => video.id === imported.id)?.uid ?? ''
    clearSearch()
    notice.value = '视频已导入并关联 UP 主，重复导入返回已有视频。'
    showAdd.value = false
  })
}

const showSync = ref(false)
const syncLimit = ref(5)
function openSync() {
  syncLimit.value = 5
  error.value = ''
  showSync.value = true
}
async function syncLatestVideos() {
  const creator = selectedCreator.value
  if (!creator || !Number.isInteger(syncLimit.value) || syncLimit.value < 1 || syncLimit.value > 1000) {
    error.value = '请输入 1–1000 之间的整数。'
    return
  }
  const limit = syncLimit.value
  await operate(async () => {
    const syncToast = createSyncToast(creator.name)
    notice.value = ''
    const controller = new AbortController()
    syncController = controller
    try {
      showSync.value = false
      const count = await syncWorkLatestVideos(creator, limit, syncToast.progress, controller.signal)
      if (controller.signal.aborted) throw new Error('同步已中止')
      syncToast.finish(count)
    } catch (cause) {
      syncErrorReported = true
      syncToast.fail(cause)
      throw cause
    } finally { syncController = undefined }
    await loadWorkData()
    clearSearch()
  }, error, false)
}

const editingVideo = ref<DemoVideo | null>(null)
const editorMode = ref<'tasks' | 'info'>('tasks')
const draftTasks = ref<VideoTask[]>([])
const draftInfo = ref({ title: '', category: '', categoryIds: [] as string[] })
const editorError = ref('')
watchToast(editorError, 'error')
const deletingVideo = ref<DemoVideo | null>(null)

function copyTasks(tasks: VideoTask[]): VideoTask[] {
  return tasks.map(task => task.kind === 'cloud-drive'
    ? { ...task, links: task.links.map(link => ({ ...link })) }
    : { ...task })
}

function openEditor(video: DemoVideo, mode: 'tasks' | 'info') {
  selectedVideo.value = null
  editingVideo.value = video
  editorMode.value = mode
  draftTasks.value = copyTasks(video.tasks)
  if (mode === 'tasks' && video.matrixGroupId) notice.value = '正在编辑共享任务，保存会同步修改组内全部视频。'
  draftInfo.value = { title: video.title, category: video.category, categoryIds: [...video.categoryIds] }
  editorError.value = ''
}

function addTask(kind: VideoTask['kind']) {
  if (kind === 'qwen-office') {
    draftTasks.value.push({ kind, title: '千问办公', intro: '', skillName: '', skillDescription: '', instruction: '' })
  } else {
    draftTasks.value.push({ kind, title: '网盘资料', description: '', links: [{ label: '下载地址', url: '', code: '' }] })
  }
}

function isHttpUrl(value: string) {
  try {
    const url = new URL(value)
    return ['http:', 'https:'].includes(url.protocol) && !!url.hostname && !url.username && !url.password
  } catch {
    return false
  }
}

async function saveEditor() {
  editorError.value = ''
  const video = videos.value.find(item => item.id === editingVideo.value?.id)
  if (!video) {
    editorError.value = '该视频已被删除，请关闭弹窗。'
    return
  }
  if (editorMode.value === 'info') {
    const title = draftInfo.value.title.trim()
    const category = draftInfo.value.category.trim()
    if (!title || !category) {
      editorError.value = '请填写视频标题和B站分区，内容不能只有空白。'
      return
    }
    await operate(async () => {
      await updateWorkVideo(editingVideo.value!, title, category, draftInfo.value.categoryIds)
      editingVideo.value = null
      await loadWorkData()
      notice.value = '视频基础信息已保存。'
    }, editorError)
    return
  } else {
    const tasks = copyTasks(draftTasks.value)
    for (const [index, task] of tasks.entries()) {
      if (task.kind === 'qwen-office') {
        task.instruction = task.instruction.trim()
        if (!task.title.trim()) task.title = '千问办公'
        if (!task.instruction) {
          editorError.value = `请填写第 ${index + 1} 个任务的执行指引，内容不能只有空白。`
          return
        }
      } else {
        task.description = task.description.trim()
        task.title = task.title.trim() || '网盘资料'
        if (!task.description || !task.links.length) {
          editorError.value = `第 ${index + 1} 个任务需要资料描述和至少一个下载地址。`
          return
        }
        for (const [linkIndex, link] of task.links.entries()) {
          link.label = link.label.trim() || '下载地址'
          link.url = link.url.trim()
          link.code = link.code.trim()
          if (!isHttpUrl(link.url)) {
            editorError.value = `第 ${index + 1} 个任务的第 ${linkIndex + 1} 个下载地址需要有效的 http/https URL。`
            return
          }
        }
      }
    }
    await operate(async () => {
      if (editingVideo.value!.matrixGroupId) {
        const count = videos.value.filter(v => v.matrixGroupId === editingVideo.value!.matrixGroupId).length
        if (!window.confirm(`将同步修改组内 ${count} 个视频的共享任务，确认保存？`)) return
      }
      await replaceWorkTasks(editingVideo.value!, tasks)
      await loadWorkData()
      await loadMatrix()
      if (returnToMatrixCreate.value) matrixSourceManuallyChosen.value = false
      updateDefaultTaskSource()
      closeEditor()
      notice.value = '任务配置已保存。'
    }, editorError)
  }
}

async function confirmDelete() {
  const video = deletingVideo.value
  if (!video) return
  await operate(async () => {
    await deleteWorkVideo(video)
    if (selectedVideo.value?.id === video.id) selectedVideo.value = null
    if (editingVideo.value?.id === video.id) editingVideo.value = null
    deletingVideo.value = null
    await loadWorkData()
    notice.value = '视频及其任务已删除。'
  })
}

function closeOnEscape(event: KeyboardEvent) {
  if (event.key !== 'Escape') return
  if (menuVideo.value) { closeVideoMenu(); return }
  if (busy.value || batchBusy.value || batchSaving.value) return
  if (batchTasksOpen.value) { batchTasksOpen.value = false; return }
  if (deletingVideo.value) deletingVideo.value = null
  else if (editingVideo.value) closeEditor()
  else if (selectedVideo.value) selectedVideo.value = null
  else if (matrixDialog.value) matrixDialog.value = null
  else showAdd.value = false
}

onMounted(() => { window.addEventListener('keydown', closeOnEscape); void refreshWorkData() })
onBeforeUnmount(() => window.removeEventListener('keydown', closeOnEscape))

watch(() => route.query.up, (up) => {
  selectedUid.value = typeof up === 'string' ? up : ''
})
watch(selectedUid, (uid) => {
  const query = { ...route.query }
  if (uid) query.up = uid
  else delete query.up
  if (query.up !== route.query.up) void router.replace({ query })
})

const filteredVideos = computed(() => {
  const keyword = search.value.trim().toLocaleLowerCase()
  return videos.value.filter((video) => {
    const matchesCreator = (!selectedUid.value || video.uid === selectedUid.value) && (!matrixMode.value || !matrixFilter.value || video.matrixGroupId === matrixFilter.value)
    const matchesSearch = !keyword || video.title.toLocaleLowerCase().includes(keyword) || video.bvid.toLocaleLowerCase().includes(keyword)
    return matchesCreator && matchesSearch && (!categoryFilter.value || video.categoryIds.includes(categoryFilter.value))
  }).sort((a, b) => {
    const comparison = sortBy.value === 'views' ? b.views - a.views
      : sortBy.value === 'title' ? a.title.localeCompare(b.title, 'zh-CN')
      : Date.parse(b.publishedAt) - Date.parse(a.publishedAt)
    return comparison || a.id.localeCompare(b.id)
  })
})
const videoPage = ref(1)
const videoPageSize = ref(20)
const videoPageCount = computed(() => Math.max(1, Math.ceil(filteredVideos.value.length / videoPageSize.value)))
const pagedVideos = computed(() => filteredVideos.value.slice((videoPage.value - 1) * videoPageSize.value, videoPage.value * videoPageSize.value))
watch([search, selectedUid, categoryFilter, sortBy, matrixFilter, matrixMode, videoPageSize], () => { videoPage.value = 1 })
watch(videoPageCount, count => { if (videoPage.value > count) videoPage.value = count })
const creatorNames = computed(() => new Map(creators.value.map((creator) => [creator.uid, creator.name])))
const menuVideo = ref<DemoVideo | null>(null)
const videoMenu = ref<HTMLDivElement | null>(null)
function closeVideoMenu() {
  videoMenu.value?.hidePopover()
  menuVideo.value = null
}
async function toggleVideoMenu(video: DemoVideo, event: MouseEvent) {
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
async function copyResourceLink(video: DemoVideo, phrase = false) {
  closeVideoMenu()
  notice.value = ''
  await operate(async () => {
    const text = phrase ? (await createResourcePhrase(video.id)).text : (await createResourceLink(video.id)).url
    let copied = false
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text)
        copied = true
      }
    } catch { /* 尝试兼容复制方式 */ }
    if (!copied) {
      const field = document.createElement('textarea')
      const focused = document.activeElement as HTMLElement | null
      field.value = text
      field.setAttribute('readonly', '')
      field.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0'
      document.body.appendChild(field)
      try {
        field.focus()
        field.select()
        copied = document.execCommand('copy')
      } catch { copied = false }
      finally { field.remove(); focused?.focus() }
    }
    if (!copied) throw new Error('复制失败，请检查浏览器剪贴板权限后重试。')
    notice.value = phrase ? '已复制完整口令文案，用户可到简介资源页粘贴解析。口令可转发，不代表访问者身份。' : '已复制资源页链接，领取时还需输入该视频的口令。'
  })
}
function closeMenuOutside(event: MouseEvent) {
  const target = event.target as Element
  if (!target.closest('[aria-controls="work-video-menu"]') && !videoMenu.value?.contains(target)) closeVideoMenu()
}
watch([filteredVideos, videoPage, search, selectedUid, sortBy, () => route.fullPath, busy, loading], closeVideoMenu)
onMounted(() => {
  window.addEventListener('click', closeMenuOutside)
  window.addEventListener('scroll', closeVideoMenu, true)
  window.addEventListener('resize', closeVideoMenu)
})
onBeforeUnmount(() => {
  window.removeEventListener('click', closeMenuOutside)
  window.removeEventListener('scroll', closeVideoMenu, true)
  window.removeEventListener('resize', closeVideoMenu)
})
</script>

<template>
  <main class="videos-page">
    <header class="page-heading"><div><h1>视频管理</h1><p>管理当前账号的视频，可按 UP 主或标题、BV 号筛选</p></div><button class="primary-button" type="button" :disabled="loading || busy || batchBusy" @click="openAdd">＋ 添加视频</button></header>
    <p v-if="loading || (busy && !syncController)" role="status">{{ busy ? '正在处理，请稍候…' : '正在加载…' }}</p>
    <p v-if="loadError" class="form-error" role="alert">{{ loadError }} <button :disabled="loading || busy" @click="refresh">刷新数据</button></p>
    <fieldset :disabled="loading || busy || batchBusy" style="border: 0; margin: 0; padding: 0">
    <section class="panel">
      <div class="filters">
        <label class="select-control"><span>UP 主</span><select v-model="selectedUid" aria-label="按 UP 主筛选"><option value="">全部 UP 主</option><option v-for="creator in creators" :key="creator.uid" :value="creator.uid">{{ creator.name }}（{{ creator.uid }}）</option></select></label>
        <label class="filter-search"><span>搜索视频</span><div class="search-control">
          <input v-model="searchDraft" type="text" placeholder="搜索标题或 BV 号" aria-label="搜索标题或 BV 号">
          <button v-if="searchDraft || search" type="button" aria-label="清除搜索" @click="clearSearch">×</button>
          <button type="button" class="submit-search" @click="search = searchDraft.trim()">搜索</button>
        </div></label>
        <label class="select-control"><span>视频分类</span><select v-model="categoryFilter"><option value="">全部分类</option><option v-if="categoryFilter && !videoCategories.some(item => item.id === categoryFilter)" :value="categoryFilter">原筛选分类已删除</option><option v-for="category in videoCategories" :key="category.id" :value="category.id">{{ category.name }}</option></select></label>
        <label class="select-control"><span>排序</span><select v-model="sortBy"><option value="published">发布时间从新到旧</option><option value="views">播放量从高到低</option><option value="title">标题</option></select></label>
        <div class="sync-control"><button class="secondary-button" type="button" :disabled="!selectedCreator" :title="selectedCreator ? '从 B 站读取最新视频' : '请先选择一位 UP 主'" @click="openSync">视频同步配置</button></div>
      </div>
      <div v-if="matrixMode" class="matrix-mode-row">
        <div><strong>视频组模式</strong><span>选择视频后，可在底部操作栏建组或加入已有组</span></div>
        <div class="matrix-bar-actions">
          <label>视频组 <select v-model="matrixFilter"><option value="">全部视频</option><option v-for="g in matrixGroups" :key="g.id" :value="g.id">{{ g.name }}</option></select></label><button type="button" class="secondary-button" @click="openMatrix('groups')">管理视频组</button>
        </div>
      </div>
      <div class="results-heading"><h2>视频列表</h2><span>共 <strong>{{ filteredVideos.length }}</strong> 个视频 · 第 {{ videoPage }} / {{ videoPageCount }} 页</span></div>
      <div v-if="filteredVideos.length" class="table-wrap">
        <table><thead><tr><th>{{ matrixMode ? '选择 / 视频组' : '选择' }}</th><th>视频</th><th>UP 主</th><th>分类</th><th>核心统计</th><th>发布</th><th>内容状态</th><th>任务类型</th><th>操作</th></tr></thead>
          <tbody><tr v-for="video in pagedVideos" :key="video.id"><td><input v-model="checkedVideos" type="checkbox" :value="video.id" :aria-label="'选择 ' + video.title"><button v-if="matrixMode && video.matrixGroupId" class="matrix-group-link" type="button" @click="openMatrix('manage', video.matrixGroupId)">{{ matrixGroups.find(g => g.id === video.matrixGroupId)?.name ?? '查看视频组' }}</button><span v-else-if="matrixMode">未分组</span></td><td class="video-cell"><div class="video-cell-inner"><span class="video-cover"><img v-if="video.cover_url && !failedImages[video.cover_url]" :src="video.cover_url" :alt="video.title" referrerpolicy="no-referrer" @error="failedImages[video.cover_url] = true"><span v-else>暂无封面</span><small>{{ formatDuration(video.duration) }}</small></span><div class="video-info"><strong>{{ video.title }}</strong><span>{{ video.bvid }}</span><span>数据同步 {{ video.metadata_synced_at ? new Date(video.metadata_synced_at).toLocaleString('zh-CN') : '暂无记录' }}</span></div></div></td><td>{{ creatorNames.get(video.uid) ?? `UID ${video.uid}` }}</td><td><span class="category-tag">{{ video.category }}</span><br v-if="video.categoryIds.length"><span v-for="id in video.categoryIds" :key="id" class="category-tag">{{ videoCategories.find(category => category.id === id)?.name }}</span><span v-if="!video.categoryIds.length">—</span></td><td><div class="core-stats"><span>播放 {{ video.views.toLocaleString('zh-CN') }}</span><span>点赞 {{ video.likes.toLocaleString('zh-CN') }} · 收藏 {{ video.favorite.toLocaleString('zh-CN') }}</span><span>投币 {{ video.coin.toLocaleString('zh-CN') }} · 分享 {{ video.share.toLocaleString('zh-CN') }}</span><span>弹幕 {{ video.danmaku.toLocaleString('zh-CN') }} · 评论 {{ video.reply.toLocaleString('zh-CN') }}</span></div></td><td>{{ new Date(video.publishedAt).toLocaleString('zh-CN') }}</td><td><span class="status-tag" :class="video.tasks.length ? 'ready' : 'pending'"><i></i>{{ video.tasks.length ? '已配置' : '待配置' }}</span></td><td><div class="task-tags"><span v-for="(task, taskIndex) in video.tasks" :key="taskIndex" class="task-tag">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</span><span v-if="!video.tasks.length">—</span></div></td><td><button class="view-button more-button" type="button" :aria-label="`${video.title}的更多操作`" :aria-expanded="menuVideo?.id === video.id" aria-controls="work-video-menu" @click.stop="toggleVideoMenu(video, $event)">⋯</button></td></tr></tbody>
        </table>
      </div>
      <nav v-if="filteredVideos.length" class="video-pagination" aria-label="视频列表分页">
        <label>每页 <select v-model.number="videoPageSize"><option :value="10">10 条</option><option :value="20">20 条</option><option :value="50">50 条</option></select></label>
        <button type="button" :disabled="videoPage <= 1" @click="videoPage--">上一页</button>
        <span>第 {{ videoPage }} / {{ videoPageCount }} 页</span>
        <button type="button" :disabled="videoPage >= videoPageCount" @click="videoPage++">下一页</button>
      </nav>
      <div v-else-if="!loading && !loadError" class="empty-state"><span class="empty-icon" aria-hidden="true">▷</span><h2>没有找到匹配的视频</h2><p>{{ search ? '试试其他标题关键词或 BV 号。' : '当前 UP 主还没有可展示的视频。' }}</p><button v-if="search" class="clear-button" type="button" @click="clearSearch">清除搜索条件</button></div>
    </section>
    </fieldset>
    <div id="work-video-menu" ref="videoMenu" popover="manual" class="video-menu" @click="closeVideoMenu">
      <template v-if="menuVideo">
        <button class="view-button" type="button" :disabled="busy || loading" @click="copyResourceLink(menuVideo)">复制链接</button>
        <button class="view-button" type="button" :disabled="busy || loading" @click="copyResourceLink(menuVideo, true)">复制口令文案</button>
        <button class="view-button" type="button" :disabled="busy || loading" @click="selectedVideo = menuVideo">视频详情与任务</button>
        <button class="view-button" type="button" :disabled="busy || loading" @click="openEditor(menuVideo, 'tasks')">{{ menuVideo.matrixGroupId ? '配置共享任务' : '配置任务' }}</button>
        <button class="view-button" type="button" :disabled="busy || loading" @click="openEditor(menuVideo, 'info')">编辑视频</button>
        <button class="danger-button" type="button" :disabled="busy || loading" @click="deletingVideo = menuVideo">删除</button>
      </template>
    </div>
    <div v-if="checkedVideos.length || matrixMode" class="bulk-toolbar" role="toolbar" aria-label="批量视频操作">
      <strong>已选 {{ checkedVideos.length }} 个视频</strong>
      <button type="button" :disabled="busy || loading" @click="invertVisibleSelection">反选当前页</button>
      <button type="button" :disabled="busy || loading || !checkedVideos.length" @click="openBatchTasks">批量配置任务</button>
      <button type="button" class="bulk-delete" :disabled="busy || loading || !checkedVideos.length" @click="deleteSelectedVideos">批量删除</button>
      <button v-if="!matrixMode && !selectedDuplicates.size" type="button" :disabled="busy || loading || !checkedVideos.length" @click="enterMatrixMode">开启视频组功能</button>
      <template v-if="matrixMode"><template v-if="!selectedDuplicates.size"><button type="button" :disabled="busy || loading || !checkedVideos.length" @click="openMatrix('create')">创建视频组</button><button type="button" :disabled="busy || loading || !checkedVideos.length" @click="openMatrix('join')">加入视频组</button></template><button type="button" :disabled="busy || loading" @click="exitMatrixMode">退出视频组模式</button></template>
      <button type="button" :disabled="busy || loading || !checkedVideos.length" @click="checkedVideos = []">清空选择</button>
    </div>
    <Teleport to="body">
      <fieldset class="admin-theme-overlay" :disabled="busy || loading" style="border: 0; padding: 0; margin: 0">
      <p v-if="busy && (showAdd || selectedVideo || editingVideo || deletingVideo)" role="status" style="position: fixed; z-index: 10001; top: 10px; left: 40%; background: white; padding: 12px">正在处理，请稍候…</p>


      <div v-if="batchTasksOpen" class="modal-overlay">
        <section class="task-modal batch-task-modal" role="dialog" aria-modal="true" aria-labelledby="batch-task-title">
          <header class="modal-heading"><div><span class="detail-eyebrow">批量操作</span><h2 id="batch-task-title">批量配置任务</h2><p>逐个修改视频的任务，保存时仅提交有变动的视频。</p></div><button type="button" class="close-button" :disabled="batchSaving" aria-label="关闭批量任务" @click="batchTasksOpen = false">×</button></header>

          <div class="batch-video-list">
            <article v-for="draft in batchDrafts" :key="draft.video.id" class="batch-video">
              <header><div><strong>{{ draft.video.title }}</strong><p>{{ authorName(draft.video) }} · {{ draft.video.bvid }}</p></div><span v-if="draft.video.matrixGroupId" class="task-tag">共享任务 · {{ matrixGroups.find(g => g.id === draft.video.matrixGroupId)?.name }}</span></header>
              <p v-if="draft.video.matrixGroupId" class="matrix-warning">同组视频共用任务，编辑此处会同步显示在选中的同组视频，保存后影响整组。</p>
              <p v-if="draft.status" class="batch-status" role="status">{{ draft.status }}</p>
              <p v-if="!draft.tasks.length" class="identity-note">暂无任务，可添加或保持为空。</p>
              <fieldset v-for="(task, taskIndex) in draft.tasks" :key="taskIndex" class="task-editor">
                <legend>任务 {{ taskIndex + 1 }} · {{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</legend>
                <label class="triple-option"><input v-model="task.skipTripleCheck" type="checkbox" role="switch" :disabled="batchSaving">跳过关注和三连检测</label>
                <button class="danger-button remove-task" type="button" :disabled="batchSaving" @click="draft.tasks.splice(taskIndex, 1)">删除此任务</button>
                <template v-if="task.kind === 'qwen-office'"><label>执行指引<textarea v-model="task.instruction" rows="4" :disabled="batchSaving"></textarea></label></template>
                <template v-else>
                  <label>资料描述<textarea v-model="task.description" rows="3" :disabled="batchSaving"></textarea></label>
                  <fieldset v-for="(link, linkIndex) in task.links" :key="linkIndex" class="link-editor">
                    <legend>下载地址 {{ linkIndex + 1 }}</legend>
                    <label>URL<input v-model="link.url" type="url" :disabled="batchSaving"></label>
                    <label>提取码（选填）<input v-model="link.code" :disabled="batchSaving"></label>
                    <button type="button" class="danger-button" :disabled="batchSaving" @click="task.links.splice(linkIndex, 1)">删除链接</button>
                  </fieldset>
                  <button type="button" class="secondary-button" :disabled="batchSaving" @click="task.links.push({label: '下载地址', url: '', code: ''})">添加下载地址</button>
                </template>
              </fieldset>
              <div class="task-add-actions"><button type="button" class="secondary-button" :disabled="batchSaving" @click="addBatchTask(draft, 'qwen-office')">添加千问办公 Skill</button><button type="button" class="secondary-button" :disabled="batchSaving" @click="addBatchTask(draft, 'cloud-drive')">添加网盘分享</button></div>
            </article>
          </div>
          <footer class="form-actions matrix-footer"><button type="button" class="secondary-button" :disabled="batchSaving" @click="batchTasksOpen = false">关闭</button><button type="button" class="primary-button" :disabled="batchSaving" @click="saveBatchTasks">{{ batchSaving ? '正在保存…' : '保存修改' }}</button></footer>
        </section>
      </div>
      <div v-if="matrixDialog" class="modal-overlay">
        <section class="task-modal matrix-dialog" :class="{ 'create-dialog': matrixDialog === 'create' }" role="dialog" aria-modal="true" aria-labelledby="matrix-dialog-title">
          <header class="modal-heading">
            <div><span class="detail-eyebrow">矩阵视频组</span><h2 id="matrix-dialog-title">{{ matrixDialog === 'groups' ? '管理视频组' : matrixDialog === 'create' ? '创建视频组' : matrixDialog === 'join' ? '加入已有组' : activeGroup?.name || '视频组' }}</h2>
              <p v-if="matrixDialog === 'manage'">每位 UP 主最多一个视频，组内任务统一维护。</p>
              <p v-else-if="matrixDialog === 'groups'">查看成员、管理共享任务或添加视频。</p>
              <p v-else>请确认已选择的视频及所属 UP 主。</p>
            </div>
            <button class="close-button" type="button" aria-label="关闭视频组弹窗" @click="matrixDialog = null">×</button>
          </header>


          <template v-if="matrixDialog === 'groups'">
            <p v-if="!matrixGroups.length" class="matrix-empty">还没有视频组。在列表中勾选不同 UP 主的视频后创建。</p>
            <div v-else class="matrix-list">
              <button v-for="group in matrixGroups" :key="group.id" type="button" class="matrix-list-item" @click="openMatrix('manage', group.id)">
                <span><strong>{{ group.name }}</strong><small>{{ videos.filter(v => v.matrixGroupId === group.id).length }} 个视频</small></span><span aria-hidden="true">查看 ›</span>
              </button>
            </div>
          </template>

          <template v-if="matrixDialog === 'create'">
            <div class="create-layout">
              <section class="create-selected" aria-labelledby="create-selected-title">
                <div class="create-section-title"><div><h3 id="create-selected-title">已选视频</h3><p>每位 UP 主选择一个视频</p></div><span>{{ matrixSelected.length }} 个</span></div>
                <p v-if="!matrixSelected.length" class="create-empty">还没有选中视频。请从右侧选择。</p>
                <div v-for="video in matrixSelected" :key="video.id" class="create-video selected" :class="{ conflict: selectedDuplicates.has(video.creatorId) || !!video.matrixGroupId }">
                  <div class="create-video-cover"><img v-if="video.cover_url && !failedImages[video.cover_url]" :src="video.cover_url" :alt="video.title" referrerpolicy="no-referrer" @error="failedImages[video.cover_url] = true"><span v-else>无封面</span></div>
                  <div class="create-video-info"><strong>{{ authorName(video) }}</strong><span>{{ video.title }}</span><small>{{ video.bvid }} · {{ video.tasks.length }} 项任务</small><small v-if="selectedDuplicates.has(video.creatorId) || video.matrixGroupId" class="create-conflict">{{ video.matrixGroupId ? '已加入视频组，请先退出' : '同一 UP 主只能选择一个' }}</small></div>
                  <button type="button" class="create-remove" :aria-label="'移除 ' + video.title" @click="removeSelected(video.id)">×</button>
                </div>
                <div class="create-config">
                  <label>视频组名称<input v-model.trim="matrixName" maxlength="200" placeholder="例如：第 12 期 AI 办公"></label>
                  <label>共享任务来源<select v-model="matrixSource" @change="matrixSourceManuallyChosen = true"><option value="">请选择来源视频</option><option v-for="video in matrixSelected" :key="video.id" :value="video.id">{{ authorName(video) }} · {{ video.title }}（{{ video.tasks.length }} 项任务）</option></select></label>
                  <p>整组使用来源视频的任务。各视频原有任务会保留，退出组后恢复。</p>
                  <section v-if="createSourceVideo" class="create-task-preview" aria-label="共享任务预览">
                    <div class="create-task-heading"><strong>任务内容预览</strong><span>{{ createSourceVideo.tasks.length }} 项</span><button type="button" class="matrix-back" @click="configureCreateSource">编辑来源任务</button></div>
                    <p v-if="!createSourceVideo.tasks.length" class="create-task-empty">该视频尚未配置任务。</p>
                    <article v-for="(task, index) in createSourceVideo.tasks" :key="task.id ?? index" class="create-task-item">
                      <div><strong>{{ index + 1 }}. {{ task.title }}</strong><span class="task-tag">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</span></div>
                      <template v-if="task.kind === 'qwen-office'"><small>执行指引</small><pre>{{ task.instruction || '未填写' }}</pre></template>
                      <template v-else><small>资料描述</small><pre>{{ task.description || '未填写' }}</pre><div v-for="(link, linkIndex) in task.links" :key="linkIndex" class="create-task-link"><span>{{ link.label || '下载地址' }}：{{ link.url }}</span><span>提取码：{{ link.code || '无' }}</span></div><p v-if="!task.links.length">未配置下载地址</p></template>
                    </article>
                  </section>
                  <div v-if="matrixSelected.length >= 2 && !selectedHasTasks" class="create-source-note">已选视频都没有配置任务。<button type="button" class="matrix-back" @click="configureCreateSource">先配置来源视频的任务</button>，也可以先创建空视频组。</div>
                  <p v-else-if="matrixSource && !matrixSelected.find(v => v.id === matrixSource)?.tasks.length" class="create-source-note">当前来源没有任务，整组创建后将暂时为空。</p>
                </div>
              </section>
              <section class="create-picker" aria-labelledby="create-picker-title">
                <div class="create-section-title"><div><h3 id="create-picker-title">添加其他账号的视频</h3><p>点击添加同一期视频</p></div><span>{{ createCandidates.length }} 个可查看</span></div>
                <div class="create-filters"><label><span class="visually-hidden">筛选 UP 主</span><select v-model="matrixCreatorFilter"><option value="">全部 UP 主</option><option v-for="creator in createCandidateCreators" :key="creator.id" :value="creator.id">{{ creator.name }}</option></select></label><label><span class="visually-hidden">搜索候选视频</span><input v-model.trim="matrixSearch" placeholder="搜索标题、BV 号或 UP 主"></label></div>
                <p class="create-sort-note">按与任务来源视频发布时间的接近程度排序</p>
                <div class="create-candidates">
                  <p v-if="!createCandidates.length" class="create-empty">没有找到可添加的视频。请更换筛选或先导入其他 UP 主的视频。</p>
                  <div v-for="video in createCandidates.slice(0, 100)" :key="video.id" class="create-video candidate">
                    <div class="create-video-cover"><img v-if="video.cover_url && !failedImages[video.cover_url]" :src="video.cover_url" :alt="video.title" referrerpolicy="no-referrer" loading="lazy" @error="failedImages[video.cover_url] = true"><span v-else>无封面</span></div>
                    <div class="create-video-info"><strong>{{ authorName(video) }}</strong><span>{{ video.title }}</span><small>{{ video.bvid }} · {{ candidateDate(video) }}</small></div>
                    <button type="button" class="create-add-button" @click="chooseCreateCandidate(video)">＋ 添加</button>
                  </div>
                  <p v-if="createCandidates.length > 100" class="create-sort-note">仅显示前 100 个结果，请选择 UP 主或搜索缩小范围。</p>
                </div>
              </section>
            </div>
            <footer class="form-actions matrix-footer create-footer"><span>{{ matrixSelected.length < 2 ? '至少选择两位不同 UP 主的视频' : '已选择 ' + matrixSelected.length + ' 个视频' }}</span><button type="button" class="secondary-button" @click="matrixDialog = null">取消</button><button type="button" class="primary-button" :disabled="!createReady" @click="matrixAction('create')">创建视频组</button></footer>
          </template>

          <template v-if="matrixDialog === 'join'">
            <div class="matrix-dialog-section">
              <div class="matrix-section-title"><h3>已选视频</h3><span>{{ matrixSelected.length }} 个</span></div>
              <p v-if="!matrixSelected.length" class="matrix-empty">请先在视频列表中勾选视频。</p>
              <div v-for="video in matrixSelected" :key="video.id" class="matrix-member" :class="{ conflict: selectedDuplicates.has(video.creatorId) || !!video.matrixGroupId }">
                <div><strong>{{ authorName(video) }}</strong><span>{{ video.title }}</span><small>{{ video.bvid }}<template v-if="selectedDuplicates.has(video.creatorId)"> · 同一 UP 主只能选择一个视频</template><template v-else-if="video.matrixGroupId"> · 已加入其他组，请先退出</template></small></div>
                <button type="button" @click="removeSelected(video.id)">移除</button>
              </div>
            </div>
            <div class="matrix-dialog-fields">
              <label>加入视频组<select v-model="matrixTarget"><option value="">请选择视频组</option><option v-for="group in matrixGroups" :key="group.id" :value="group.id">{{ group.name }}</option></select><small v-if="!matrixGroups.length">暂无视频组，请先创建。</small></label>
              <div v-if="activeGroup" class="matrix-existing"><strong>组内已有 {{ groupMembers.length }} 个视频</strong><span v-for="video in groupMembers" :key="video.id">{{ authorName(video) }} · {{ video.title }}</span></div>
            </div>
            <footer class="form-actions matrix-footer"><button type="button" class="secondary-button" @click="matrixDialog = null">取消</button><button type="button" class="primary-button" :disabled="!matrixSelected.length || selectedDuplicates.size > 0" @click="matrixAction('join')">确认加入</button></footer>
          </template>

          <template v-if="matrixDialog === 'manage' && activeGroup">
            <button type="button" class="matrix-back" @click="openMatrix('groups')">‹ 返回全部视频组</button>
            <div class="matrix-dialog-section">
              <div class="matrix-section-title"><h3>组内成员</h3><span>{{ groupMembers.length }} 个视频</span></div>
              <p v-if="!groupMembers.length" class="matrix-empty">组内暂无视频，可以在下方添加。</p>
              <div v-for="video in groupMembers" :key="video.id" class="matrix-member">
                <div><strong>{{ authorName(video) }}</strong><span>{{ video.title }}</span><small>{{ video.bvid }}</small></div>
                <button type="button" @click="matrixAction('leave', [video.id])">移出</button>
              </div>
            </div>
            <div class="matrix-shared">
              <div><strong>共享任务</strong><p>{{ groupMembers[0]?.tasks.length ?? 0 }} 项任务 · 修改后对组内 {{ groupMembers.length }} 个视频生效</p></div>
              <button class="secondary-button" type="button" :disabled="!groupMembers.length" @click="editGroupTasks">配置共享任务</button>
              <ul v-if="groupMembers[0]?.tasks.length"><li v-for="(task, i) in groupMembers[0].tasks" :key="i">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }} · {{ task.title }}</li></ul>
            </div>
            <details class="matrix-add">
              <summary>添加其他账号的视频</summary>
              <label>搜索视频或 UP 主<input v-model.trim="matrixSearch" placeholder="输入视频标题、BV 号或 UP 主"></label>
              <p v-if="!groupCandidates.length" class="matrix-empty">没有可添加的视频。</p>
              <div class="matrix-candidates"><label v-for="video in groupCandidates" :key="video.id" class="matrix-candidate">
                <input v-model="matrixAddIds" type="checkbox" :value="video.id">
                <span><strong>{{ authorName(video) }}</strong> · {{ video.title }}<small>{{ video.bvid }}<template v-if="addDuplicates.has(video.creatorId)"> · 同一 UP 主只能选择一个视频</template></small></span>
              </label></div>
              <button type="button" class="secondary-button" :disabled="!matrixAddIds.length || addDuplicates.size > 0" @click="matrixAction('join', matrixAddIds)">添加所选视频（{{ matrixAddIds.length }}）</button>
            </details>
            <footer class="matrix-manage-footer"><span>解散后，组内视频恢复原独立任务。</span><button type="button" class="danger-button" @click="matrixAction('delete')">解散视频组</button></footer>
          </template>
          <p v-if="matrixDialog === 'manage' && !activeGroup" class="matrix-empty">视频组不存在或已删除，请刷新页面。</p>
        </section>
      </div>
      <div v-if="showSync" class="modal-overlay">
        <section class="task-modal delete-modal" role="dialog" aria-modal="true" aria-labelledby="sync-title">
          <header class="modal-heading"><div><h2 id="sync-title">视频同步配置</h2><p>{{ selectedCreator?.name }}</p></div><button class="close-button" type="button" aria-label="关闭视频同步配置" @click="showSync = false">×</button></header>
          <form class="add-form" @submit.prevent="syncLatestVideos">
            <label>本次同步数量<input v-model.number="syncLimit" type="number" min="1" max="1000" step="1" required :disabled="busy"></label>
            <p class="identity-note">默认 5 条，可输入 1–1000 的整数。仅同步最新视频，不更新账号资料。实际数量以可获取的视频为准，无视频时同步 0 条。</p>

            <div class="form-actions"><button class="secondary-button" type="button" @click="showSync = false">取消</button><button class="primary-button" type="submit" :disabled="busy">开始同步</button></div>
          </form>
        </section>
      </div>
      <div v-if="showAdd" class="modal-overlay">
        <section class="task-modal" role="dialog" aria-modal="true" aria-labelledby="add-modal-title">
          <header class="modal-heading"><div><h2 id="add-modal-title">添加视频</h2><p>选择单个视频或批量导入，预览后确认保存。</p></div><button class="close-button" type="button" aria-label="关闭添加视频" :disabled="batchBusy" @click="showAdd = false">×</button></header>
          <nav class="import-tabs" aria-label="导入方式"><button type="button" :class="{ active: importTab === 'single' }" :disabled="batchBusy" @click="importTab = 'single'">单个视频</button><button type="button" :class="{ active: importTab === 'batch' }" :disabled="batchBusy" @click="importTab = 'batch'">批量 BV 导入</button></nav>
          <BatchVideoImport v-if="importTab === 'batch'" embedded :disabled="busy" @busy="batchBusy = $event" />
          <form v-else class="add-form" @submit.prevent="preview ? addVideo() : parseVideo()">
            <label>视频链接或 BV 号<input v-model="videoInput" autocomplete="off" placeholder="BV 号、bilibili.com/video 链接或 b23.tv 短链" @input="preview = null; error = ''"></label>
            <section v-if="preview" class="parse-preview" aria-label="视频资料预览">
              <h3>视频资料预览</h3>
              <div class="profile-cover"><img v-if="preview.video.cover_url && !failedImages[preview.video.cover_url]" :src="preview.video.cover_url" :alt="preview.video.title" referrerpolicy="no-referrer" @error="failedImages[preview.video.cover_url] = true"><span v-else>暂无封面</span></div>
              <p class="owner-line"><img v-if="preview.video.owner_avatar_url && !failedImages[preview.video.owner_avatar_url]" :src="preview.video.owner_avatar_url" alt="作者头像" referrerpolicy="no-referrer" @error="failedImages[preview.video.owner_avatar_url] = true"><span v-else class="avatar-fallback">{{ Array.from(preview.video.owner_name || preview.creator.name)[0] }}</span></p>
              <details><summary>原始作者与统计</summary><pre>{{ JSON.stringify({ owner: preview.video.owner, stat: preview.video.stat }, null, 2) }}</pre></details>
              <p>时长 {{ formatDuration(preview.video.duration) }} · 作者快照 {{ preview.video.owner_name || preview.creator.name }}（{{ preview.video.owner_uid || preview.creator.uid }}）</p>
              <p class="video-description">{{ preview.video.description || '暂无简介' }}</p>
              <dl class="stats-grid"><template v-for="(value, key) in videoStatistics(preview.video)" :key="key"><dt>{{ statLabels[key] || key }}</dt><dd>{{ displayStat(value) }}</dd></template></dl>
              <dl><dt>视频标题</dt><dd>{{ preview.video.title }}</dd><dt>BV 号</dt><dd>{{ preview.video.bvid }}</dd><dt>UP 主</dt><dd>{{ preview.creator.name }}</dd><dt>UID</dt><dd>{{ preview.creator.uid }}</dd><dt>B站分区 / 发布日期</dt><dd>{{ preview.video.category }} / {{ new Date(preview.video.publishedAt).toLocaleString('zh-CN') }}</dd><dt>播放</dt><dd>{{ preview.video.views }}</dd></dl>
              <p>{{ creators.some(creator => creator.uid === preview?.creator.uid) ? '将关联已有 UP 主。' : '确认后将自动导入这位 UP 主。' }}新视频任务默认为待配置。</p>
            </section>

            <div class="form-actions"><button type="button" class="secondary-button" @click="showAdd = false">取消</button><button type="submit" class="primary-button">{{ preview ? '确认导入' : '读取预览' }}</button></div>
          </form>
        </section>
      </div>
      <div v-if="selectedVideo" class="modal-overlay">
        <section class="task-modal detail-modal" role="dialog" aria-modal="true" aria-labelledby="task-modal-title">
          <header class="modal-heading">
            <div><span class="detail-eyebrow">视频详情 / 任务</span><h2 id="task-modal-title">{{ selectedVideo.title }}</h2><p class="detail-bvid">{{ selectedVideo.bvid }}</p></div>
            <button class="close-button" type="button" aria-label="关闭任务详情" @click="selectedVideo = null">×</button>
          </header>
          <section class="video-profile" aria-label="视频信息">
            <div class="detail-overview">
            <div class="profile-cover"><img v-if="selectedVideo.cover_url && !failedImages[selectedVideo.cover_url]" :src="selectedVideo.cover_url" :alt="selectedVideo.title" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.cover_url] = true"><span v-else>暂无封面</span></div>
            <div class="detail-summary">
            <p class="owner-line"><img v-if="selectedVideo.owner_avatar_url && !failedImages[selectedVideo.owner_avatar_url]" :src="selectedVideo.owner_avatar_url" alt="作者头像" referrerpolicy="no-referrer" @error="failedImages[selectedVideo.owner_avatar_url] = true"><span v-else class="avatar-fallback">{{ Array.from(selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) || '?')[0] }}</span>作者 {{ selectedVideo.owner_name || creatorNames.get(selectedVideo.uid) }}（{{ selectedVideo.owner_uid || selectedVideo.uid }}）</p>
            <p class="detail-meta">{{ selectedVideo.category }} <span>·</span> {{ formatDuration(selectedVideo.duration) }}</p>
            <p class="detail-meta">发布于 {{ new Date(selectedVideo.publishedAt).toLocaleString('zh-CN') }}</p>
            <p class="detail-categories"><span v-for="id in selectedVideo.categoryIds" :key="id" class="category-tag">{{ videoCategories.find(category => category.id === id)?.name }}</span><span v-if="!selectedVideo.categoryIds.length" class="detail-muted">未设置自定义分类</span></p>
            </div>
            </div>
            <div class="detail-intro"><h3>视频简介</h3><p class="video-description">{{ selectedVideo.description || '暂无简介' }}</p></div>
          </section>
          <section class="detail-tasks" aria-labelledby="detail-tasks-title">
          <div class="detail-section-heading"><div><h3 id="detail-tasks-title">{{ selectedVideo.matrixGroupId ? '共享任务' : '领取任务' }} <span class="detail-task-count">{{ selectedVideo.tasks.length }}</span></h3><p>{{ selectedVideo.matrixGroupId ? `视频组：${matrixGroups.find(g => g.id === selectedVideo?.matrixGroupId)?.name ?? '未知'} · 修改同步到组内所有视频` : '用户完成互动后可领取的内容' }}</p></div><button class="primary-button" type="button" @click="openEditor(selectedVideo, 'tasks')">{{ selectedVideo.matrixGroupId ? '配置共享任务' : '配置任务' }}</button></div>
          <p v-if="!selectedVideo.tasks.length" class="detail-empty">该视频暂未配置任务，点击上方按钮添加。</p>
          <article v-for="(task, index) in selectedVideo.tasks" :key="index" class="task-detail">
            <div class="detail-task-heading"><span class="detail-task-index">{{ String(index + 1).padStart(2, '0') }}</span><span class="task-tag">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</span></div>
            <h3 v-if="task.kind === 'qwen-office'">{{ task.title }}</h3>
            <template v-if="task.kind === 'qwen-office'">
              <h4>执行指引</h4>
              <pre>{{ task.instruction }}</pre>
            </template>
            <template v-else>
              <p>{{ task.description }}</p>
              <p class="demo-note">链接和提取码由数据提供者填写。</p>
              <div v-for="(link, linkIndex) in task.links" :key="linkIndex" class="drive-link">
                <a :href="link.url" target="_blank" rel="noopener noreferrer">{{ link.url }}</a>
                <span>提取码：{{ link.code || '无' }}</span>
              </div>
            </template>
          </article>
          </section>
          <details class="detail-statistics"><summary>查看全部统计与原始数据</summary><dl class="stats-grid"><template v-for="(value, key) in videoStatistics(selectedVideo)" :key="key"><dt>{{ statLabels[key] || key }} <small>{{ key }}</small></dt><dd>{{ displayStat(value) }}</dd></template></dl><details><summary>原始统计与作者快照</summary><pre>{{ JSON.stringify({ stat: selectedVideo.stat, owner: selectedVideo.owner }, null, 2) }}</pre></details></details>
          <footer class="detail-actions"><button class="secondary-button" type="button" @click="openEditor(selectedVideo, 'info')">编辑视频</button><button class="danger-button" type="button" @click="deletingVideo = selectedVideo">删除视频</button></footer>
        </section>
      </div>
      <div v-if="editingVideo" class="modal-overlay">
        <section class="task-modal editor-modal" role="dialog" aria-modal="true" aria-labelledby="editor-modal-title">
          <header class="modal-heading">
            <div><h2 id="editor-modal-title">{{ editorMode === 'tasks' ? '配置任务' : '编辑视频' }}</h2><p>{{ editingVideo.title }} · {{ editingVideo.bvid }}</p></div>
            <button class="close-button" type="button" aria-label="关闭编辑" @click="closeEditor">×</button>
          </header>
          <form class="add-form" novalidate @submit.prevent="saveEditor">
            <template v-if="editorMode === 'info'">
              <p class="identity-note">BV 号 {{ editingVideo.bvid }} · UP 主 {{ creatorNames.get(editingVideo.uid) ?? editingVideo.uid }}（{{ editingVideo.uid }}）</p>
              <label>视频标题<input v-model="draftInfo.title" required></label>
              <label>B站分区<input v-model="draftInfo.category" required></label>
              <fieldset class="category-options" aria-label="视频分类，可多选">
                <legend>视频分类，可多选</legend>
                <label v-for="category in videoCategories" :key="category.id" class="category-option"><input v-model="draftInfo.categoryIds" type="checkbox" :value="category.id">{{ category.name }}</label>
                <p v-if="!videoCategories.length" class="identity-note">暂无视频分类，请先在分类管理页创建。</p>
              </fieldset>
              <p class="identity-note">分类在独立的分类管理页维护。</p>
              <section class="parse-preview"><p>以下上游资料将保留，保存修改标题、B站分区与自定义分类。</p><p>时长 {{ formatDuration(editingVideo.duration) }} · 作者 {{ editingVideo.owner_name || creatorNames.get(editingVideo.uid) }}</p><p class="video-description">{{ editingVideo.description || '暂无简介' }}</p><details><summary>封面、作者及完整统计</summary><pre>{{ JSON.stringify({ cover_url: editingVideo.cover_url, owner: editingVideo.owner, stat: videoStatistics(editingVideo) }, null, 2) }}</pre></details></section>
            </template>
            <template v-else>
              <p v-if="editingVideo.matrixGroupId" class="matrix-warning">共享任务 · {{ matrixGroups.find(g => g.id === editingVideo?.matrixGroupId)?.name }}。保存会同步影响组内 {{ videos.filter(v => v.matrixGroupId === editingVideo?.matrixGroupId).length }} 个视频。</p>
              <p v-if="!draftTasks.length" class="identity-note">暂未配置任务。可添加任务，或保存为空以恢复待配置状态。</p>
              <fieldset v-for="(task, index) in draftTasks" :key="index" class="task-editor">
                <legend>任务 {{ index + 1 }} · {{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</legend>
                <label class="triple-option"><input v-model="task.skipTripleCheck" type="checkbox" role="switch">跳过关注和三连检测</label>
                <button class="danger-button remove-task" type="button" @click="draftTasks.splice(index, 1)">删除此任务</button>
                <template v-if="task.kind === 'qwen-office'">
                  <label>执行指引<textarea v-model="task.instruction" rows="5" required></textarea></label>
                </template>
                <template v-else>
                  <label>资料描述<textarea v-model="task.description" rows="3" required></textarea></label>
                  <fieldset v-for="(link, linkIndex) in task.links" :key="linkIndex" class="link-editor">
                    <legend>下载地址 {{ linkIndex + 1 }}</legend>
                    <label>URL<input v-model="link.url" type="url" placeholder="https://" required></label>
                    <label>提取码（选填）<input v-model="link.code"></label>
                    <button class="danger-button" type="button" @click="task.links.splice(linkIndex, 1)">删除链接</button>
                  </fieldset>
                  <button class="secondary-button" type="button" @click="task.links.push({ label: '下载地址', url: '', code: '' })">添加下载地址</button>
                </template>
              </fieldset>
              <div class="task-add-actions"><button class="secondary-button" type="button" @click="addTask('qwen-office')">添加千问办公 Skill</button><button class="secondary-button" type="button" @click="addTask('cloud-drive')">添加网盘分享</button></div>
            </template>
            <button v-if="editorError" type="button" @click="refresh">刷新数据并重新编辑</button>
            <div class="form-actions editor-actions"><button class="secondary-button" type="button" @click="closeEditor">取消</button><button class="primary-button" type="submit">保存</button></div>
          </form>
        </section>
      </div>
      <div v-if="deletingVideo" class="modal-overlay">
        <section class="task-modal delete-modal" role="dialog" aria-modal="true" aria-labelledby="delete-modal-title" aria-describedby="delete-modal-description">
          <header class="modal-heading"><h2 id="delete-modal-title">删除视频</h2><button class="close-button" type="button" aria-label="关闭删除确认" @click="deletingVideo = null">×</button></header>
          <p id="delete-modal-description" class="delete-description">确认删除“{{ deletingVideo.title }}”（{{ deletingVideo.bvid }}）及其任务？此操作无法撤销。</p>
          <button v-if="error" type="button" @click="refresh">刷新数据</button>
          <div class="form-actions"><button class="secondary-button" type="button" @click="deletingVideo = null">取消</button><button class="danger-button" type="button" @click="confirmDelete">确认删除</button></div>
        </section>
      </div>
      </fieldset>
    </Teleport>
  </main>
</template>

<style scoped>
.video-pagination { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 10px; padding-top: 16px; color: #52636c; font-size: 12px; }.video-pagination label { display: flex; align-items: center; gap: 6px; }.video-pagination select, .video-pagination button { min-height: 34px; padding: 5px 10px; border: 1px solid #171717; border-radius: 4px; background: #fff; color: #171717; font: inherit; }.video-pagination button { cursor: pointer; font-weight: 700; }.video-pagination button:hover:not(:disabled) { background: #e1f6ff; }.video-pagination button:disabled { opacity: .4; cursor: default; }
.matrix-dialog.create-dialog { width: min(100%, 1040px); }
.create-layout { display: grid; grid-template-columns: minmax(280px, .9fr) minmax(0, 1.1fr); gap: 14px; padding-top: 16px; }
.create-selected, .create-picker { min-width: 0; padding: 14px; border: 1px solid #bed0d6; border-radius: 5px; background: #fff; }
.create-selected { background: #f5fbfd; }
.create-section-title { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; margin-bottom: 12px; }
.create-section-title h3 { margin: 0; color: #171717; font-size: 14px; font-weight: 800; }.create-section-title p, .create-sort-note { margin: 4px 0 0; color: #607781; font-size: 11px; line-height: 1.5; }.create-section-title > span { flex: none; padding: 3px 7px; border: 1px solid #a9c8d3; border-radius: 4px; background: #e3f5fb; color: #315461; font-size: 11px; font-weight: 700; }
.create-video { display: flex; align-items: center; gap: 9px; min-width: 0; padding: 9px; border: 1px solid #d5e2e6; border-radius: 4px; background: #fff; }.create-video + .create-video { margin-top: 7px; }.create-video.conflict { border-color: #bf5656; background: #fff5f4; }
.create-video-cover { display: grid; flex: none; place-items: center; width: 82px; aspect-ratio: 16 / 9; overflow: hidden; border: 1px solid #91a5ad; border-radius: 3px; background: #edf6fa; color: #687b84; font-size: 10px; }.create-video-cover img { width: 100%; height: 100%; object-fit: cover; }
.create-video-info { display: grid; flex: 1; min-width: 0; gap: 3px; }.create-video-info strong { overflow: hidden; color: #174c60; font-size: 11px; text-overflow: ellipsis; white-space: nowrap; }.create-video-info > span { display: -webkit-box; overflow: hidden; color: #171717; font-size: 12px; font-weight: 650; line-height: 1.4; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }.create-video-info small { color: #6c8088; font-size: 10px; }.create-video-info .create-conflict { color: #aa2730; }
.create-remove, .create-add-button { flex: none; padding: 6px 8px; border: 1px solid #171717; border-radius: 4px; background: #fff; color: #171717; font: inherit; font-size: 11px; font-weight: 700; cursor: pointer; }.create-remove { width: 29px; height: 29px; padding: 0; font-size: 18px; }.create-add-button:hover { background: #e1f6ff; }.create-add-button:disabled { border-color: #ccd5d8; color: #8b9ba1; background: #f2f5f6; cursor: not-allowed; }
.create-config { display: grid; gap: 10px; margin-top: 16px; padding-top: 13px; border-top: 1px solid #cbdce2; }.create-config label { display: grid; gap: 6px; color: #344b55; font-size: 12px; font-weight: 700; }.create-config p { color: #607781; font-size: 11px; line-height: 1.6; }.create-config .create-source-note { color: #735b00; }
.create-task-preview { display: grid; gap: 8px; min-width: 0; padding: 11px; border: 1px solid #b9cdd5; border-radius: 5px; background: #fff; }.create-task-heading { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: #171717; font-size: 12px; }.create-task-heading > span { color: #657b84; font-size: 11px; }.create-task-heading button { margin-left: auto; }.create-task-item { display: grid; gap: 6px; min-width: 0; padding: 10px; border: 1px solid #dce7ea; border-radius: 4px; background: #f8fbfc; }.create-task-item > div:first-child { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; }.create-task-item strong { color: #171717; font-size: 12px; }.create-task-item small, .create-task-empty { color: #657b84; font-size: 11px; }.create-task-item pre { max-height: 180px; overflow: auto; margin: 0; padding: 8px; border-radius: 4px; background: #eef5f7; color: #344b55; font: inherit; font-size: 11px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }.create-task-link { display: grid; gap: 3px; color: #344b55; font-size: 11px; overflow-wrap: anywhere; }
.create-filters { display: grid; grid-template-columns: minmax(125px, .7fr) minmax(0, 1.3fr); gap: 8px; }.create-filters input, .create-filters select, .create-config input, .create-config select { width: 100%; }.create-sort-note { margin: 8px 0; }.create-candidates { max-height: min(46vh, 420px); overflow-y: auto; padding: 2px 3px 3px 0; }.create-empty { padding: 14px 10px; border: 1px dashed #b9cdd4; border-radius: 4px; color: #687d85; background: #fff; font-size: 12px; line-height: 1.6; }
.create-footer { align-items: center; flex-wrap: wrap; }.create-footer > span { margin-right: auto; color: #526c77; font-size: 11px; }.visually-hidden { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; }
@media (max-width: 700px) { .create-layout { grid-template-columns: minmax(0, 1fr); }.create-candidates { max-height: 250px; }.create-footer > span { width: 100%; }.create-filters { grid-template-columns: minmax(0, 1fr); } }
.matrix-mode-row { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; margin-top: 16px; padding: 12px 14px; border: 1px solid #c8dce3; border-radius: 6px; background: #f2faff; }.matrix-mode-row > div:first-child { display: grid; gap: 3px; }.matrix-mode-row strong { color: #171717; font-size: 13px; }.matrix-mode-row span { color: #607881; font-size: 11px; }
.bulk-toolbar { position: fixed; z-index: 800; left: 50%; bottom: 22px; transform: translateX(-50%); display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px; width: max-content; max-width: calc(100vw - 28px); padding: 10px 12px; border: 2px solid #171717; border-radius: 7px; background: #fff; box-shadow: 4px 4px #171717; }.bulk-toolbar strong { padding: 0 8px; color: #171717; font-size: 12px; }.bulk-toolbar button { padding: 7px 9px; border: 1px solid #171717; border-radius: 4px; background: #e1f6ff; color: #171717; font: inherit; font-size: 11px; font-weight: 700; cursor: pointer; }.bulk-toolbar button.bulk-delete { background: #fff0ed; color: #a32630; }.bulk-toolbar button:disabled { opacity: .5; cursor: default; }
.batch-task-modal { width: min(100%, 800px); }.batch-video-list { display: grid; gap: 14px; margin-top: 16px; }.batch-video { display: grid; gap: 10px; padding: 14px; border: 1px solid #b9cdd5; border-radius: 5px; background: #f8fcfd; }.batch-video > header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; }.batch-video > header strong { color: #171717; font-size: 13px; }.batch-video > header p, .batch-status { margin: 5px 0 0; color: #59717b; font-size: 11px; }.batch-video label { display: grid; gap: 5px; color: #40545d; font-size: 12px; }.batch-video textarea, .batch-video input:not([type=checkbox]) { width: 100%; min-width: 0; padding: 8px; border: 1px solid #91a5ad; border-radius: 4px; background: #fff; font: inherit; }.batch-video textarea { resize: vertical; }
@media (max-width: 600px) { .bulk-toolbar { bottom: 8px; width: calc(100% - 20px); gap: 5px; }.bulk-toolbar button { padding: 6px; }.matrix-mode-row, .matrix-mode-row .matrix-bar-actions { align-items: stretch; flex-direction: column; } }
.matrix-bar, .matrix-bulk, .matrix-bar-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
.matrix-bar { justify-content: space-between; margin: 16px 0 0; padding: 12px 14px; border: 2px solid #171717; border-radius: 6px; background: #e1f6ff; }
.matrix-bar > div:first-child { display: grid; gap: 3px; }.matrix-bar strong { color: #171717; font-size: 13px; }.matrix-bar span { color: #4d6874; font-size: 11px; }
.matrix-bar-actions label { display: flex; align-items: center; gap: 7px; color: #425962; font-size: 11px; }.matrix-bar-actions select, .matrix-dialog select, .matrix-dialog input:not([type=checkbox]) { min-height: 38px; min-width: 0; padding: 7px 10px; border: 1px solid #80949c; border-radius: 4px; background: #fff; color: #171717; font: inherit; }
.matrix-bulk { margin-top: 10px; padding: 10px 12px; border: 1px solid #bad0d8; border-radius: 5px; background: #f3fafc; color: #354d57; font-size: 12px; }.matrix-bulk button, .matrix-group-link, .matrix-back { border: 0; padding: 4px 5px; background: transparent; color: #006e96; font: inherit; font-weight: 700; cursor: pointer; }.matrix-bulk span { margin-left: auto; color: #697e88; font-size: 11px; }.matrix-group-link { max-width: 130px; overflow: hidden; vertical-align: middle; text-overflow: ellipsis; white-space: nowrap; }.matrix-group-link.muted { color: #647982; }
.matrix-dialog { width: min(100%, 700px); }.matrix-dialog .form-error { margin: 12px 0; }.matrix-dialog-section, .matrix-dialog-fields { margin-top: 16px; }.matrix-dialog-fields { display: grid; gap: 12px; }.matrix-dialog-fields label, .matrix-add > label { display: grid; gap: 6px; color: #364d57; font-size: 12px; font-weight: 700; }.matrix-dialog-fields small { color: #6b7c84; font-weight: 400; line-height: 1.5; }
.matrix-section-title { display: flex; align-items: center; justify-content: space-between; margin-bottom: 8px; }.matrix-section-title h3 { margin: 0; color: #171717; font-size: 13px; }.matrix-section-title > span { color: #607881; font-size: 11px; }
.matrix-list { display: grid; gap: 8px; margin-top: 16px; }.matrix-list-item { display: flex; align-items: center; justify-content: space-between; gap: 12px; padding: 12px; border: 1px solid #b9ced5; border-radius: 5px; background: #f8fcfd; color: #171717; text-align: left; cursor: pointer; }.matrix-list-item:hover { border-color: #007ca9; background: #eaf8fd; }.matrix-list-item strong, .matrix-list-item small { display: block; }.matrix-list-item small { margin-top: 4px; color: #607881; }
.matrix-member { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 7px; padding: 10px 12px; border: 1px solid #d5e2e6; border-radius: 5px; background: #fff; }.matrix-member.conflict { border-color: #c35d5d; background: #fff6f5; }.matrix-member > div { display: grid; min-width: 0; gap: 3px; }.matrix-member strong { color: #171717; font-size: 12px; }.matrix-member span { overflow-wrap: anywhere; font-size: 12px; }.matrix-member small { color: #6c8088; }.matrix-member.conflict small { color: #a32630; }.matrix-member button { flex: none; border: 0; padding: 5px; background: transparent; color: #a32630; font: inherit; cursor: pointer; }
.matrix-existing, .matrix-shared { display: grid; gap: 7px; padding: 12px; border: 1px solid #bcd6df; border-radius: 5px; background: #f0faff; color: #35525e; font-size: 12px; }.matrix-existing span { overflow-wrap: anywhere; }.matrix-shared { grid-template-columns: 1fr auto; align-items: center; margin-top: 16px; }.matrix-shared p { margin-top: 4px; color: #597580; }.matrix-shared ul { grid-column: 1 / -1; margin: 0; padding-left: 20px; line-height: 1.7; }
.matrix-add { margin-top: 14px; padding: 12px; border: 1px solid #cbdce2; border-radius: 5px; }.matrix-add summary { color: #006e96; font-size: 12px; font-weight: 750; cursor: pointer; }.matrix-add > label { margin-top: 12px; }.matrix-candidates { display: grid; gap: 4px; max-height: 230px; overflow-y: auto; margin: 10px 0; }.matrix-candidate { display: flex; gap: 8px; padding: 8px; color: #354d57; font-size: 12px; }.matrix-candidate input { flex: none; accent-color: #007ca9; }.matrix-candidate small { display: block; margin-top: 3px; color: #72858d; }.matrix-empty { padding: 12px; color: #72858d; font-size: 12px; }.matrix-footer, .matrix-manage-footer { margin-top: 18px; }.matrix-manage-footer { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; padding-top: 14px; border-top: 1px solid #dbe6e9; color: #72858d; font-size: 11px; }.matrix-warning { padding: 10px; border: 1px solid #d9c64a; border-radius: 4px; background: #fffbdc; color: #5c5100; font-size: 12px; line-height: 1.6; }
@media (max-width: 600px) { .matrix-bar, .matrix-bar-actions { align-items: stretch; flex-direction: column; }.matrix-bulk span { width: 100%; margin-left: 0; }.matrix-shared { grid-template-columns: 1fr; }.matrix-shared ul { grid-column: auto; } }
.matrix-tools { margin: 22px 0 8px; padding: 20px; border: 1px solid #e7eff2; border-radius: 12px; background: linear-gradient(135deg, #f9feff, #fff 62%); }
.matrix-summary { display: flex; justify-content: space-between; align-items: center; gap: 12px; cursor: pointer; list-style: none; }.matrix-summary::-webkit-details-marker { display: none; }
.matrix-summary-title { display: flex; align-items: center; gap: 12px; min-width: 0; }.matrix-summary-title strong, .matrix-summary-title small { display: block; }.matrix-summary-title strong { color: #484d5a; font-size: 13px; }.matrix-summary-title small { margin-top: 5px; color: #9da3af; font-size: 11px; }
.matrix-summary-meta { color: #7aa8b7; font-size: 11px; white-space: nowrap; }.matrix-chevron { display: inline-block; margin-left: 6px; font-size: 17px; transition: transform .2s; }.matrix-tools[open] .matrix-chevron { transform: rotate(180deg); }.matrix-tools[open] .matrix-heading { display: none; }
.matrix-heading, .matrix-heading-main, .matrix-selection, .matrix-selection-actions, .matrix-card-heading, .matrix-actions { display: flex; align-items: center; gap: 12px; }
.matrix-heading, .matrix-selection { justify-content: space-between; }
.matrix-icon { display: grid; flex: none; place-items: center; width: 38px; height: 38px; border-radius: 11px; background: #ebf8fc; color: #71c5df; font-size: 22px; }
.matrix-heading h2 { color: #404553; font-size: 15px; font-weight: 650; }
.matrix-heading p, .matrix-card-heading p { margin-top: 5px; color: #979daa; font-size: 11px; line-height: 1.5; }
.matrix-count { padding: 6px 10px; border-radius: 20px; background: #f0fbff; color: #68afc5; font-size: 11px; white-space: nowrap; }
.matrix-selection { flex-wrap: wrap; gap: 10px; margin: 17px 0 14px; padding: 11px 14px; border: 1px solid #eaf2f4; border-radius: 8px; background: #fff; }
.matrix-selection-title { color: #555b69; font-size: 12px; font-weight: 600; }.matrix-selection-title strong { color: #71c2db; }
.matrix-hint { margin-left: 12px; color: #a0a6b1; font-size: 11px; }
.matrix-link { border: 0; padding: 3px; color: #65b1c9; background: transparent; cursor: pointer; font-size: 11px; }.matrix-link:disabled { color: #c9cbd2; cursor: default; }
.matrix-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.matrix-card { display: grid; align-content: start; gap: 14px; min-width: 0; padding: 16px; border: 1px solid #edf0f1; border-radius: 9px; background: #fff; }
.matrix-card-heading h3 { margin: 0; color: #555b69; font-size: 12px; font-weight: 650; }.matrix-step { color: #a0cedd; font-size: 12px; font-weight: 700; }
.matrix-fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.matrix-tools label { display: grid; min-width: 0; gap: 7px; color: #8d93a0; font-size: 11px; }
.matrix-tools input, .matrix-tools select { box-sizing: border-box; width: 100%; min-width: 0; min-height: 37px; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; outline: none; color: #555b69; background: #fff; font: inherit; }
.matrix-tools input:focus, .matrix-tools select:focus { border-color: #9ad2e4; box-shadow: 0 0 0 3px #eef9fc; }
.matrix-actions { flex-wrap: wrap; gap: 8px; }.matrix-primary, .matrix-secondary, .matrix-danger { justify-self: start; min-height: 34px; padding: 0 12px; border: 1px solid #e8eaf0; border-radius: 6px; background: #fff; color: #676d7a; cursor: pointer; font: inherit; font-size: 11px; }
.matrix-primary { border-color: #82d0e8; background: #82d0e8; color: #fff; }.matrix-primary:hover { background: #70c0d9; }.matrix-secondary:hover { border-color: #b7dde9; color: #65b1c9; }.matrix-danger { color: #6bb2c9; }.matrix-danger:hover { background: #f4fcff; }
.matrix-filter { margin-top: 14px; }.matrix-filter label { max-width: 260px; }
/* Match the workspace's ink outlines, cyan surfaces and yellow actions. */
.matrix-tools { margin: 14px 0 4px; padding: 0; border: 2px solid #171717; border-radius: 7px; background: #fff; }
.matrix-summary { min-height: 58px; padding: 10px 14px; background: #e1f6ff; border-radius: 5px; }
.matrix-summary-title strong { color: #171717; font-size: 13px; font-weight: 800; }.matrix-summary-title small { color: #48616c; }
.matrix-icon { width: 34px; height: 34px; border: 2px solid #171717; border-radius: 5px; background: #ffef00; color: #171717; font-size: 18px; }
.matrix-summary-meta { color: #31515d; font-weight: 700; }.matrix-tools[open] .matrix-summary { border-bottom: 2px solid #171717; border-radius: 5px 5px 0 0; }
.matrix-selection { margin: 12px 14px; padding: 9px 11px; border: 1px solid #cbd9dd; border-radius: 4px; background: #f5fafb; }.matrix-selection-title, .matrix-selection-title strong { color: #171717; }.matrix-hint { color: #667b85; }
.matrix-link { color: #006c91; font-weight: 700; }.matrix-grid { margin: 0 14px; gap: 10px; }.matrix-card { gap: 10px; padding: 12px; border: 1px solid #b9cbd1; border-radius: 5px; background: #fff; }.matrix-card-heading h3 { color: #171717; }.matrix-card-heading p { color: #667b85; }.matrix-step { color: #007da8; }
.matrix-tools label { color: #48575e; font-weight: 650; }.matrix-tools input, .matrix-tools select { border: 1px solid #80949c; border-radius: 4px; color: #171717; }.matrix-tools input:focus, .matrix-tools select:focus { border-color: #007da8; box-shadow: 0 0 0 2px #b4eafa; }
.matrix-primary, .matrix-secondary, .matrix-danger { border: 2px solid #171717; border-radius: 4px; color: #171717; font-weight: 750; box-shadow: 2px 2px #171717; }.matrix-primary { background: #ffef00; }.matrix-primary:hover { background: #f5df00; }.matrix-secondary:hover { border-color: #171717; color: #171717; background: #dff5fd; }.matrix-danger { color: #2685a3; }.matrix-danger:hover { background: #ffe5e5; }.matrix-filter { margin: 12px 14px 14px; }
@media (max-width: 800px) { .matrix-grid { grid-template-columns: minmax(0, 1fr); } }
@media (max-width: 600px) { .matrix-tools { padding: 14px; }.matrix-summary { align-items: flex-start; }.matrix-summary-meta { white-space: normal; text-align: right; }.matrix-heading { align-items: flex-start; }.matrix-fields { grid-template-columns: minmax(0, 1fr); }.matrix-hint { display: block; margin: 5px 0 0; } }

.videos-page { max-width: 1560px; margin: 0 auto; }
.sync-progress { overflow-wrap: anywhere; }
.sync-progress ol { margin: 10px 0; padding-left: 20px; line-height: 1.8; }
.sync-progress p { margin-top: 6px; }
.video-cover { position: relative; display: grid; place-items: center; flex: none; width: 112px; height: 63px; overflow: hidden; border: 1px solid #171717; border-radius: 5px; background: #edf6fa; color: #657a83; }
.video-cover img, .profile-cover img { width: 100%; height: 100%; object-fit: cover; }
.video-cover small { position: absolute; right: 4px; bottom: 4px; color: white; background: #262532b0; padding: 2px 4px; border-radius: 3px; }
.core-stats { display: grid; gap: 4px; color: #63717a; font-variant-numeric: tabular-nums; }.core-stats span:first-child { color: #171717; font-weight: 750; }
.profile-cover { display: grid; place-items: center; width: min(100%, 420px); aspect-ratio: 16 / 9; overflow: hidden; border-radius: 8px; background: #f4f5f8; color: #9299a6; }
.video-profile { display: grid; gap: 14px; padding-top: 18px; font-size: 12px; }
.video-description { white-space: pre-wrap; line-height: 1.7; }
.owner-line { display: flex; align-items: center; gap: 8px; }
.owner-line img, .avatar-fallback { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; object-fit: cover; background: #e4f3f8; }
.stats-grid { display: grid; grid-template-columns: minmax(100px, 1fr) minmax(0, 1fr); gap: 10px; font-size: 12px; }
.stats-grid dt { color: #9299a6; }.stats-grid dd { margin: 0; overflow-wrap: anywhere; }
.video-profile pre, .parse-preview pre { white-space: pre-wrap; overflow-wrap: anywhere; padding: 12px; background: #f7f8fb; border-radius: 6px; }
h1, h2, p { margin: 0; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 25px; }
h1 { color: #383d4b; font-size: 24px; font-weight: 650; letter-spacing: -.5px; }
.page-heading p { margin-top: 7px; color: #969ba7; font-size: 12px; }
.demo-badge { padding: 5px 9px; border-radius: 5px; color: #78b3c5; background: #f0fbff; font-size: 10px; white-space: nowrap; }
.panel { min-width: 0; padding: 23px 24px; border: 1px solid #eceef3; border-radius: 11px; background: white; }
.filters { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 12px; padding-bottom: 18px; border-bottom: 1px solid #f0f1f5; }
.filters { display: grid; grid-template-columns: minmax(165px, 1fr) minmax(220px, 1.5fr) minmax(145px, .8fr) minmax(165px, .9fr) auto; align-items: end; gap: 14px; }
.filter-search { display: grid; min-width: 0; gap: 7px; color: #888f9e; font-size: 10px; }.filters .select-control { min-width: 0; }.filters .search-control { width: 100%; }.filters .select-control select, .filters .search-control { height: 40px; }.filters .sync-control { align-self: end; }.filters .sync-control button { min-height: 40px; white-space: nowrap; }
.select-control { display: flex; min-width: 155px; flex-direction: column; gap: 7px; color: #888f9e; font-size: 10px; }
.select-control select { min-height: 37px; padding: 0 31px 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; outline: none; color: #555b69; background: white; font-size: 11px; }
.select-control select:focus, .search-control:focus-within { border-color: #9ad2e4; box-shadow: 0 0 0 3px #eef9fc; }
.search-control { display: flex; box-sizing: border-box; width: min(100%, 300px); min-height: 37px; align-items: center; gap: 8px; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: #a7adba; }
.search-control .submit-search { flex: none; color: #3a88a0; font-size: 12px; font-weight: 700; }
.search-control input { width: 100%; min-width: 0; border: 0; outline: 0; color: #4b5060; background: transparent; font: inherit; font-size: 11px; }
.search-control input::placeholder { color: #b0b6c1; }
.search-control button { border: 0; padding: 0; color: #a2a8b3; background: transparent; cursor: pointer; font-size: 17px; }
.results-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 21px 0 14px; }
.results-heading h2 { color: #484d5a; font-size: 13px; font-weight: 600; }
.results-heading > span { color: #9ea4b0; font-size: 10px; }
.results-heading strong { color: #78c7e0; font-size: 12px; font-weight: 600; }
.table-wrap { overflow-x: auto; border: 1px solid #d8e3e7; border-radius: 6px; }
table { width: 100%; border-collapse: collapse; text-align: left; white-space: nowrap; }
th { padding: 12px 13px; border-bottom: 1px solid #b4c9d1; color: #34464e; background: #edf6fa; font-size: 11px; font-weight: 700; }
th:first-child { min-width: 110px; } th:nth-child(2) { min-width: 260px; }
td { padding: 16px 13px; border-bottom: 1px solid #e3ecef; color: #52636c; font-size: 11px; vertical-align: middle; }
tbody tr { transition: background .18s; } tbody tr:hover { background: #f4fbfe; } tbody td:first-child input { width: 15px; height: 15px; margin: 0 8px 0 0; vertical-align: middle; accent-color: #007ca9; } tbody td:first-child span { display: inline-block; max-width: 120px; overflow: hidden; vertical-align: middle; text-overflow: ellipsis; color: #48616c; font-weight: 650; }
tbody tr:last-child td { border-bottom: 0; }
.video-cell { min-width: 280px; } .video-cell-inner { display: flex; align-items: center; gap: 11px; }
.video-number { display: flex; width: 36px; height: 36px; flex: none; align-items: center; justify-content: center; flex-direction: column; gap: 1px; border-radius: 8px; color: #7dc2d8; background: #f2fcff; font-size: 8px; }
.video-number span { font-size: 13px; line-height: 1; }
.video-info { display: flex; min-width: 0; flex-direction: column; gap: 5px; }
.video-info strong { max-width: 260px; overflow: hidden; color: #171717; font-size: 12px; font-weight: 700; text-overflow: ellipsis; }
.video-info > span { color: #a6acb8; font-size: 9px; }
.category-tag { display: inline-block; margin: 0 5px 4px 0; padding: 4px 7px; border: 1px solid #d0dfe5; border-radius: 4px; color: #4a626c; background: #f3f8fa; font-size: 10px; }
.status-tag { display: inline-flex; align-items: center; gap: 5px; padding: 4px 7px; border: 1px solid; border-radius: 4px; font-size: 10px; font-weight: 700; }
.status-tag i { width: 5px; height: 5px; border-radius: 50%; }
.status-tag.ready { color: #286d4a; border-color: #a7d3b6; background: #edf9f1; }.status-tag.ready i { background: #3b9a62; }
.status-tag.pending { color: #785e00; border-color: #dbc955; background: #fff9c7; }.status-tag.pending i { background: #b99b00; }
.task-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.task-tag { display: inline-block; padding: 4px 7px; border: 1px solid #b9dce9; border-radius: 4px; color: #126482; background: #eaf8fd; font-size: 10px; font-weight: 650; }
.view-button { border: 0; padding: 6px 9px; border-radius: 5px; color: #53aac6; background: #f0fbff; cursor: pointer; font-size: 10px; }
.modal-overlay { position: fixed; z-index: 9999; inset: 0; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(32, 36, 47, .5); }
.import-tabs { display: flex; gap: 6px; margin: 18px 0 14px; padding: 4px; border-radius: 8px; background: #f5f7f8; }.import-tabs button { flex: 1; padding: 9px; border: 0; border-radius: 6px; background: transparent; color: #9295a1; font: inherit; font-size: 12px; cursor: pointer; }.import-tabs button.active { background: white; color: #5dabc4; font-weight: 600; box-shadow: 0 1px 5px #8db7c41f; }.import-tabs button:disabled { opacity: .55; cursor: default; }
.task-modal { box-sizing: border-box; width: min(100%, 680px); max-height: 85vh; overflow-y: auto; padding: 24px; border-radius: 12px; background: white; color: #505767; overflow-wrap: anywhere; }
.task-modal { border: 2px solid #171717; border-radius: 8px; box-shadow: 5px 5px #171717; color: #171717; }.task-modal .modal-heading { border-bottom: 2px solid #171717; }.task-modal .modal-heading h2 { color: #171717; font-weight: 850; }.task-modal .close-button { width: 32px; height: 32px; border: 2px solid #171717; border-radius: 4px; color: #171717; background: #fff; line-height: 1; }.task-modal .primary-button, .task-modal .secondary-button { min-height: 38px; border: 2px solid #171717; border-radius: 5px; color: #171717; font-weight: 750; box-shadow: 2px 2px #171717; }.task-modal .primary-button { background: #ffef00; }.task-modal .secondary-button { background: #fff; }.task-modal .import-tabs { gap: 0; padding: 0; border: 2px solid #171717; border-radius: 5px; overflow: hidden; background: #fff; }.task-modal .import-tabs button { border-radius: 0; color: #46585e; font-weight: 700; }.task-modal .import-tabs button + button { border-left: 2px solid #171717; }.task-modal .import-tabs button.active { background: #a9e7fa; color: #171717; box-shadow: none; }
.primary-button, .secondary-button { border: 0; border-radius: 6px; padding: 9px 14px; cursor: pointer; font: inherit; font-size: 12px; }
.primary-button { color: white; background: #7dcee7; white-space: nowrap; }
.secondary-button { color: #717989; background: #f4f5f8; }
.add-form { display: grid; gap: 12px; padding-top: 16px; }
.add-form label { display: grid; gap: 6px; color: #555b69; font-size: 12px; }
.add-form select { min-height: 90px; padding: 9px; border: 1px solid #e8eaf0; border-radius: 6px; color: #4b5060; background: white; font: inherit; }
.add-form .category-options { display: block; min-width: 0; max-height: 180px; overflow-y: auto; margin: 0; padding: 8px; border: 1px solid #e8eaf0; border-radius: 6px; }
.category-options legend { padding: 0 4px; color: #555b69; font-size: 12px; }
.add-form .category-option { display: flex; align-items: flex-start; gap: 8px; padding: 8px; line-height: 1.6; overflow-wrap: anywhere; cursor: pointer; }
.add-form .category-option input { flex: none; width: 14px; height: 14px; min-height: 0; margin: 2px 0 0; padding: 0; accent-color: #7dcee7; }
.add-form input, .add-form textarea { box-sizing: border-box; width: 100%; min-width: 0; padding: 9px; border: 1px solid #e8eaf0; border-radius: 6px; color: #4b5060; background: white; font: inherit; }
.add-form textarea { resize: vertical; min-height: 70px; }
.add-form input:focus, .add-form textarea:focus { outline: 2px solid #9ad2e4; outline-offset: 1px; }
.row-actions, .detail-actions, .task-add-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.more-button { min-width: 36px; height: 34px; padding: 0 8px; border: 2px solid #171717; border-radius: 5px; color: #171717; background: #ffef00; box-shadow: 2px 2px #171717; font-size: 21px; font-weight: 800; line-height: 1; }.more-button:hover { background: #ffe100; }.more-button:active { transform: translate(2px, 2px); box-shadow: none; }
.video-menu { position: fixed; inset: auto; margin: 0; min-width: 166px; max-width: calc(100vw - 16px); max-height: calc(100dvh - 16px); overflow: auto; padding: 6px; border: 2px solid #171717; border-radius: 6px; background: white; box-shadow: 4px 4px #171717; }
.video-menu:popover-open { display: grid; gap: 4px; }
.video-menu button { width: 100%; padding: 10px 11px; border: 0; border-radius: 3px; background: transparent; color: #27383f; text-align: left; font-size: 12px; font-weight: 650; cursor: pointer; }.video-menu button:hover, .video-menu button:focus-visible { color: #171717; background: #dff5fd; }.video-menu .danger-button { margin-top: 3px; border-top: 1px solid #dce6e9; border-radius: 0; color: #2685a3; }.video-menu .danger-button:hover { background: #ffe8e8; }
.video-menu button:disabled, .more-button:disabled { opacity: .5; cursor: not-allowed; }
.detail-actions { margin-top: 16px; }
.detail-modal { width: min(100%, 760px); }
.detail-modal .modal-heading { align-items: flex-start; }
.detail-modal .modal-heading > div { min-width: 0; }
.detail-modal .modal-heading h2 { margin-top: 6px; line-height: 1.45; overflow-wrap: anywhere; }
.detail-eyebrow { display: inline-block; padding: 3px 7px; border: 1px solid #171717; border-radius: 3px; background: #ffef00; color: #171717; font-size: 10px; font-weight: 800; }
.detail-modal .modal-heading .detail-bvid { margin-top: 6px; color: #59717b; font-size: 11px; font-weight: 650; }
.detail-modal .video-profile { gap: 12px; padding-top: 16px; }
.detail-overview { display: grid; grid-template-columns: minmax(150px, 220px) minmax(0, 1fr); gap: 16px; align-items: start; }
.detail-modal .profile-cover { width: 100%; border: 2px solid #171717; border-radius: 5px; background: #edf6fa; }
.detail-summary { display: grid; align-content: start; gap: 8px; min-width: 0; padding: 3px 0; }
.detail-summary .owner-line { color: #171717; font-weight: 700; line-height: 1.5; overflow-wrap: anywhere; }
.detail-summary .owner-line img, .detail-summary .avatar-fallback { border: 1px solid #171717; background: #dff5fd; }
.detail-meta, .detail-muted { color: #60727a; font-size: 11px; line-height: 1.6; }
.detail-meta span { margin: 0 5px; color: #92a5ad; }
.detail-categories { display: flex; flex-wrap: wrap; gap: 4px; }
.detail-intro { padding: 12px 14px; border: 1px solid #cedde2; border-radius: 5px; background: #f8fbfc; }
.detail-intro h3, .detail-section-heading h3 { margin: 0; color: #171717; font-size: 13px; font-weight: 800; }
.detail-intro .video-description { margin-top: 7px; color: #52636c; line-height: 1.65; }
.detail-tasks { margin-top: 18px; }
.detail-section-heading { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding-bottom: 10px; border-bottom: 2px solid #171717; }
.detail-section-heading p { margin-top: 4px; color: #657b84; font-size: 11px; }
.detail-task-count { display: inline-grid; min-width: 20px; height: 20px; place-items: center; margin-left: 5px; border: 1px solid #171717; border-radius: 3px; background: #b9ebfa; font-size: 11px; }
.detail-empty { margin: 10px 0 0; padding: 16px; border: 1px dashed #aabdc5; border-radius: 5px; color: #657b84; background: #f8fbfc; font-size: 12px; }
.detail-modal .task-detail { margin: 10px 0 0; padding: 14px; border: 1px solid #b9cdd5; border-radius: 5px; background: #fff; overflow-wrap: anywhere; }
.detail-task-heading { display: flex; align-items: center; gap: 8px; }.detail-task-index { color: #1683a7; font-size: 11px; font-weight: 800; }
.detail-modal .task-detail h3, .detail-modal .task-detail h4 { margin: 10px 0 6px; color: #171717; font-size: 12px; }.detail-modal .task-detail p { margin: 8px 0; line-height: 1.6; }.detail-modal .task-detail pre, .detail-statistics pre { overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; padding: 10px; border-radius: 4px; background: #f1f6f8; font: inherit; line-height: 1.6; }
.detail-modal .drive-link { display: flex; flex-wrap: wrap; gap: 8px 14px; margin-top: 8px; font-size: 12px; }.detail-modal .drive-link a { overflow-wrap: anywhere; color: #00769e; }
.detail-statistics { margin-top: 15px; padding: 11px 14px; border: 1px solid #cfdee3; border-radius: 5px; background: #f8fbfc; }.detail-statistics summary { color: #35505b; font-size: 12px; font-weight: 700; cursor: pointer; }.detail-statistics .stats-grid { margin: 12px 0; }.detail-statistics details { margin-top: 12px; }
.detail-modal .detail-actions { justify-content: flex-end; margin-top: 16px; padding-top: 14px; border-top: 1px solid #dbe6e9; }.detail-modal .detail-actions .danger-button { min-height: 38px; border: 2px solid #171717; border-radius: 5px; background: #fff; color: #2685a3; font-weight: 750; box-shadow: 2px 2px #171717; }
@media (max-width: 520px) { .detail-overview { grid-template-columns: minmax(0, 1fr); }.detail-modal .profile-cover { max-width: 300px; }.detail-section-heading { align-items: flex-start; }.detail-section-heading .primary-button { min-height: 34px; } }
.danger-button { border: 0; border-radius: 6px; padding: 8px 10px; color: #3f9bb8; background: #f0fbff; font: inherit; font-size: 12px; cursor: pointer; }
.task-editor, .link-editor { display: grid; min-width: 0; gap: 12px; margin: 0; padding: 14px; border: 1px solid #e8eaf0; border-radius: 8px; }
.task-editor label.triple-option { display: flex; align-items: center; gap: 8px; cursor: pointer; }
.triple-option input[type=checkbox] { width: 16px; height: 16px; margin: 0; accent-color: #087e83; }
.task-editor legend, .link-editor legend { padding: 0 6px; font-size: 12px; }
.link-editor { background: #f8f9fb; }
.remove-task, .link-editor > button { justify-self: end; }
.identity-note, .delete-description { color: #737b8b; font-size: 12px; line-height: 1.7; }
.delete-description { margin: 18px 0; }
.delete-modal { max-width: 480px; }
.editor-actions { position: sticky; bottom: -24px; padding: 12px 0; background: white; }
@media (max-width: 600px) { .modal-overlay { padding: 12px; } .task-modal { padding: 16px; max-height: calc(100dvh - 24px); } .task-editor, .link-editor { padding: 10px; } .editor-actions { bottom: -16px; } .page-heading { flex-wrap: wrap; } }
.notice { margin-bottom: 16px; padding: 12px; border-radius: 7px; color: #56886c; background: #f5fbf7; font-size: 12px; }
.sync-control { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.sync-control span { color: #9299a6; font-size: 10px; }
.secondary-button:disabled { opacity: .5; cursor: not-allowed; }
.parse-preview { padding: 14px; border: 1px solid #eceef3; border-radius: 7px; background: #f8f9fb; }
.parse-preview h3 { margin: 0 0 12px; font-size: 13px; }
.parse-preview dl { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 9px; font-size: 12px; }
.parse-preview dt { color: #9299a6; }
.parse-preview dd { margin: 0; }
.parse-preview p { color: #9299a6; font-size: 11px; line-height: 1.6; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; }
.form-error { color: #5fb8d4; font-size: 12px; }
.modal-heading { display: flex; justify-content: space-between; align-items: flex-start; gap: 16px; padding-bottom: 16px; border-bottom: 1px solid #eceef3; }
.modal-heading h2 { color: #383d4b; font-size: 17px; }
.modal-heading p { margin-top: 8px; color: #9299a6; font-size: 12px; }
.close-button { flex: none; border: 0; padding: 0 4px; color: #828998; background: transparent; cursor: pointer; font-size: 24px; }
.task-detail { padding: 20px 0; border-bottom: 1px solid #eceef3; }
.task-detail:last-child { border-bottom: 0; padding-bottom: 0; }
.task-detail h3 { margin: 10px 0; color: #383d4b; font-size: 14px; }
.task-detail p, .no-tasks { color: #737b8b; font-size: 12px; line-height: 1.7; white-space: pre-wrap; }
.no-tasks { padding-top: 20px; }
.task-detail pre { margin: 12px 0 0; padding: 14px; border-radius: 7px; background: #f7f8fb; color: #4d5260; font-size: 12px; line-height: 1.7; white-space: pre-wrap; overflow-wrap: anywhere; }
.task-detail .demo-note { margin-top: 10px; color: #b67b53; }
.drive-link { display: flex; flex-direction: column; gap: 6px; margin-top: 12px; font-size: 12px; }
.drive-link a { color: #53aac6; overflow-wrap: anywhere; }
.empty-state { display: flex; min-height: 275px; align-items: center; justify-content: center; flex-direction: column; text-align: center; }
.empty-icon { display: grid; width: 54px; height: 54px; place-items: center; margin-bottom: 14px; border-radius: 15px; color: #9bc8d6; background: #f3f9fb; font-size: 23px; }
.empty-state h2 { color: #757d8c; font-size: 13px; font-weight: 500; }
.empty-state p { margin-top: 7px; color: #a7adba; font-size: 10px; }
.clear-button { margin-top: 14px; border: 0; padding: 7px 10px; border-radius: 5px; color: #78c6df; background: #f0fbff; cursor: pointer; font-size: 10px; }
@media (max-width: 1100px) { .filters { grid-template-columns: repeat(2, minmax(0, 1fr)); }.filters .sync-control { grid-column: 1 / -1; } }
@media (max-width: 600px) { h1 { font-size: 22px; } .panel { padding: 18px 14px; } .filters { grid-template-columns: minmax(0, 1fr); }.filters .sync-control { grid-column: auto; }.select-control, .search-control { width: 100%; min-width: 0; } }
</style>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { creators, videos, loading, loadError, refreshWorkData, loadWorkData, errorMessage, previewWorkVideo, importWorkVideo, syncWorkLatestVideos, updateWorkVideo, replaceWorkTasks, deleteWorkVideo } from '../utils/demo'
import type { DemoVideo, ParsedDemoVideo, VideoTask } from '../utils/demo'

const busy = ref(false)
async function operate(action: () => Promise<void>, target = error) {
  if (busy.value || loading.value) return
  busy.value = true
  target.value = ''
  try { await action() } catch (cause) { target.value = errorMessage(cause) }
  finally { busy.value = false }
}
function refresh() {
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
const sortBy = ref('published')
const selectedVideo = ref<DemoVideo | null>(null)
const showAdd = ref(false)
const error = ref('')
const videoInput = ref('')
const preview = ref<ParsedDemoVideo | null>(null)
const notice = ref('')
const selectedCreator = computed(() => creators.value.find(creator => creator.uid === selectedUid.value))

function openAdd() {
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
    search.value = ''
    notice.value = '视频已导入并关联 UP 主，重复导入返回已有视频。'
    showAdd.value = false
  })
}

async function syncLatestVideos() {
  const creator = selectedCreator.value
  if (!creator) return
  await operate(async () => {
    await syncWorkLatestVideos(creator)
    await loadWorkData()
    search.value = ''
    notice.value = `${creator.name} 最新视频已同步。`
  })
}

const editingVideo = ref<DemoVideo | null>(null)
const editorMode = ref<'tasks' | 'info'>('tasks')
const draftTasks = ref<VideoTask[]>([])
const draftInfo = ref({ title: '', category: '' })
const editorError = ref('')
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
  draftInfo.value = { title: video.title, category: video.category }
  editorError.value = ''
}

function addTask(kind: VideoTask['kind']) {
  if (kind === 'qwen-office') {
    draftTasks.value.push({ kind, title: '', intro: '', skillName: '', skillDescription: '', instruction: '' })
  } else {
    draftTasks.value.push({ kind, title: '', description: '', links: [{ label: '', url: '', code: '' }] })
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
      editorError.value = '请填写视频标题和分类，内容不能只有空白。'
      return
    }
    await operate(async () => {
      await updateWorkVideo(editingVideo.value!, title, category)
      editingVideo.value = null
      await loadWorkData()
      notice.value = '视频基础信息已保存。'
    }, editorError)
    return
  } else {
    const tasks = copyTasks(draftTasks.value)
    for (const [index, task] of tasks.entries()) {
      task.title = task.title.trim()
      if (task.kind === 'qwen-office') {
        task.intro = task.intro.trim()
        task.skillName = task.skillName.trim()
        task.skillDescription = task.skillDescription.trim()
        task.instruction = task.instruction.trim()
        if (!task.title || !task.intro || !task.skillName || !task.skillDescription || !task.instruction) {
          editorError.value = `请填写第 ${index + 1} 个任务的全部字段，内容不能只有空白。`
          return
        }
      } else {
        task.description = task.description.trim()
        if (!task.title || !task.description || !task.links.length) {
          editorError.value = `第 ${index + 1} 个任务需要标题、描述和至少一个网盘链接。`
          return
        }
        for (const [linkIndex, link] of task.links.entries()) {
          link.label = link.label.trim()
          link.url = link.url.trim()
          link.code = link.code.trim()
          if (!link.label || !isHttpUrl(link.url)) {
            editorError.value = `第 ${index + 1} 个任务的第 ${linkIndex + 1} 个链接需要名称和有效的 http/https URL。`
            return
          }
        }
      }
    }
    await operate(async () => {
      await replaceWorkTasks(editingVideo.value!, tasks)
      editingVideo.value = null
      await loadWorkData()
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

function skillMarkdown(task: Extract<VideoTask, { kind: 'qwen-office' }>) {
  return `---\nname: ${JSON.stringify(task.skillName)}\ndescription: ${JSON.stringify(task.skillDescription)}\n---\n\n# 执行指引\n\n${task.instruction}`
}

function closeOnEscape(event: KeyboardEvent) {
  if (event.key !== 'Escape' || busy.value) return
  if (deletingVideo.value) deletingVideo.value = null
  else if (editingVideo.value) editingVideo.value = null
  else if (selectedVideo.value) selectedVideo.value = null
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
    const matchesCreator = !selectedUid.value || video.uid === selectedUid.value
    const matchesSearch = !keyword || video.title.toLocaleLowerCase().includes(keyword) || video.bvid.toLocaleLowerCase().includes(keyword)
    return matchesCreator && matchesSearch
  }).sort((a, b) => {
    const comparison = sortBy.value === 'views' ? b.views - a.views
      : sortBy.value === 'title' ? a.title.localeCompare(b.title, 'zh-CN')
      : Date.parse(b.publishedAt) - Date.parse(a.publishedAt)
    return comparison || a.id.localeCompare(b.id)
  })
})
const creatorNames = computed(() => new Map(creators.value.map((creator) => [creator.uid, creator.name])))
</script>

<template>
  <main class="videos-page">
    <header class="page-heading"><div><h1>视频管理</h1><p>管理当前账号的视频，可按 UP 主或标题、BV 号筛选</p></div><button class="primary-button" type="button" :disabled="loading || busy" @click="openAdd">＋ 添加视频</button></header>
    <p v-if="loading || busy" role="status">{{ busy ? '正在处理，请稍候…' : '正在加载…' }}</p>
    <p v-if="loadError || error || editorError" class="form-error" role="alert">{{ loadError || error || editorError }} <button :disabled="loading || busy" @click="refresh">刷新数据</button></p>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <fieldset :disabled="loading || busy" style="border: 0; margin: 0; padding: 0">
    <section class="panel">
      <div class="filters">
        <label class="select-control"><span>UP 主</span><select v-model="selectedUid" aria-label="按 UP 主筛选"><option value="">全部 UP 主</option><option v-for="creator in creators" :key="creator.uid" :value="creator.uid">{{ creator.name }}（{{ creator.uid }}）</option></select></label>
        <label class="search-control"><span class="search-icon" aria-hidden="true">⌕</span><input v-model="search" type="search" placeholder="搜索标题或 BV 号" aria-label="搜索标题或 BV 号"><button v-if="search" type="button" aria-label="清除搜索" @click="search = ''">×</button></label>
        <div class="sync-control"><button class="secondary-button" type="button" :disabled="!selectedCreator" @click="syncLatestVideos">同步最新视频</button><span>{{ selectedCreator ? '从 B 站读取最新视频' : '选择一位 UP 主后可同步' }}</span></div>
      </div>
      <label class="select-control"><span>排序</span><select v-model="sortBy"><option value="published">发布时间从新到旧</option><option value="views">播放量从高到低</option><option value="title">标题</option></select></label>
      <div class="results-heading"><h2>视频列表</h2><span>当前筛选 <strong>{{ filteredVideos.length }}</strong> 个视频</span></div>
      <div v-if="filteredVideos.length" class="table-wrap">
        <table><thead><tr><th>视频</th><th>UP 主</th><th>分类</th><th>播放</th><th>领取</th><th>发布</th><th>内容状态</th><th>任务类型</th><th>操作</th></tr></thead>
          <tbody><tr v-for="(video, index) in filteredVideos" :key="video.id"><td class="video-cell"><span class="video-number"><span aria-hidden="true">▷</span>{{ String(index + 1).padStart(2, '0') }}</span><div class="video-info"><strong>{{ video.title }}</strong><span>{{ video.bvid }}</span></div></td><td>{{ creatorNames.get(video.uid) ?? `UID ${video.uid}` }}</td><td><span class="category-tag">{{ video.category }}</span></td><td>{{ video.views.toLocaleString('zh-CN') }}</td><td title="服务端尚未提供领取指标">—</td><td>{{ new Date(video.publishedAt).toLocaleString('zh-CN') }}</td><td><span class="status-tag" :class="video.tasks.length ? 'ready' : 'pending'"><i></i>{{ video.tasks.length ? '已配置' : '待配置' }}</span></td><td><div class="task-tags"><span v-for="(task, taskIndex) in video.tasks" :key="taskIndex" class="task-tag">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</span><span v-if="!video.tasks.length">—</span></div></td><td><div class="row-actions"><button class="view-button" type="button" @click="selectedVideo = video">查看任务</button><button class="view-button" type="button" @click="openEditor(video, 'tasks')">配置任务</button><button class="view-button" type="button" @click="openEditor(video, 'info')">编辑视频</button><button class="danger-button" type="button" @click="deletingVideo = video">删除</button></div></td></tr></tbody>
        </table>
      </div>
      <div v-else-if="!loading && !loadError" class="empty-state"><span class="empty-icon" aria-hidden="true">▷</span><h2>没有找到匹配的视频</h2><p>{{ search ? '试试其他标题关键词或 BV 号。' : '当前 UP 主还没有可展示的视频。' }}</p><button v-if="search" class="clear-button" type="button" @click="search = ''">清除搜索条件</button></div>
    </section>
    </fieldset>
    <Teleport to="body">
      <fieldset :disabled="busy || loading" style="border: 0; padding: 0; margin: 0">
      <p v-if="busy" role="status" style="position: fixed; z-index: 10001; top: 10px; left: 40%; background: white; padding: 12px">正在处理，请稍候…</p>
      <div v-if="showAdd" class="modal-overlay" @click.self="showAdd = false">
        <section class="task-modal" role="dialog" aria-modal="true" aria-labelledby="add-modal-title">
          <header class="modal-heading"><div><h2 id="add-modal-title">添加视频</h2><p>读取 B 站视频与 UP 主资料，确认导入后保存到服务器。</p></div><button class="close-button" type="button" aria-label="关闭添加视频" @click="showAdd = false">×</button></header>
          <form class="add-form" @submit.prevent="preview ? addVideo() : parseVideo()">
            <label>视频链接或 BV 号<input v-model="videoInput" autocomplete="off" placeholder="BV 号、bilibili.com/video 链接或 b23.tv 短链" @input="preview = null; error = ''"></label>
            <section v-if="preview" class="parse-preview" aria-label="视频资料预览">
              <h3>视频资料预览</h3>
              <dl><dt>视频标题</dt><dd>{{ preview.video.title }}</dd><dt>BV 号</dt><dd>{{ preview.video.bvid }}</dd><dt>UP 主</dt><dd>{{ preview.creator.name }}</dd><dt>UID</dt><dd>{{ preview.creator.uid }}</dd><dt>分类 / 发布日期</dt><dd>{{ preview.video.category }} / {{ new Date(preview.video.publishedAt).toLocaleString('zh-CN') }}</dd><dt>播放</dt><dd>{{ preview.video.views }}</dd></dl>
              <p>{{ creators.some(creator => creator.uid === preview?.creator.uid) ? '将关联已有 UP 主。' : '确认后将自动导入这位 UP 主。' }}新视频任务默认为待配置。</p>
            </section>
            <p v-if="error" class="form-error" role="alert">{{ error }}</p>
            <div class="form-actions"><button type="button" class="secondary-button" @click="showAdd = false">取消</button><button type="submit" class="primary-button">{{ preview ? '确认导入' : '读取预览' }}</button></div>
          </form>
        </section>
      </div>
      <div v-if="selectedVideo" class="modal-overlay" @click.self="selectedVideo = null">
        <section class="task-modal" role="dialog" aria-modal="true" aria-labelledby="task-modal-title">
          <header class="modal-heading">
            <div><h2 id="task-modal-title">{{ selectedVideo.title }}</h2><p>{{ selectedVideo.bvid }}</p></div>
            <button class="close-button" type="button" aria-label="关闭任务详情" @click="selectedVideo = null">×</button>
          </header>
          <div class="detail-actions"><button class="secondary-button" type="button" @click="openEditor(selectedVideo, 'tasks')">配置任务</button><button class="secondary-button" type="button" @click="openEditor(selectedVideo, 'info')">编辑视频</button><button class="danger-button" type="button" @click="deletingVideo = selectedVideo">删除视频</button></div>
          <p v-if="!selectedVideo.tasks.length" class="no-tasks">该视频暂未配置任务。</p>
          <article v-for="(task, index) in selectedVideo.tasks" :key="index" class="task-detail">
            <span class="task-tag">{{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</span>
            <h3>{{ task.title }}</h3>
            <template v-if="task.kind === 'qwen-office'">
              <p>{{ task.intro }}</p>
              <pre>{{ skillMarkdown(task) }}</pre>
            </template>
            <template v-else>
              <p>{{ task.description }}</p>
              <p class="demo-note">链接和提取码由数据提供者填写。</p>
              <div v-for="(link, linkIndex) in task.links" :key="linkIndex" class="drive-link">
                <strong>{{ link.label }}</strong>
                <a :href="link.url" target="_blank" rel="noopener noreferrer">{{ link.url }}</a>
                <span>提取码：{{ link.code || '无' }}</span>
              </div>
            </template>
          </article>
        </section>
      </div>
      <div v-if="editingVideo" class="modal-overlay" @click.self="editingVideo = null">
        <section class="task-modal editor-modal" role="dialog" aria-modal="true" aria-labelledby="editor-modal-title">
          <header class="modal-heading">
            <div><h2 id="editor-modal-title">{{ editorMode === 'tasks' ? '配置任务' : '编辑视频' }}</h2><p>{{ editingVideo.title }} · {{ editingVideo.bvid }}</p></div>
            <button class="close-button" type="button" aria-label="关闭编辑" @click="editingVideo = null">×</button>
          </header>
          <form class="add-form" novalidate @submit.prevent="saveEditor">
            <template v-if="editorMode === 'info'">
              <p class="identity-note">BV 号 {{ editingVideo.bvid }} · UP 主 {{ creatorNames.get(editingVideo.uid) ?? editingVideo.uid }}（{{ editingVideo.uid }}）</p>
              <label>视频标题<input v-model="draftInfo.title" required></label>
              <label>分类<input v-model="draftInfo.category" required></label>
            </template>
            <template v-else>
              <p v-if="!draftTasks.length" class="identity-note">暂未配置任务。可添加任务，或保存为空以恢复待配置状态。</p>
              <fieldset v-for="(task, index) in draftTasks" :key="index" class="task-editor">
                <legend>任务 {{ index + 1 }} · {{ task.kind === 'qwen-office' ? '千问办公 Skill' : '网盘分享' }}</legend>
                <button class="danger-button remove-task" type="button" @click="draftTasks.splice(index, 1)">删除此任务</button>
                <label>任务标题<input v-model="task.title" required></label>
                <template v-if="task.kind === 'qwen-office'">
                  <label>简介<textarea v-model="task.intro" rows="2" required></textarea></label>
                  <label>Skill name<input v-model="task.skillName" required></label>
                  <label>Skill description<textarea v-model="task.skillDescription" rows="2" required></textarea></label>
                  <label>执行指引<textarea v-model="task.instruction" rows="5" required></textarea></label>
                </template>
                <template v-else>
                  <label>资料描述<textarea v-model="task.description" rows="3" required></textarea></label>
                  <fieldset v-for="(link, linkIndex) in task.links" :key="linkIndex" class="link-editor">
                    <legend>网盘链接 {{ linkIndex + 1 }}</legend>
                    <label>链接名称<input v-model="link.label" required></label>
                    <label>URL<input v-model="link.url" type="url" placeholder="https://" required></label>
                    <label>提取码（选填）<input v-model="link.code"></label>
                    <button class="danger-button" type="button" @click="task.links.splice(linkIndex, 1)">删除链接</button>
                  </fieldset>
                  <button class="secondary-button" type="button" @click="task.links.push({ label: '', url: '', code: '' })">添加网盘链接</button>
                </template>
              </fieldset>
              <div class="task-add-actions"><button class="secondary-button" type="button" @click="addTask('qwen-office')">添加千问办公 Skill</button><button class="secondary-button" type="button" @click="addTask('cloud-drive')">添加网盘分享</button></div>
            </template>
            <p v-if="editorError" class="form-error" role="alert">{{ editorError }} <button type="button" @click="refresh">刷新数据并重新编辑</button></p>
            <div class="form-actions editor-actions"><button class="secondary-button" type="button" @click="editingVideo = null">取消</button><button class="primary-button" type="submit">保存</button></div>
          </form>
        </section>
      </div>
      <div v-if="deletingVideo" class="modal-overlay" @click.self="deletingVideo = null">
        <section class="task-modal delete-modal" role="dialog" aria-modal="true" aria-labelledby="delete-modal-title" aria-describedby="delete-modal-description">
          <header class="modal-heading"><h2 id="delete-modal-title">删除视频</h2><button class="close-button" type="button" aria-label="关闭删除确认" @click="deletingVideo = null">×</button></header>
          <p id="delete-modal-description" class="delete-description">确认删除“{{ deletingVideo.title }}”（{{ deletingVideo.bvid }}）及其任务？此操作无法撤销。</p>
          <p v-if="error" class="form-error" role="alert">{{ error }} <button @click="refresh">刷新数据</button></p>
          <div class="form-actions"><button class="secondary-button" type="button" @click="deletingVideo = null">取消</button><button class="danger-button" type="button" @click="confirmDelete">确认删除</button></div>
        </section>
      </div>
      </fieldset>
    </Teleport>
  </main>
</template>

<style scoped>
.videos-page { max-width: 1560px; margin: 0 auto; }
h1, h2, p { margin: 0; }
.page-heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 25px; }
h1 { color: #383d4b; font-size: 24px; font-weight: 650; letter-spacing: -.5px; }
.page-heading p { margin-top: 7px; color: #969ba7; font-size: 12px; }
.demo-badge { padding: 5px 9px; border-radius: 5px; color: #c57893; background: #fff0f5; font-size: 10px; white-space: nowrap; }
.panel { min-width: 0; padding: 23px 24px; border: 1px solid #eceef3; border-radius: 11px; background: white; }
.filters { display: flex; flex-wrap: wrap; align-items: flex-end; gap: 13px; padding-bottom: 22px; border-bottom: 1px solid #f0f1f5; }
.select-control { display: flex; min-width: 220px; flex-direction: column; gap: 7px; color: #888f9e; font-size: 10px; }
.select-control select { min-height: 37px; padding: 0 31px 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; outline: none; color: #555b69; background: white; font-size: 11px; }
.select-control select:focus, .search-control:focus-within { border-color: #e49ab0; box-shadow: 0 0 0 3px #fceef3; }
.search-control { display: flex; box-sizing: border-box; width: min(100%, 300px); min-height: 37px; align-items: center; gap: 8px; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: #a7adba; }
.search-icon { font-size: 19px; line-height: 1; transform: rotate(-20deg); }
.search-control input { width: 100%; min-width: 0; border: 0; outline: 0; color: #4b5060; background: transparent; font: inherit; font-size: 11px; }
.search-control input::placeholder { color: #b0b6c1; }
.search-control button { border: 0; padding: 0; color: #a2a8b3; background: transparent; cursor: pointer; font-size: 17px; }
.results-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin: 21px 0 14px; }
.results-heading h2 { color: #484d5a; font-size: 13px; font-weight: 600; }
.results-heading > span { color: #9ea4b0; font-size: 10px; }
.results-heading strong { color: #e07898; font-size: 12px; font-weight: 600; }
.table-wrap { overflow-x: auto; }
table { width: 100%; border-collapse: collapse; text-align: left; white-space: nowrap; }
th { padding: 12px 13px; color: #949ba9; background: #f8f9fb; font-size: 10px; font-weight: 400; }
th:first-child { min-width: 300px; }
td { padding: 14px 13px; border-bottom: 1px solid #f0f1f5; color: #737b8b; font-size: 10px; }
tbody tr:last-child td { border-bottom: 0; }
.video-cell { display: flex; align-items: center; gap: 11px; }
.video-number { display: flex; width: 36px; height: 36px; flex: none; align-items: center; justify-content: center; flex-direction: column; gap: 1px; border-radius: 8px; color: #d87d99; background: #fff2f6; font-size: 8px; }
.video-number span { font-size: 13px; line-height: 1; }
.video-info { display: flex; min-width: 0; flex-direction: column; gap: 5px; }
.video-info strong { max-width: 340px; overflow: hidden; color: #4d5260; font-size: 10px; font-weight: 550; text-overflow: ellipsis; }
.video-info > span { color: #a6acb8; font-size: 9px; }
.category-tag { padding: 4px 7px; border-radius: 4px; color: #82899a; background: #f4f5f8; font-size: 9px; }
.status-tag { display: inline-flex; align-items: center; gap: 5px; padding: 4px 7px; border-radius: 4px; font-size: 9px; }
.status-tag i { width: 5px; height: 5px; border-radius: 50%; }
.status-tag.ready { color: #5e9c7c; background: #eff8f2; }.status-tag.ready i { background: #79bd98; }
.status-tag.pending { color: #bd9560; background: #fff7eb; }.status-tag.pending i { background: #e3b970; }
.task-tags { display: flex; flex-wrap: wrap; gap: 5px; }
.task-tag { display: inline-block; padding: 4px 7px; border-radius: 4px; color: #ac5875; background: #fff0f5; font-size: 10px; }
.view-button { border: 0; padding: 6px 9px; border-radius: 5px; color: #c6537b; background: #fff0f5; cursor: pointer; font-size: 10px; }
.modal-overlay { position: fixed; z-index: 9999; inset: 0; display: flex; align-items: center; justify-content: center; padding: 20px; background: rgba(32, 36, 47, .5); }
.task-modal { box-sizing: border-box; width: min(100%, 680px); max-height: 85vh; overflow-y: auto; padding: 24px; border-radius: 12px; background: white; color: #505767; overflow-wrap: anywhere; }
.primary-button, .secondary-button { border: 0; border-radius: 6px; padding: 9px 14px; cursor: pointer; font: inherit; font-size: 12px; }
.primary-button { color: white; background: #e77d9d; white-space: nowrap; }
.secondary-button { color: #717989; background: #f4f5f8; }
.add-form { display: grid; gap: 12px; padding-top: 16px; }
.add-form label { display: grid; gap: 6px; color: #555b69; font-size: 12px; }
.add-form input, .add-form textarea { box-sizing: border-box; width: 100%; min-width: 0; padding: 9px; border: 1px solid #e8eaf0; border-radius: 6px; color: #4b5060; background: white; font: inherit; }
.add-form textarea { resize: vertical; min-height: 70px; }
.add-form input:focus, .add-form textarea:focus { outline: 2px solid #e49ab0; outline-offset: 1px; }
.row-actions, .detail-actions, .task-add-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.row-actions { max-width: 250px; }
.detail-actions { margin-top: 16px; }
.danger-button { border: 0; border-radius: 6px; padding: 8px 10px; color: #b83f54; background: #fff0f1; font: inherit; font-size: 12px; cursor: pointer; }
.task-editor, .link-editor { display: grid; min-width: 0; gap: 12px; margin: 0; padding: 14px; border: 1px solid #e8eaf0; border-radius: 8px; }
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
.form-error { color: #d45f76; font-size: 12px; }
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
.drive-link a { color: #c6537b; overflow-wrap: anywhere; }
.empty-state { display: flex; min-height: 275px; align-items: center; justify-content: center; flex-direction: column; text-align: center; }
.empty-icon { display: grid; width: 54px; height: 54px; place-items: center; margin-bottom: 14px; border-radius: 15px; color: #d69bb0; background: #fbf3f7; font-size: 23px; }
.empty-state h2 { color: #757d8c; font-size: 13px; font-weight: 500; }
.empty-state p { margin-top: 7px; color: #a7adba; font-size: 10px; }
.clear-button { margin-top: 14px; border: 0; padding: 7px 10px; border-radius: 5px; color: #df7897; background: #fff0f5; cursor: pointer; font-size: 10px; }
@media (max-width: 600px) { h1 { font-size: 22px; } .panel { padding: 18px 14px; } .filters { align-items: stretch; flex-direction: column; } .select-control, .search-control { width: 100%; min-width: 0; } }
</style>

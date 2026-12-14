<script setup lang="ts">
import { computed, ref } from 'vue'
import { request } from '../utils/api'
import { errorMessage, loadWorkData, loading } from '../utils/demo'
import { batchImportIds, mergeBatchResults, type BatchItem } from '../utils/growth'
import { watchToast } from '../utils/toast'

const emit = defineEmits<{ busy: [value: boolean] }>()
const props = defineProps<{ disabled?: boolean; embedded?: boolean }>()
const opened = ref(props.embedded ?? false)
const text = ref('')
const rows = ref<BatchItem[]>([])
const selected = ref<string[]>([])
const busy = ref(false)
const error = ref('')
watchToast(error, 'error')
const active = ref('')
const phase = ref<'preview' | 'import'>('preview')
const labels = { new: '待导入', exists: '已存在（跳过）', imported: '已导入', error: '失败' }
const importIds = computed(() => batchImportIds(rows.value, selected.value))
const failed = computed(() => rows.value.filter(row => row.status === 'error').map(row => row.bvid))
function setBusy(value: boolean) { busy.value = value; emit('busy', value) }
function reset() { rows.value = []; selected.value = []; error.value = ''; phase.value = 'preview' }
async function preview() {
  if (busy.value) return
  reset()
  if (!text.value.trim()) { error.value = '请粘贴包含 BV 号的文本。'; return }
  setBusy(true)
  try {
    rows.value = (await request<{ items: BatchItem[] }>('/work/videos/batch-preview', 'POST', { text: text.value })).items
    selected.value = rows.value.filter(row => row.status === 'new').map(row => row.bvid)
    if (!rows.value.length) error.value = '没有识别到有效 BV 号。批量导入需要 BV 号或含 BV 号的链接，短链可使用单视频导入。'
  } catch (cause) { error.value = errorMessage(cause) }
  finally { setBusy(false) }
}
async function run(ids: string[], mode: 'preview' | 'import') {
  if (busy.value || !ids.length) return
  setBusy(true)
  error.value = ''
  phase.value = mode
  try {
    for (const bvid of ids) {
      active.value = bvid
      try {
        const result = await request<{ items: BatchItem[] }>(`/work/videos/batch-${mode}`, 'POST', mode === 'preview' ? { text: bvid } : { bvids: [bvid] })
        const item = result.items.find(row => row.bvid === bvid)
        if (!item) throw new Error('服务器未返回该视频的处理结果，请重试。')
        rows.value = mergeBatchResults(rows.value, [item])
        if (item.status === 'new' && !selected.value.includes(bvid)) selected.value.push(bvid)
      } catch (cause) {
        rows.value = mergeBatchResults(rows.value, [{ bvid, status: 'error', title: '', owner_name: '', error: errorMessage(cause) }])
      }
    }
    selected.value = batchImportIds(rows.value, selected.value)
    if (mode === 'import') {
      try { await loadWorkData() }
      catch (cause) { error.value = `处理结果已保留，刷新列表失败。${errorMessage(cause)}` }
    }
  } finally { active.value = ''; setBusy(false) }
}
</script>

<template>
  <section class="batch-panel" :class="{ embedded }" aria-label="批量 BV 导入">
    <header><div><h2 v-if="!embedded">批量 BV 导入</h2><p>粘贴文本，预览后勾选确认导入，最多 100 个唯一 BV 号。</p></div><button v-if="!embedded" type="button" :disabled="busy || disabled || loading" :aria-expanded="opened" @click="opened = !opened">{{ opened ? '收起面板' : '展开批量导入' }}</button></header>
    <div v-if="opened" class="batch-content">
      <label>BV 号或包含 BV 号的文本<textarea v-model="text" :disabled="busy || disabled || loading" maxlength="30000" rows="4" placeholder="每行一个或粘贴多条视频链接" @input="reset"></textarea></label>
      <div class="actions"><button type="button" :disabled="busy || disabled || loading" @click="preview">读取批量预览</button><button type="button" :disabled="busy || disabled || loading || !importIds.length" @click="run(importIds, 'import')">确认导入选中项（{{ importIds.length }}）</button><button v-if="failed.length" type="button" :disabled="busy || disabled || loading" @click="run(failed, 'preview')">重试全部失败项（{{ failed.length }}）</button></div>
      <p v-if="busy" role="status">{{ active ? `正在${phase === 'import' ? '导入' : '预览'} ${active}` : '正在读取批量预览…' }}，请勿离开页面。</p>
      <div v-if="rows.length" class="table-wrap"><table><thead><tr><th>选择</th><th>BV 号</th><th>标题 / 作者</th><th>状态</th><th>失败原因 / 操作</th></tr></thead><tbody><tr v-for="row in rows" :key="row.bvid"><td><input v-model="selected" type="checkbox" :value="row.bvid" :disabled="busy || disabled || loading || row.status !== 'new'" :aria-label="`选择 ${row.bvid}`"></td><td>{{ row.bvid }}</td><td>{{ row.title || '—' }}<small>{{ row.owner_name }}</small></td><td>{{ active === row.bvid ? '处理中…' : labels[row.status] }}</td><td><template v-if="row.status === 'error'"><span class="error">{{ row.error }}</span> <button type="button" :disabled="busy || disabled || loading" @click="run([row.bvid], 'preview')">重试此项</button></template><span v-else>—</span></td></tr></tbody></table></div>
    </div>
  </section>
</template>

<style scoped>
.batch-panel { padding: 23px 24px; margin-bottom: 20px; border: 1px solid #eceef3; border-radius: 11px; background: white; color: #505767; font-size: 12px; }
.batch-panel.embedded { padding: 0; margin: 0; border: 0; } .embedded header p { margin: 0; }
.embedded textarea { border: 1px solid #81969d; border-radius: 4px; }.embedded button { border: 2px solid #171717; border-radius: 5px; color: #171717; background: #fff; box-shadow: 2px 2px #171717; font-weight: 700; }.embedded .actions button:nth-child(2) { background: #ffef00; }
header, .actions { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; } h2 { margin: 0; font-size: 15px; } p { color: #737b8b; line-height: 1.7; } .actions { justify-content: flex-start; }
.batch-content { display: grid; gap: 14px; margin-top: 16px; } label { display: grid; gap: 8px; } textarea { width: 100%; box-sizing: border-box; resize: vertical; padding: 10px; border: 1px solid #e8eaf0; border-radius: 6px; color: #4b5060; font: inherit; }
button { border: 0; border-radius: 6px; padding: 9px 14px; color: #5898ac; background: #f0fbff; cursor: pointer; font: inherit; } button:disabled { opacity: .5; cursor: not-allowed; }
.table-wrap { overflow: auto; max-height: 480px; } table { width: 100%; text-align: left; border-collapse: collapse; } th, td { padding: 12px; border-bottom: 1px solid #f0f1f5; } th { background: #f8f9fb; } small { display: block; margin-top: 6px; color: #9299a6; } .error { color: #3f9bb8; }
</style>

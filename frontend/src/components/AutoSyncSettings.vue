<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { request } from '../utils/api'
import { showToast } from '../utils/toast'
import AutoSyncAccountCard from './AutoSyncAccountCard.vue'
import { syncAccountFraction } from '../utils/autoSyncProgress'

interface Config { enabled: boolean; account_interval_hours: number; video_interval_hours: number; spacing_seconds: number; latest_limit: number; existing_limit: number; next_run: string | null; running: boolean }
interface Details { profile?: string; latest?: string; history?: string; refreshed?: number; imported_or_updated?: number; history_reused?: number; history_limit?: number; scope?: string; source?: string; requested_by_name?: string; stage?: string; current_bvid?: string | null; done?: number; total?: number | null; latest_done?: number; latest_total?: number | null; existing_done?: number; existing_total?: number | null; errors?: {step: string; bvid?: string; message: string}[] }
interface Run { id: string; space: string; creator_uid: string; creator_name: string; owner_id: string | null; owner_name: string | null; status: string; created_at: string; finished_at: string | null; details: Details }
interface Account { id: string; space: string; creator_uid: string; creator_name: string; owner_id: string | null; owner_name: string | null; video_count: number; next_due_at: string | null; status: string; position: number | null; cycle_id: string | null; details: Details; last_status: string | null; last_finished_at: string | null; task_updated_at: string | null; manual: {status: string; scope: string; details: Details; updated_at: string} | null }
interface Cycle { id: string; status: string; created_at: string; finished_at: string | null }
interface CycleResponse { cycle: Cycle | null; counts: Record<string, number>; total: number }
interface AuditResponse { config: Config; runs: Run[]; total: number }
const config = ref<Config>({enabled: false, account_interval_hours: 12, video_interval_hours: 24, spacing_seconds: 60, latest_limit: 5, existing_limit: 10, next_run: null, running: false})
const runs = ref<Run[]>([])
const busy = ref(false)
const cycle = ref<CycleResponse>({cycle: null, counts: {}, total: 0})
const accounts = ref<Account[]>([])
const accountSearch = ref('')
const taskFilter = ref('all')
const visibleAccounts = computed(() => accounts.value.filter(account => {
  const keyword = accountSearch.value.trim().toLowerCase()
  const matches = !keyword || `${account.creator_name} ${account.creator_uid} ${account.owner_name ?? ''}`.toLowerCase().includes(keyword)
  const active = account.status === 'running' || account.manual?.status === 'running'
  const failed = ['partial', 'interrupted', 'failed'].includes(account.status === 'waiting' ? account.last_status ?? '' : account.status) || ['partial', 'interrupted', 'failed'].includes(account.manual?.status ?? '')
  return matches && (taskFilter.value === 'all' || (taskFilter.value === 'running' ? active : taskFilter.value === 'failed' ? failed : account.status === 'pending'))
}).sort((a, b) => Number(b.status === 'running' || b.manual?.status === 'running') - Number(a.status === 'running' || a.manual?.status === 'running')))
const savedEnabled = ref(false)
const savedHistoryLimit = ref(10)
const manualSubmitting = ref<Record<string, boolean>>({})
const auditTotal = ref(0)
const auditPage = ref(1)
const pageSize = 20
const auditPages = computed(() => Math.max(1, Math.ceil(auditTotal.value / pageSize)))
const finishedCount = computed(() => ['success', 'partial', 'interrupted', 'skipped'].reduce((sum, key) => sum + (cycle.value.counts[key] ?? 0), 0))
const cyclePercent = computed(() => {
  if (!cycle.value.total) return 0
  const running = accounts.value.filter(account => account.cycle_id === cycle.value.cycle?.id && account.status === 'running')
    .reduce((sum, account) => sum + syncAccountFraction(account.details, savedHistoryLimit.value), 0)
  const percentage = Math.floor(Math.min(1, (finishedCount.value + running) / cycle.value.total) * 100)
  return finishedCount.value < cycle.value.total ? Math.min(99, percentage) : percentage
})
let timer: ReturnType<typeof setInterval> | undefined
let sequence = 0
let disposed = false
let polling = false
let pollErrorShown = false
function stageLabel(value?: string) {
  return ({ok: '成功', failed: '失败', partial: '部分失败', running: '处理中', interrupted: '中断', skipped: '跳过', pending: '等待中', not_requested: '未执行'} as Record<string, string>)[value ?? 'pending'] ?? value
}
function stepLabel(value: string) {
  return ({profile: '账号资料', latest: '最新视频', latest_video: '最新视频详情', video: '已有视频', scheduler: '调度'} as Record<string, string>)[value] ?? value
}
async function load(includeConfig = false) {
  const requestSequence = ++sequence
  const [audit, nextCycle, inventory] = await Promise.all([
    request<AuditResponse>(`/system/auto-sync?page=${auditPage.value}&page_size=${pageSize}`),
    request<CycleResponse>('/system/auto-sync/cycle?page_size=1'),
    request<{items: Account[]}>('/system/auto-sync/accounts'),
  ])
  if (requestSequence !== sequence) return
  if (includeConfig) config.value = audit.config
  else { config.value.running = audit.config.running; config.value.next_run = audit.config.next_run }
  savedEnabled.value = audit.config.enabled
  savedHistoryLimit.value = audit.config.existing_limit
  if (!includeConfig) config.value.enabled = audit.config.enabled
  runs.value = audit.runs
  auditTotal.value = audit.total
  cycle.value = nextCycle
  accounts.value = inventory.items
}
async function refresh() {
  busy.value = true
  try { await load() } catch (error) { showToast(error instanceof Error ? error.message : '读取同步状态失败', 'error') }
  finally { busy.value = false }
}
async function changeAuditPage(page: number) {
  auditPage.value = page
  await refresh()
}
async function runManual(account: Account, scope: 'all' | 'profile' | 'latest' | 'history') {
  const key = `${account.space}-${account.id}`
  if (manualSubmitting.value[key]) return
  manualSubmitting.value = {...manualSubmitting.value, [key]: true}
  let queued = false
  try {
    await request(`/system/auto-sync/accounts/${account.space}/${account.id}/run`, 'POST', {scope})
    queued = true
    showToast(`${account.creator_name} 的手动同步已加入队列`, 'success')
    await load()
  } catch (error) {
    const message = error instanceof Error ? error.message : '请求失败'
    showToast(queued ? `任务已加入队列，刷新状态失败。${message}` : message, 'error')
  } finally { manualSubmitting.value = {...manualSubmitting.value, [key]: false} }
}
async function save() {
  busy.value = true
  let saved = false
  try {
    const {enabled, account_interval_hours, video_interval_hours, spacing_seconds, latest_limit, existing_limit} = config.value
    await request('/system/auto-sync', 'PUT', {enabled, account_interval_hours, video_interval_hours, spacing_seconds, latest_limit, existing_limit})
    saved = true
    savedEnabled.value = enabled
    await load(true)
    showToast('定期同步设置已保存', 'success')
  } catch (error) {
    if (!saved) config.value.enabled = savedEnabled.value
    const message = error instanceof Error ? error.message : '请求失败'
    showToast(saved ? `设置已保存，刷新状态失败。${message}` : `保存失败。${message}`, 'error')
  }
  finally { busy.value = false }
}
async function resetSchedule() {
  busy.value = true
  let reset = false
  try {
    await request('/system/auto-sync/reset', 'POST')
    reset = true
    await load()
    showToast('同步时间已从当前时间重新计算', 'success')
  } catch (error) {
    const message = error instanceof Error ? error.message : '请求失败'
    showToast(reset ? `同步时间已重置，刷新状态失败。${message}` : `重置失败。${message}`, 'error')
  } finally { busy.value = false }
}
onMounted(async () => {
  busy.value = true
  try { await load(true) } catch (error) { showToast(error instanceof Error ? error.message : '读取同步设置失败', 'error') }
  finally { busy.value = false }
  if (!disposed) timer = setInterval(async () => {
    if (busy.value || polling) return
    polling = true
    try { await load(); pollErrorShown = false }
    catch (error) {
      if (!pollErrorShown && !disposed) {
        showToast(`同步状态刷新失败。${error instanceof Error ? error.message : '请求失败'}`, 'error')
        pollErrorShown = true
      }
    } finally { polling = false }
  }, 5000)
})
onBeforeUnmount(() => { disposed = true; if (timer) clearInterval(timer); sequence++ })
</script>

<template>
  <section class="sync-settings">
    <header class="sync-header"><div><span class="section-kicker">自动任务</span><h2>定期同步</h2><p>按顺序同步账号资料、新视频和历史视频。</p></div><button type="button" class="refresh-button" :disabled="busy" @click="refresh">刷新状态</button></header>
    <form class="settings-form" @submit.prevent="save">
      <label class="switch"><input v-model="config.enabled" type="checkbox" :disabled="busy" @change="save">启用定期同步 <small>（切换后自动保存）</small></label>
      <div class="fields">
        <label>每个账号间隔（小时）<input v-model.number="config.account_interval_hours" type="number" min="1" max="168" required></label>
        <label>账号之间间隔（秒）<input v-model.number="config.spacing_seconds" type="number" min="10" max="3600" required></label>
        <label>每次拉取最新视频数<input v-model.number="config.latest_limit" type="number" min="1" max="20" required></label>
        <label>最近历史视频数<input v-model.number="config.existing_limit" type="number" min="0" max="2147483647" required><small>统一适用于所有账号，填 0 则跳过历史视频</small></label>
      </div>
      <div class="settings-footer"><p>账号依次同步，历史视频数量统一设置。重置时按已保存的账号间隔重新计时，并跳过本轮尚未开始的定期任务。</p><div class="settings-actions"><button type="button" :disabled="busy" title="重置所有账号的定期同步时间，正在执行的任务和手动任务不受影响" @click="resetSchedule">重置同步</button><button type="submit" class="save-button" :disabled="busy">保存设置</button></div></div>
    </form>
    <div class="sync-columns">
    <div class="audit task-panel"><h3>周期任务清单</h3>
      <div class="cycle-overview">
        <div class="cycle-heading"><div><strong>本轮总进度</strong><span>已处理 {{ finishedCount }} / {{ cycle.total }} 个账号</span></div><b>{{ cyclePercent }}<small>%</small></b></div>
        <progress :value="cyclePercent" max="100" :aria-label="`本轮总进度 ${cyclePercent}%，已处理 ${finishedCount} / ${cycle.total} 个账号`"></progress>
        <div class="progress-summary"><span>等待 {{ cycle.counts.pending ?? 0 }}</span><span>进行中 {{ cycle.counts.running ?? 0 }}</span><span>成功 {{ cycle.counts.success ?? 0 }}</span><span>部分失败 {{ cycle.counts.partial ?? 0 }}</span><span>中断 {{ cycle.counts.interrupted ?? 0 }}</span><span>跳过 {{ cycle.counts.skipped ?? 0 }}</span></div>
        <p v-if="cycle.cycle">{{ cycle.cycle.status === 'running' ? (config.enabled ? '本轮进行中' : '本轮已暂停') : '最近一轮已结束' }} · {{ new Date(cycle.cycle.created_at).toLocaleString('zh-CN') }}<span v-if="cycle.cycle.finished_at"> 至 {{ new Date(cycle.cycle.finished_at).toLocaleString('zh-CN') }}</span></p>
        <p v-else>{{ savedEnabled ? '尚未创建轮次，正在等待调度。' : '定期同步已关闭。' }}</p>
      </div>
      <p class="list-hint">临时网络错误会在 10、20、40 秒后重试，自动尝试可用代理并保留失败节点冷却。每 5 秒更新状态。</p>
      <div class="task-filters"><input v-model="accountSearch" type="search" placeholder="搜索账号、UID 或所属用户" aria-label="搜索周期任务"><select v-model="taskFilter" aria-label="任务状态筛选"><option value="all">全部任务</option><option value="running">正在执行</option><option value="pending">等待执行</option><option value="failed">需要处理</option></select><span>{{ visibleAccounts.length }} / {{ accounts.length }} 个账号</span></div>
      <div v-if="accounts.length" class="task-list" tabindex="0" aria-label="周期任务清单，可滚动查看">
        <div class="notebook-sheet">
          <div class="sheet-margin" aria-hidden="true"><i></i><i></i><i></i></div>
          <div class="sheet-content"><div class="sheet-title"><strong>同步待办</strong><span>{{ accounts.length }} 个账号</span></div>
            <p v-if="!visibleAccounts.length">没有符合筛选条件的任务。</p>
            <AutoSyncAccountCard v-for="account in visibleAccounts" :key="`${account.space}-${account.id}`"
              :account="account" :history-limit="savedHistoryLimit" :submitting="!!manualSubmitting[`${account.space}-${account.id}`]"
              @sync="runManual(account, $event)" />
          </div>
        </div>
      </div><p v-else>暂无可同步账号。添加工作空间或对标账号后会显示在这里。</p>
    </div>
    <div class="audit audit-panel"><h3>同步审计记录</h3><p>{{ config.running ? '当前正在同步' : '当前空闲' }}<span v-if="config.enabled && config.next_run"> · 下一次检查 {{ new Date(config.next_run).toLocaleString('zh-CN') }}</span></p>
      <div v-if="runs.length" class="table-wrap"><table><thead><tr><th>时间</th><th>账号</th><th>状态</th><th>结果</th></tr></thead><tbody><tr v-for="run in runs" :key="run.id"><td>开始 {{ new Date(run.created_at).toLocaleString('zh-CN') }}<small v-if="run.finished_at">结束 {{ new Date(run.finished_at).toLocaleString('zh-CN') }}</small></td><td>{{ run.space === 'work' ? '工作空间' : '对标' }} · {{ run.creator_name }}<small>{{ run.details.source === 'manual' ? `手动 · ${run.details.requested_by_name ?? '管理员'}` : '定期同步' }}</small><small>UID {{ run.creator_uid }}</small><small v-if="run.owner_id">所属用户 {{ run.owner_name }}（{{ run.owner_id }}）</small></td><td>{{ run.status === 'success' ? '完成' : run.status === 'running' ? '进行中' : run.status === 'partial' ? '部分失败' : '中断' }}</td><td>资料 {{ stageLabel(run.details.profile) }} · 新视频 {{ stageLabel(run.details.latest) }} · 历史视频 {{ stageLabel(run.details.history) }}<small>新视频写入 {{ run.details.imported_or_updated ?? 0 }} 条 · 历史单独更新 {{ run.details.refreshed ?? 0 }} 条 · 复用 {{ run.details.history_reused ?? 0 }} 条</small><details v-if="run.details.errors?.length"><summary>查看 {{ run.details.errors.length }} 条失败</summary><ul><li v-for="(item, index) in run.details.errors" :key="index">{{ stepLabel(item.step) }} {{ item.bvid }} · {{ item.message }}</li></ul></details></td></tr></tbody></table></div><p v-else>暂无记录。</p>
      <nav class="pagination" aria-label="审计记录分页"><button type="button" :disabled="busy || auditPage <= 1" @click="changeAuditPage(auditPage - 1)">上一页</button><span>第 {{ auditPage }} / {{ auditPages }} 页 · 共 {{ auditTotal }} 条</span><button type="button" :disabled="busy || auditPage >= auditPages" @click="changeAuditPage(auditPage + 1)">下一页</button></nav>
    </div>
    </div>
  </section>
</template>

<style scoped>
.sync-settings { padding: 24px; border: 2px solid #171717; border-radius: 9px; background: #fff; box-shadow: 4px 4px #171717; color: #171717; font-size: 12px; }
.sync-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 13px 15px; border: 2px solid #171717; border-radius: 6px; background: #e1f6ff; }
.section-kicker { display: inline-block; margin-bottom: 5px; padding: 2px 7px; border: 1px solid #171717; border-radius: 3px; background: #ffef00; font-size: 10px; font-weight: 800; }
h2, h3 { margin: 0; color: #171717; } h2 { font-size: 16px; font-weight: 800; line-height: 1.4; } h3 { font-size: 14px; font-weight: 800; line-height: 1.4; }
p { color: #536a74; line-height: 1.6; } .sync-header p { margin: 3px 0 0; }
button { flex-shrink: 0; padding: 7px 10px; border: 2px solid #171717; border-radius: 4px; background: #fff; box-shadow: 2px 2px #171717; color: #171717; font: inherit; font-weight: 750; cursor: pointer; } button:hover:not(:disabled) { background: #dff5fd; } button:disabled { opacity: .5; cursor: not-allowed; }
.settings-form { margin-top: 16px; padding: 15px; border: 1px solid #b9cbd1; border-radius: 5px; background: #f8fbfc; }
.switch { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; color: #171717; font-size: 12px; font-weight: 800; }.switch small { color: #667b85; font-size: 11px; font-weight: 500; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin-top: 15px; }.fields label { display: grid; align-content: start; gap: 6px; color: #48575e; font-weight: 700; }.fields input { width: 100%; min-width: 0; padding: 8px; border: 1px solid #80949c; border-radius: 4px; background: #fff; color: #171717; font: inherit; }.fields small { color: #667b85; font-size: 10px; font-weight: 500; line-height: 1.4; }
.settings-footer { display: flex; align-items: flex-end; justify-content: space-between; gap: 12px; margin-top: 12px; }.settings-footer p { margin: 0; }.settings-actions { display: flex; flex-wrap: wrap; gap: 8px; }.save-button { background: #ffef00; }
.sync-columns { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: stretch; gap: 16px; margin-top: 18px; }
.sync-columns {grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);}
.task-filters {display:flex; align-items:center; flex-wrap:wrap; gap:10px; margin:12px 0;}
.task-filters input,.task-filters select {padding:8px; border:var(--outline); border-radius:4px; background:white; color:var(--ink); font:inherit; min-width:0;}
.task-filters input {flex:1; min-width:160px;}
.sheet-margin {display:none;}
.sheet-content {padding:14px;}
.audit { min-width: 0; padding: 14px; border: 1px solid #b9cbd1; border-radius: 5px; background: #fff; }.audit > h3 { display: flex; align-items: center; gap: 8px; }.audit > h3::before { content: ''; flex: none; width: 10px; height: 10px; border: 1.5px solid #171717; border-radius: 2px; background: #ffef00; }.audit > p { margin: 9px 0; }
.cycle-overview { margin-top: 10px; padding: 11px 12px; border: 2px solid #171717; border-radius: 5px; background: #e1f6ff; }.cycle-heading { display: flex; align-items: center; justify-content: space-between; gap: 10px; }.cycle-heading div { display: grid; gap: 2px; }.cycle-heading strong { font-size: 13px; }.cycle-heading span, .cycle-overview p { color: #536a74; font-size: 11px; }.cycle-heading b { font-size: 21px; line-height: 1; }.cycle-heading b small { font-size: 11px; }.cycle-overview > progress { margin: 8px 0 7px; height: 10px; }.cycle-overview p { margin: 6px 0 0; line-height: 1.4; }.progress-summary { display: flex; flex-wrap: wrap; gap: 2px 10px; }.progress-summary span { color: #536a74; font-size: 11px; }.audit > .list-hint { margin: 8px 0; color: #667b85; font-size: 11px; }
progress { display: block; width: 100%; height: 8px; border: 1px solid #171717; border-radius: 4px; appearance: none; background: #fff; overflow: hidden; } progress::-webkit-progress-bar { background: #fff; } progress::-webkit-progress-value { background: #66daff; } progress::-moz-progress-bar { background: #66daff; }
.task-list { max-height: 850px; overflow: auto; padding: 9px 11px 11px 9px; border: 1px solid #cbd9dd; border-radius: 5px; background: var(--paper, #f5f8f9); }
.notebook-sheet { display: flex; min-width: 0; border: 2px solid #171717; border-radius: 4px; background: #fff; box-shadow: 2px 2px #171717; overflow: hidden; }.sheet-margin { display: flex; flex: 0 0 21px; flex-direction: column; align-items: center; gap: 55px; padding-top: 22px; border-right: 1px solid #b9d9e4; background: #e1f6ff; }.sheet-margin i { width: 6px; height: 6px; border: 1px solid #171717; border-radius: 50%; background: #fff; }.sheet-content { flex: 1; min-width: 0; padding: 10px 12px; }.sheet-title { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding-bottom: 6px; border-bottom: 2px solid #171717; }.sheet-title strong { font-size: 13px; }.sheet-title span { color: #667b85; font-size: 10px; }
.table-wrap { overflow-x: auto; } table { width: 100%; border-collapse: collapse; text-align: left; } th, td { padding: 10px 8px; border-bottom: 1px solid #dce7eb; vertical-align: top; overflow-wrap: anywhere; } th { color: #34464e; background: #edf6fa; white-space: nowrap; } td small { display: block; margin-top: 3px; color: #667b85; line-height: 1.5; } details { margin-top: 5px; } li { overflow-wrap: anywhere; }
.audit-panel { display: flex; flex-direction: column; }.audit-panel .table-wrap { max-height: 850px; overflow: auto; }.audit-panel thead th { position: sticky; top: 0; z-index: 1; }.audit-panel .pagination { margin-top: auto; padding-top: 14px; }
.pagination { display: flex; flex-wrap: wrap; align-items: center; justify-content: flex-end; gap: 10px; margin-top: 14px; }.pagination span { color: #536a74; }
@media (max-width: 900px) { .sync-columns { grid-template-columns: minmax(0, 1fr); gap: 14px; }.audit-panel .pagination { margin-top: 14px; padding-top: 0; } }
@media (max-width: 480px) { .sync-settings { padding: 15px; }.sync-header, .settings-footer { align-items: flex-start; flex-direction: column; }.settings-form, .audit { padding: 12px; }.fields { grid-template-columns: repeat(2, minmax(0, 1fr)); }.task-list { padding: 10px 12px 12px 10px; }.pagination { justify-content: flex-start; } }
</style>

<script setup lang="ts">
import { computed } from 'vue'
import { syncAccountFraction, syncSubtaskFraction } from '../utils/autoSyncProgress'

interface Details {
  retry?: {attempt: number; max_attempts: number; next_at: string; step: string; bvid?: string} | null
  retries?: unknown[]
  profile?: string; latest?: string; history?: string; stage?: string; current_bvid?: string | null
  latest_done?: number; latest_total?: number | null; imported_or_updated?: number
  existing_done?: number; existing_total?: number | null; refreshed?: number; history_reused?: number
  history_limit?: number; source?: string; scope?: string; errors?: {step: string; bvid?: string; message: string}[]
}
interface ManualTask { status: string; scope: string; details: Details; updated_at: string }
interface Account {
  id: string; space: string; creator_uid: string; creator_name: string; owner_id: string | null
  owner_name: string | null; video_count: number; next_due_at: string | null; status: string
  position: number | null; details: Details; last_status: string | null; last_finished_at: string | null
  task_updated_at: string | null; manual: ManualTask | null
}
const props = defineProps<{account: Account; historyLimit: number; submitting: boolean}>()
const emit = defineEmits<{sync: [scope: 'all' | 'profile' | 'latest' | 'history']}>()
const manualBusy = computed(() => props.account.manual?.status === 'pending' || props.account.manual?.status === 'running')
const showManual = computed(() => {
  const manual = props.account.manual
  if (!manual || manual.status === 'pending') return false
  if (manual.status === 'running') return true
  if (props.account.status === 'running' || props.account.status === 'pending') return false
  return !props.account.task_updated_at || new Date(manual.updated_at).getTime() > new Date(props.account.task_updated_at).getTime()
})
const hasRun = computed(() => props.account.status !== 'pending' && !!props.account.last_status)
const details = computed<Details>(() => showManual.value ? props.account.manual?.details ?? {} : hasRun.value ? props.account.details : {})
const runLimit = computed(() => details.value.history_limit ?? props.historyLimit)

function statusText(status?: string) {
  return ({waiting: '等待下轮', pending: '等待中', running: '进行中', ok: '已完成', success: '已完成',
    failed: '失败', partial: '部分失败', interrupted: '已中断', skipped: '已跳过', not_requested: '未执行'} as Record<string, string>)[status ?? 'pending'] ?? status
}
const parts = computed(() => {
  const value = details.value
  const latestDone = value.latest_done ?? 0
  const historyDone = value.existing_done ?? 0
  return [
    {key: 'profile', title: '账号资料', status: value.profile, done: value.profile === 'ok' ? 1 : 0, total: 1,
      fraction: syncSubtaskFraction(value.profile, value.profile === 'ok' ? 1 : 0, 1),
      description: value.profile === 'ok' ? '账号信息已更新' : value.profile === 'running' ? '正在获取账号信息' : statusText(value.profile)},
    {key: 'latest', title: '新视频数据', status: value.latest, done: latestDone, total: value.latest_total,
      fraction: syncSubtaskFraction(value.latest, latestDone, value.latest_total), description: `已写入 ${value.imported_or_updated ?? 0} 条`},
    {key: 'history', title: '历史视频数据', status: value.history, done: historyDone, total: value.existing_total,
      fraction: syncSubtaskFraction(value.history, historyDone, value.existing_total, runLimit.value === 0),
      description: runLimit.value === 0 ? '已关闭历史视频同步' : `最近 ${runLimit.value} 条 · 更新 ${value.refreshed ?? 0} · 复用 ${value.history_reused ?? 0}`},
  ]
})
const overall = computed(() => Math.round(syncAccountFraction(details.value, props.historyLimit) * 100))
function mark(status?: string) {
  if (status === 'ok') return '✓'
  if (status === 'failed' || status === 'partial' || status === 'interrupted') return '!'
  if (status === 'skipped') return '–'
  if (status === 'running') return '·'
  return ''
}
function stepLabel(step: string) {
  return ({profile: '账号资料', latest: '新视频', latest_video: '新视频详情', video: '历史视频', scheduler: '调度'} as Record<string, string>)[step] ?? step
}
function syncPart(key: string) {
  if (key === 'profile' || key === 'latest' || key === 'history') emit('sync', key)
}
</script>

<template>
  <article class="account-tasks" :class="{ active: account.status === 'running' }">
    <header class="account-heading">
      <div class="identity"><span class="account-tag" :class="account.space">{{ account.space === 'work' ? '工作空间' : '对标账号' }}</span><h4>{{ account.creator_name }}</h4><span class="uid">UID {{ account.creator_uid }}</span><span v-if="account.owner_name" class="uid">· {{ account.owner_name }}</span></div>
      <div class="account-actions"><span class="state" :class="showManual ? account.manual?.status : account.status">{{ showManual ? `手动${statusText(account.manual?.status)}` : statusText(account.status) }}</span><span v-if="account.manual?.status === 'pending'" class="manual-state">手动排队中</span><button type="button" class="sync-button" :disabled="submitting || manualBusy" :aria-label="`同步 ${account.creator_name} 的全部任务`" @click="emit('sync', 'all')">同步全部</button></div>
    </header>
    <div class="account-meta"><span v-if="account.position != null">本轮第 {{ account.position + 1 }} 个</span><span>本地 {{ account.video_count }} 条</span><span v-if="account.status !== 'running' && account.next_due_at">下次同步 {{ new Date(account.next_due_at).toLocaleString('zh-CN') }}</span></div>
    <p v-if="details.retry" class="retry-notice" role="status">正在等待重试 {{ details.retry.attempt }} / {{ details.retry.max_attempts }} · {{ new Date(details.retry.next_at).toLocaleTimeString('zh-CN') }} 再次尝试可用出口 <span v-if="details.retry.bvid">· {{ details.retry.bvid }}</span></p>
    <p v-else-if="details.retries?.length" class="retry-history">本次已重试 {{ details.retries.length }} 次</p>
    <div class="account-progress"><span>{{ showManual ? '手动任务进度' : account.status === 'waiting' && hasRun ? '上次进度' : '账号进度' }}</span><progress :value="overall" max="100" :aria-label="`账号进度 ${overall}%`"></progress><strong>{{ overall }}%</strong></div>
    <div class="subtasks">
      <div v-for="part in parts" :key="part.key" class="subtask" :class="[part.key, part.status ?? 'pending']">
        <span class="check" aria-hidden="true">{{ mark(part.status) }}</span>
        <div class="subtask-content"><div class="subtask-row"><span class="task-name">{{ part.title }}<small v-if="part.key === 'history' && runLimit > 0"> · 最近 {{ runLimit }} 条</small></span><progress :value="part.fraction * 100" max="100" :aria-label="`${part.title} ${Math.round(part.fraction * 100)}%`"></progress><span class="task-status">{{ statusText(part.status) }}<template v-if="part.total != null"> {{ part.done }}/{{ part.total }}</template></span><button type="button" class="sync-button subtask-sync" :disabled="submitting || manualBusy" :aria-label="`同步 ${account.creator_name} 的${part.title}`" @click="syncPart(part.key)">同步</button></div>
          <p v-if="part.status === 'running'">{{ part.total == null ? '正在获取视频列表' : part.description }}<template v-if="details.current_bvid && ((part.key === 'latest' && details.stage === 'latest_video') || (part.key === 'history' && details.stage === 'existing_video'))"> · 当前 {{ details.current_bvid }}</template></p>
        </div>
      </div>
    </div>
    <details v-if="details.errors?.length" class="errors"><summary>查看 {{ details.errors.length }} 条失败原因</summary><ul><li v-for="(item, index) in details.errors" :key="index">{{ stepLabel(item.step) }} {{ item.bvid }} · {{ item.message }}</li></ul></details>
  </article>
</template>

<style scoped>
.account-tasks { min-width: 0; padding: 10px 0 9px; border-bottom: 1px dashed #bdcfd5; }
.retry-notice {padding:9px 12px; border:1px solid var(--ink); border-radius:4px; background:#fff9b5; color:#614c00; line-height:1.6;}
.retry-history {font-size:11px; color:#586b7d;}
.account-tasks:first-of-type { padding-top: 7px; }
.account-tasks:last-child { padding-bottom: 3px; border-bottom: 0; }
.account-heading, .identity, .account-meta, .account-progress, .subtask-row { display: flex; align-items: center; }
.account-heading { justify-content: space-between; gap: 6px; }
.identity { min-width: 0; flex-wrap: wrap; gap: 3px 6px; }
.identity h4 { margin: 0; color: #171717; font-size: 13px; font-weight: 800; overflow-wrap: anywhere; }
.account-tag { flex-shrink: 0; padding: 1px 5px; border: 1px solid #5b8c9e; border-radius: 3px; background: #dff5fd; color: #17617a; font-size: 10px; font-weight: 750; line-height: 1.5; }
.account-tag.benchmark { border-color: #b7a240; background: #fff6bd; color: #6a5600; }
.uid { color: #697d85; font-size: 10px; overflow-wrap: anywhere; }
.state { flex-shrink: 0; color: #697d85; font-size: 10px; font-weight: 700; white-space: nowrap; }
.state.running { color: #007ca9; }.state.success { color: #30855b; }.state.partial, .state.interrupted { color: #b04e3b; }
.account-actions { display: flex; flex-wrap: wrap; justify-content: flex-end; align-items: center; gap: 4px 6px; min-width: 0; }.manual-state { color: #007ca9; font-size: 10px; font-weight: 700; white-space: nowrap; }.sync-button { flex-shrink: 0; min-height: 22px; padding: 2px 7px; border: 2px solid #171717; border-radius: 3px; background: #ffef00; color: #171717; box-shadow: 1px 1px #171717; font: inherit; font-size: 10px; font-weight: 800; line-height: 1.25; cursor: pointer; transition: transform .12s, box-shadow .12s, background .12s; }.sync-button:hover:not(:disabled) { background: #a9e7fa; }.sync-button:active:not(:disabled) { transform: translate(1px, 1px); box-shadow: none; }.sync-button:disabled { opacity: .5; cursor: not-allowed; box-shadow: none; }.subtask-sync { min-height: 19px; padding: 1px 5px; margin-left: auto; background: #fff; font-size: 9px; }.subtask-sync:hover:not(:disabled) { background: #dff5fd; }
.account-meta { flex-wrap: wrap; gap: 2px 9px; margin-top: 3px; color: #7a8b91; font-size: 10px; line-height: 1.4; }
.account-progress { gap: 6px; margin-top: 6px; color: #435c65; font-size: 11px; font-weight: 700; }
.account-progress progress { width: min(110px, 30%); height: 7px; border: 1px solid #74919b; }
.account-progress strong { color: #171717; font-size: 11px; }
progress { flex: 0 1 78px; min-width: 32px; height: 4px; margin: 0; border: 0; border-radius: 4px; appearance: none; background: #e3edef; overflow: hidden; }
progress::-webkit-progress-bar { background: #e3edef; } progress::-webkit-progress-value { background: #00aeec; } progress::-moz-progress-bar { background: #00aeec; }
.subtasks { margin-top: 4px; }
.subtask { display: flex; align-items: flex-start; gap: 6px; min-width: 0; padding: 3px 0; border-bottom: 1px solid #e9f0f2; }
.subtask:last-child { border-bottom: 0; }
.check { display: grid; flex: 0 0 15px; place-items: center; width: 15px; height: 15px; border: 1.5px solid #171717; border-radius: 2px; background: #fff; color: #171717; font-size: 11px; font-weight: 900; line-height: 1; }
.ok .check { background: #ffef00; }.running .check { background: #a9e7fa; font-size: 18px; }.failed .check, .partial .check, .interrupted .check { background: #ffe4df; }.skipped .check { background: #f3f8fa; color: #667b85; }
.subtask-content { flex: 1; min-width: 0; }.subtask-row { gap: 7px; min-height: 15px; }.task-name { flex: 0 1 auto; color: #263b43; font-size: 11px; font-weight: 700; white-space: nowrap; }.task-name small { color: #73858c; font-size: 10px; font-weight: 500; }.task-status { color: #667b85; font-size: 10px; white-space: nowrap; }
.profile progress::-webkit-progress-value { background: #e6bf32; }.profile progress::-moz-progress-bar { background: #e6bf32; }
.history progress::-webkit-progress-value { background: #55ad82; }.history progress::-moz-progress-bar { background: #55ad82; }
.subtask p { margin: 2px 0 0; color: #667b85; font-size: 10px; line-height: 1.4; overflow-wrap: anywhere; }
.errors { margin-top: 5px; color: #a32630; font-size: 11px; }.errors summary { cursor: pointer; font-weight: 700; }.errors ul { padding-left: 18px; }.errors li { margin-top: 3px; overflow-wrap: anywhere; }
@media (max-width: 480px) { .account-heading { align-items: flex-start; }.subtask-row { flex-wrap: wrap; gap: 2px 6px; }.task-name { white-space: normal; } progress { flex-basis: 55px; } }
</style>

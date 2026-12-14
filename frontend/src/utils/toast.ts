import { readonly, ref, watch, type Ref } from 'vue'
import type { SyncProgress } from './api'

export type ToastKind = 'success' | 'error' | 'info'
export interface ToastItem {
  id: number; kind: ToastKind; message: string
  details?: {label: string; lines: string[]}
  sync?: { done: number; total: number | null; failures: SyncProgress[]; running: boolean; retry?: () => void; refresh?: () => void }
}

const entries = ref<ToastItem[]>([])
let nextId = 0
const timers = new Map<number, ReturnType<typeof setTimeout>>()

export const toasts = readonly(entries)

export function dismissToast(id: number) {
  const timer = timers.get(id)
  if (timer) clearTimeout(timer)
  timers.delete(id)
  entries.value = entries.value.filter(entry => entry.id !== id)
}

export function showToast(message: string, kind: ToastKind = 'info', details?: ToastItem['details'], durationMs?: number) {
  if (!message.trim()) return
  const id = ++nextId
  entries.value = [...entries.value, {id, kind, message, details}]
  if (entries.value.length > 5) {
    const oldest = entries.value.find(entry => !entry.sync?.running)
    if (oldest) dismissToast(oldest.id)
  }
  timers.set(id, setTimeout(() => dismissToast(id), durationMs ?? (kind === 'error' ? 9000 : 4500)))
  return id
}

export function createSyncToast(name: string, actions: {retry?: () => void; refresh?: () => void} = {}) {
  const id = ++nextId
  const failures: SyncProgress[] = []
  let done = 0
  let total: number | null = null
  entries.value = [...entries.value, {id, kind: 'info', message: `${name} · 正在同步`, sync: {done, total, failures: [], running: true}}]
  function update(changes: Partial<ToastItem>) {
    entries.value = entries.value.map(item => item.id === id ? {...item, ...changes} : item)
  }
  return {
    progress(event: SyncProgress) {
      done = event.done
      total = event.total
      if (event.stage === 'detail_failed') failures.push(event)
      const stage = event.stage === 'write' ? '正在写入' : event.stage === 'complete' ? '正在确认结果' : event.stage === 'list_start' ? '正在获取视频列表' : '正在同步'
      update({message: `${name} · ${stage}`, sync: {done, total, failures: [...failures], running: true}})
    },
    finish(count: number) {
      update({kind: 'success', message: `${name} · 已同步 ${count} 条，跳过 ${failures.length} 条`, sync: {done, total, failures: [...failures], running: false}})
      if (!failures.length && entries.value.some(item => item.id === id)) timers.set(id, setTimeout(() => dismissToast(id), 6000))
    },
    fail(cause: unknown) {
      const message = cause instanceof Error ? cause.message : '同步失败'
      update({kind: 'error', message: `${name} · ${message}，请刷新确认服务端结果`, sync: {done, total, failures: [...failures], running: false, ...actions}})
    },
    dismiss() { dismissToast(id) },
  }
}

export function watchToast(source: Ref<string>, kind: ToastKind, options: {clear?: boolean; firstLine?: boolean} = {}) {
  watch(source, value => {
    if (!value) return
    showToast(options.firstLine ? (value.split('\n')[0] || value) : value, kind)
    if (options.clear) source.value = ''
  }, {flush: 'sync'})
}

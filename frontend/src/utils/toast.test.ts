/// <reference types="node" />
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { effectScope, ref } from 'vue'
import { createSyncToast, dismissToast, showToast, toasts, watchToast } from './toast.ts'

function clearToasts() {
  for (const item of [...toasts.value]) dismissToast(item.id)
}

test('toast notifications can be dismissed and repeated success messages are shown', () => {
  clearToasts()
  const scope = effectScope()
  const message = ref('')
  scope.run(() => watchToast(message, 'success', {clear: true}))
  message.value = '保存成功'
  message.value = '保存成功'
  assert.equal(toasts.value.length, 2)
  assert.equal(message.value, '')
  dismissToast(toasts.value[0]!.id)
  assert.equal(toasts.value.length, 1)
  scope.stop()
  clearToasts()
})

test('toast queue is bounded and error details can stay in their source', () => {
  clearToasts()
  const scope = effectScope()
  const error = ref('')
  scope.run(() => watchToast(error, 'error', {firstLine: true}))
  error.value = '测速失败\n完整异常堆栈'
  assert.equal(toasts.value[0]?.message, '测速失败')
  assert.equal(error.value, '测速失败\n完整异常堆栈')
  for (let index = 0; index < 6; index++) showToast(`消息 ${index}`)
  assert.equal(toasts.value.length, 5)
  scope.stop()
  clearToasts()
})

test('sync events update one toast and retain only failed video details', () => {
  clearToasts()
  const sync = createSyncToast('测试账号')
  sync.progress({stage: 'detail_start', done: 0, total: 3, bvid: 'BV1'})
  sync.progress({stage: 'detail_done', done: 1, total: 3, bvid: 'BV1'})
  sync.progress({stage: 'detail_failed', done: 2, total: 3, bvid: 'BV2', message: '读取失败'})
  sync.progress({stage: 'detail_done', done: 3, total: 3, bvid: 'BV3'})
  assert.equal(toasts.value.length, 1)
  assert.equal(toasts.value[0]?.sync?.done, 3)
  assert.deepEqual(toasts.value[0]?.sync?.failures.map(item => item.bvid), ['BV2'])
  sync.finish(2)
  assert.equal(toasts.value[0]?.sync?.running, false)
  assert.match(toasts.value[0]?.message || '', /已同步 2 条，跳过 1 条/)
  clearToasts()
})

test('failed sync remains available with retry actions', () => {
  clearToasts()
  let retried = false
  const sync = createSyncToast('测试账号', {retry: () => { retried = true }})
  sync.fail(new Error('连接中断'))
  assert.equal(toasts.value[0]?.kind, 'error')
  assert.match(toasts.value[0]?.message || '', /连接中断/)
  toasts.value[0]?.sync?.retry?.()
  assert.equal(retried, true)
  clearToasts()
})

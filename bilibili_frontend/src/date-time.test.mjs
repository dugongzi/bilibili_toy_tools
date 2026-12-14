import {test} from 'node:test'
import assert from 'node:assert/strict'
import {formatDateTime} from './date-time.mjs'

test('资源发布时间以北京时间显示，保留秒数', () => {
  assert.equal(formatDateTime('2026-12-12T14:56:38+08:00'), '2026-12-12 14:56:38')
  assert.equal(formatDateTime('2026-12-12T06:56:38Z'), '2026-12-12 14:56:38')
  assert.equal(formatDateTime('2026-12-12T16:00:00Z'), '2026-12-13 00:00:00')
})

test('只有日期时保留日期，缺失和无效时间显示占位', () => {
  assert.equal(formatDateTime('2026-12-12'), '2026-12-12')
  for (const value of ['', null, undefined, 'invalid']) assert.equal(formatDateTime(value), '暂无时间')
})

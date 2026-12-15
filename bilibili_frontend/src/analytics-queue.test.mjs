import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createAnalyticsQueue} from './analytics-queue.mjs'

test('transient errors replay the same event ID and HTTP failures are inspected', async () => {
  const calls = []
  const queue = createAnalyticsQueue(async (path, payload) => {
    calls.push(payload.event_id)
    return {ok: calls.length > 1, status: calls.length > 1 ? 200 : 503}
  }, undefined, () => 1, async () => {})
  await queue.push('/api/public/videos/a/events', {event_id: 'stable'})
  await queue.flush()
  assert.deepEqual(calls, ['stable', 'stable'])
  assert.deepEqual(queue.status(), {pending: 0, dropped: 0})
})

test('permanent failures stop and repeated network failures are bounded', async () => {
  let calls = 0
  const permanent = createAnalyticsQueue(async () => { calls++; return {ok: false, status: 422} }, undefined)
  await permanent.push('/api/public/videos/a/events', {event_id: 'bad'})
  await permanent.flush()
  assert.equal(calls, 1)
  assert.equal(permanent.status().dropped, 1)
  calls = 0
  const network = createAnalyticsQueue(async () => { calls++; throw new Error('offline') }, undefined, () => 1, async () => {})
  await network.push('/api/public/videos/a/events', {event_id: 'offline'})
  await network.flush()
  assert.equal(calls, 5)
  assert.equal(network.status().dropped, 1)
})

test('pending events restore from storage and malformed storage cannot block delivery', async () => {
  const data = JSON.stringify([{path: '/api/public/videos/a/events', payload: {event_id: 'restored'}, created: 1, attempts: 0}])
  const ids = []
  const queue = createAnalyticsQueue(async (_, payload) => { ids.push(payload.event_id); return {ok: true} },
    {getItem: () => data, setItem() {}}, () => 2)
  await queue.flush()
  assert.deepEqual(ids, ['restored'])
  const blocked = createAnalyticsQueue(async () => ({ok: true}), {getItem() {throw new Error()}, setItem() {throw new Error()}})
  await blocked.push('/api/public/videos/a/events', {event_id: 'memory'})
  await blocked.flush()
  assert.equal(blocked.status().pending, 0)
})

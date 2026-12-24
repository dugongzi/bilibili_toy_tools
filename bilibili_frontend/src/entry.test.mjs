import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import ts from 'typescript'

const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')
const initialization = 'let libraryRequest = 0; const libraryLoading = {}, libraryError = {};\n'
  + app.slice(app.indexOf('const entryHeaders ='), app.indexOf('onBeforeUnmount(() => { ++libraryRequest'))
  + app.slice(app.indexOf('onMounted(async () => {'), app.indexOf('\nfunction formatDuration('))
const compiled = ts.transpileModule(initialization, {compilerOptions: {target: ts.ScriptTarget.ES2022}}).outputText
const first = {id: 'first', bvid: 'BV-first', cover_url: '', categories: []}
const target = {id: 'target', bvid: 'BV-target', cover_url: '', categories: []}

async function initialize({search = '?entry=Abcdef012345_-XY', videos = [first, target], fromBvid = target.bvid, status = 200, fail = false, localPreview = false, stream = false, resolvedPhrase = false} = {}) {
  const state = Object.fromEntries(['creator', 'resources', 'promo', 'fromBvid', 'status', 'resourceTotal', 'allResourceTotal', 'resourceCategories', 'currentPage', 'phraseOpen'].map(name => [name, {value: null}]))
  state.phraseOpen.value = false
  const requests = [], events = [], opened = []
  let mounted, sdkCalls = 0
  const fetch = async url => {
    requests.push(url)
    if (fail) throw new Error('Network unavailable')
    if (stream) {
      const bytes = new TextEncoder().encode([
        {type: 'header', creator: {uid: 1, name: '作者'}, source_video: target, from_bvid: target.bvid},
        {type: 'page', total: videos.length, all_total: videos.length, categories: [], page: 1},
        ...videos.map(video => ({type: 'video', video})), {type: 'done'},
      ].map(frame => JSON.stringify(frame)).join('\n'))
      return new Response(new ReadableStream({
        start(controller) {
          for (const byte of bytes) controller.enqueue(Uint8Array.of(byte))
          controller.close()
        },
      }), {headers: {'Content-Type': 'application/x-ndjson'}})
    }
    return {status, headers: new Headers(), ok: status === 200, json: async () => ({creator: {uid: 1, avatar_url: ''}, videos, from_bvid: fromBvid})}
  }
  const loadInitialEntry = new Function('onMounted', 'window', 'apiFetch', 'creator', 'resources', 'promo', 'fromBvid', 'status', 'track', 'openModal', 'localPreview', 'ensureSdk', 'resourceTotal', 'allResourceTotal', 'resourceCategories', 'currentPage', 'phraseOpen', compiled + '\nreturn loadInitialEntry')(
    callback => {mounted = callback}, {location: {search}}, fetch,
    state.creator, state.resources, state.promo, state.fromBvid, state.status,
    (...args) => events.push(args), resource => opened.push(resource), localPreview,
    async () => {sdkCalls++},
    state.resourceTotal, state.allResourceTotal, state.resourceCategories, state.currentPage, state.phraseOpen,
  )
  if (resolvedPhrase) await loadInitialEntry('Abcdef012345_-XY', false)
  else await mounted()
  return {state, requests, events, opened, sdkCalls}
}

test('流式入口跨字节分块后仍能解析中文、打开目标并展示完整列表', async () => {
  const result = await initialize({stream: true})
  assert.equal(result.state.creator.value.name, '作者')
  assert.deepEqual(result.state.resources.value, [first, target])
  assert.deepEqual(result.opened, [target])
  assert.deepEqual(result.events, [['page_view', target.id]])
})

test('entry 加载后按后端 from_bvid 自动打开对应资源，并保留访问与 SDK 初始化', async () => {
  const result = await initialize()
  assert.deepEqual(result.requests, ['/api/public/entry?entry=Abcdef012345_-XY'])
  assert.equal(result.opened.length, 1)
  assert.equal(result.opened[0].id, target.id)
  assert.deepEqual(result.events, [['page_view', target.id]])
  assert.equal(result.state.status.value, '')
  assert.equal(result.sdkCalls, 1)
})

test('DEV 同样自动打开资源，保留现有 SDK 跳过行为', async () => {
  const result = await initialize({localPreview: true})
  assert.equal(result.opened[0].id, target.id)
  assert.equal(result.sdkCalls, 0)
})

test('粘贴解析后加载资源广场，保留访问统计且不自动打开弹窗', async () => {
  const result = await initialize({resolvedPhrase: true, stream: true})
  assert.deepEqual(result.state.resources.value, [first, target])
  assert.deepEqual(result.opened, [])
  assert.deepEqual(result.events, [['page_view', target.id]])
  assert.equal(result.state.status.value, '')
})

test('来源资源缺失、未配置任务或资源列表为空时不会误开其他资源', async () => {
  for (const options of [{fromBvid: ''}, {fromBvid: 'BV-missing'}, {videos: [first]}, {videos: []}]) {
    const result = await initialize(options)
    assert.deepEqual(result.opened, [])
    assert.deepEqual(result.events, options.videos?.length === 0 ? [] : [['page_view', first.id]])
  }
})

test('缺少入口时显示口令弹窗，格式错误时不会误开资源或请求数据', async () => {
  for (const search of ['', '?entry=', '?entry=short', '?entry=abcdefghijklmnop%21']) {
    const result = await initialize({search})
    assert.deepEqual(result.requests, [])
    assert.deepEqual(result.opened, [])
    assert.ok(result.state.status.value)
    assert.equal(result.state.phraseOpen.value, search === '')
  }
})

test('入口失效、数据冲突、服务错误和网络失败保留错误提示，不弹窗', async () => {
  for (const options of [{status: 400}, {status: 422}, {status: 404}, {status: 409}, {status: 500}, {fail: true}]) {
    const result = await initialize(options)
    assert.deepEqual(result.opened, [])
    assert.deepEqual(result.events, [])
    assert.ok(result.state.status.value)
  }
})

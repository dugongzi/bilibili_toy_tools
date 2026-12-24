import { test } from 'node:test'
import { strict as assert } from 'node:assert'
import { readFileSync } from 'node:fs'
import { eventPayload, claimIdentity, recommendationItems, visitorId, recommendationMetadata, recommendationExpired, clickedRecommendation } from './growth.mjs'

test('公开埋点队列携带 CSRF 校验头且使用正式事件入口', () => {
  assert.match(app, /'X-Requested-With': 'BilibiliToyTools'/)
  assert.match(app, /queueAnalytics\(\)\.push\(path,/)
  assert.match(app, /localPreview \? 'local-preview' : 'public'/)
})

const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')

test('跨作者推荐保留后台返回的资源入口，不受当前作者资源列表过滤', () => {
  const items = [{video_id: 'cross', bvid: 'BV1234567890', title: '跨作者资源', same_creator: false, entry: '1234567890abcdef', toy_url: 'https://example.com/?entry=1234567890abcdef'}]
  assert.equal(recommendationItems(items, [], 'current')[0].id, 'cross')
  assert.equal(recommendationItems([{...items[0], entry: 'invalid'}], [], 'current').length, 0)
  assert.match(app, /window.location.assign\(target.href\)/)
})

test('DEV 原始 entry 根入口自动使用调试领取，生产保持正常流程', () => {
  const expression = app.match(/const localPreview = (.+)/)[1]
  function mode(dev, path, search) {
    return new Function('importMetaDev', 'window', `return ${expression.replace('import.meta.env.DEV', 'importMetaDev')}`)(dev, {location: {hostname: 'localhost', pathname: path, search}})
  }
  assert.equal(mode(true, '/', '?entry=1234567890123456'), true)
  assert.equal(mode(true, '/', ''), true)
  assert.equal(mode(true, '/preview', '?entry=1234567890123456'), true)
  assert.equal(mode(false, '/preview', '?entry=1234567890123456'), false)
})

test('身份请求在首次 await 前发起，自动重检复用弹窗身份且作者不提交身份', () => {
  const start = app.indexOf('async function claimResource(')
  const end = app.indexOf('\nfunction safeLink(', start)
  const claim = app.slice(start, end)
  assert.ok(claim.indexOf('claimProfile = optionalProfile()') < claim.indexOf('await '))
  assert.match(claim, /const profile = claimProfile \|\| Promise.resolve\(null\)/)
  assert.match(claim, /claimIdentity\(is_author \? null : await profile, is_author\)/)
  assert.match(claim, /clickedRecommendation\(recommendationClickContext, resource.id\)/)
  assert.doesNotMatch(claim, /await recommendationClick\b/)
  assert.match(app, /function openModal\(resource: Resource\) \{\s+claimProfile = null/)
})

test('换批时推荐 DOM 和曝光去重使用批次令牌', () => {
  assert.match(app, /const key = `\$\{metadata.recommendation_token\}:\$\{resource.id\}`/)
  assert.match(app, /:key="`\$\{recommendationBatches\[recommendationKey\('claim', selected.id\)\]\?\.recommendation_token\}:\$\{item.id\}`"/)
})

test('榜单默认收起，头部按钮打开独立弹窗并保留筛选与关闭入口', async () => {
  assert.match(app, /const rankingOpen = ref\(false\)/)
  const header = app.slice(app.indexOf('<header'), app.indexOf('</header>'))
  assert.match(header, /class="button header-ranking"[^>]+@click="openRanking">热门领取榜/)
  assert.match(app, /v-if="rankingOpen" class="modal-backdrop" @click.self="closeRanking"/)
  assert.match(app, /id="ranking-dialog"[^>]+role="dialog"/)
  assert.match(app, /aria-label="关闭热门领取榜" @click="closeRanking"/)
  assert.match(app, /days in \[1, 3, 7, 30, 90\]/)
  const mounted = app.slice(app.indexOf('onMounted(async'), app.indexOf('function formatDuration'))
  assert.doesNotMatch(mounted, /loadRanking/)
  const ranked = app.slice(app.indexOf('async function openRanked'), app.indexOf('const recommendationBatches'))
  const events = []
  const run = new Function('resources', 'closeRanking', 'openModal', `const entryId = 'test-entry';\n${ranked.replace('item: RankingItem', 'item').replace(' as PublicData', '')}\nreturn openRanked`)
  const resource = {id: 'a'}
  await run({value: [resource]}, () => events.push('close'), item => events.push(item))({video_id: 'a'})
  assert.deepEqual(events, ['close', resource])
})

test('切换口令后，旧榜单请求不会打开上一位作者的资源', async () => {
  const ranked = app.slice(app.indexOf('async function openRanked'), app.indexOf('const recommendationBatches'))
    .replace('item: RankingItem', 'item').replace(' as PublicData', '')
  const events = []
  let finish
  const run = new Function('resources', 'closeRanking', 'openModal', 'apiFetch',
    `let entryId = 'old-entry'; ${ranked}; return {openRanked, setEntry: value => {entryId = value}}`)(
      {value: []}, () => events.push('close'), item => events.push(item),
      () => new Promise(resolve => {finish = resolve}),
    )
  const pending = run.openRanked({video_id: 'old-video'})
  run.setEntry('new-entry')
  finish({ok: true, json: async () => ({source_video: {id: 'old-video'}})})
  await pending
  assert.deepEqual(events, [])
})

test('资源页无推荐，领取成功后才请求、展示和曝光推荐', async () => {
  assert.doesNotMatch(app, /library-recommendations|(?:loadRecommendations|openRecommended|recommendationMetadata)\(['"]library['"]|library:/)
  const open = app.slice(app.indexOf('function openModal('), app.indexOf('function closeModal('))
  assert.doesNotMatch(open, /loadRecommendations/)
  assert.match(app, /if \(version === modalVersion\) \{\s+claim.value = result\s+track\('claim_received', resource.id\)\s+void loadRecommendations\('claim', resource.id\)/)
  assert.match(app, /<section v-if="claim"[^>]+class="growth-panel claim-recommendations"/)
  assert.match(app, /if \(!claim.value \|\| selected.value\?\.id !== exclude \|\| recommendationExposures.has\(key\)\) return/)
  const loader = app.slice(app.indexOf('async function loadRecommendations('), app.indexOf('let recommendationClickContext'))
    .replace('placement: Placement', 'placement').replace(' as RecommendationBatch', '')
  const run = new Function('claim', 'selected', `${loader}\nreturn loadRecommendations`)
  await run({value: null}, {value: {id: 'a'}})('claim', 'a')
  await run({value: {}}, {value: {id: 'b'}})('claim', 'a')
})

test('推荐事件仅使用批次顶层令牌并校验候选视频', () => {
  const batch = {scheme_id: 'scheme', recommendation_token: 'batch-token', items: [{video_id: 'a', recommendation_token: 'wrong'}]}
  assert.deepEqual(recommendationMetadata(batch, 'library', 'a'), {scheme_id: 'scheme', placement: 'library', recommendation_token: 'batch-token'})
  assert.equal(recommendationMetadata(batch, 'claim', 'b'), undefined)
  assert.equal(recommendationMetadata({...batch, recommendation_token: undefined}, 'claim', 'a'), undefined)
})

test('推荐缓存过期或缺失期限时刷新，新批次令牌重新曝光', () => {
  const now = Date.parse('2026-12-13T00:00:00Z')
  assert.equal(recommendationExpired({expires_at: '2026-12-13T00:00:01Z'}, now), false)
  assert.equal(recommendationExpired({expires_at: '2026-12-13T00:00:00Z'}, now), true)
  assert.equal(recommendationExpired({}, now), true)
  assert.match(app, /!recommendationExpired\(recommendationBatches.value\[key\]\)/)
  assert.match(app, /if \(selected.value && claim.value\) void loadRecommendations\('claim', selected.value.id\)/)
})

test('领取只携带真实点击上下文并绑定视频，重试复用点击事件 ID', () => {
  const context = {video_id: 'a', recommendation_token: 'token', scheme_id: 'scheme', placement: 'claim', recommendation_click_id: 'click'}
  assert.deepEqual(clickedRecommendation(context, 'a'), {recommendation_token: 'token', scheme_id: 'scheme', placement: 'claim', recommendation_click_id: 'click'})
  assert.deepEqual(clickedRecommendation(context, 'b'), {})
  assert.deepEqual(clickedRecommendation({recommendation_token: 'exposure'}, 'a'), {})
  assert.match(app, /recommendation_click_id: context.event_id/)
  assert.match(app, /recommendationClickContext = undefined/)
})

test('事件只包含匿名标识和允许的字段', () => {
  assert.deepEqual(eventPayload('claim_open', 'visitor', 'event', 'mobile'), {event: 'claim_open', visitor_id: 'visitor', event_id: 'event', device: 'mobile'})
  assert.deepEqual(eventPayload('recommendation_click', 'visitor', 'event', 'pc', {scheme_id: 'scheme', placement: 'claim', recommendation_token: 'token', toy_open_id: 'secret', visitor_id: 'override'}), {event: 'recommendation_click', visitor_id: 'visitor', event_id: 'event', device: 'pc', scheme_id: 'scheme', placement: 'claim', recommendation_token: 'token'})
})

test('作者不关联身份，普通用户使用 SDK 的 toyOpenId', () => {
  assert.deepEqual(claimIdentity({toyOpenId: 'private'}, true), {is_author: true})
  assert.deepEqual(claimIdentity({toyOpenId: 'private'}, false), {is_author: false, toy_open_id: 'private'})
  assert.deepEqual(claimIdentity(null, false), {is_author: false})
})

test('推荐排除当前视频、重复项和失效资源并使用资源 ID 匹配', () => {
  const resources = [{id: 'a'}, {id: 'b'}]
  assert.deepEqual(recommendationItems([{video_id: 'a'}, {video_id: 'b'}, {video_id: 'b'}, {video_id: 'x'}], resources, 'a'), [resources[1]])
})

test('主存储写入失败时用会话存储保持刷新前后的访客 ID', () => {
  const values = new Map()
  const session = {getItem: key => values.get(key), setItem: (key, value) => values.set(key, value)}
  const denied = {getItem: () => null, setItem() {throw new Error('quota')}}
  const id = '12345678-1234-4123-8123-123456789abc'
  assert.equal(visitorId(denied, () => id, session), id)
  assert.equal(visitorId(denied, () => {throw new Error('刷新不应生成新访客')}, session), id)
  assert.equal(visitorId(undefined, () => {throw new Error('主存储不可读仍复用会话访客')}, session), id)
  assert.match(app, /visitorId\(storage, \(\) => crypto.randomUUID\(\), sessionStorage\)/)
})

test('有效本地 UUID 优先并同步会话，无效会话值被替换，两种存储均拒绝仍可浏览', () => {
  const id = 'ABCDEFAB-1234-4123-8123-123456789ABC'
  const values = new Map([['bilibili_resource_visitor_id', 'invalid']])
  const session = {getItem: key => values.get(key), setItem: (key, value) => values.set(key, value)}
  const storage = {getItem: () => id, setItem() {}}
  assert.equal(visitorId(storage, () => {throw new Error('有效 UUID 应复用')}, session), id)
  assert.equal(values.get('bilibili_resource_visitor_id'), id)
  const denied = {getItem() {throw new Error('denied')}, setItem() {throw new Error('denied')}}
  assert.equal(visitorId(denied, () => id, denied), id)
})

test('访客 UUID 持久化并替换无效历史值，存储拒绝时仍可访问', () => {
  const id = '12345678-1234-4123-8123-123456789abc'
  const values = new Map()
  const storage = {getItem: key => values.get(key), setItem: (key, value) => values.set(key, value)}
  assert.equal(visitorId(storage, () => id), id)
  assert.equal(visitorId(storage, () => {throw new Error('不应生成新 ID')}), id)
  values.set('bilibili_resource_visitor_id', 'invalid')
  assert.equal(visitorId(storage, () => id), id)
  assert.equal(visitorId({getItem() {throw new Error('denied')}}, () => id), id)
})

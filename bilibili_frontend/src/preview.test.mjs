import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')
const admin = readFileSync(new URL('../../frontend/src/views/VideosView.vue', import.meta.url), 'utf8')

test('DEV 根入口自动跳过检测，生产仍调用 SDK', () => {
  const expression = app.match(/const localPreview = (.+)/)?.[1]
  assert.ok(expression)
  const enabled = new Function('dev', 'window', `return ${expression.replace('import.meta.env.DEV', 'dev')}`)
  assert.equal(enabled(true, {location: {hostname: 'localhost', pathname: '/'}}), true)
  assert.equal(enabled(false, {location: {hostname: 'localhost', pathname: '/'}}), false)
  assert.doesNotMatch(app, /localPreviewUrl|window\.location\.pathname/)
  assert.match(app, /if \(!localPreview\) void ensureSdk/)
  assert.match(app, /const eligibility = await checkEligibility/)
  assert.match(app, /本地调试，已跳过三连检测/)
})

test('后台不再提供专属预览菜单', () => {
  assert.doesNotMatch(admin, /openLocalPreview|5174\/preview|本地预览（不计统计）/)
})

test('debug 领取调用保护接口并携带匿名统计上下文，不伪造互动或身份', () => {
  const source = app.slice(app.indexOf('async function claimResource('), app.indexOf('function safeLink('))
  const debug = source.slice(source.indexOf('if (localPreview) {'), source.indexOf('const eligibility'))
  assert.match(debug, /\/api\/local-preview\/videos\//)
  assert.match(debug, /anonymousContext\(\)/)
  assert.match(debug, /return/)
  assert.doesNotMatch(debug, /followed: true|claimIdentity|toy_open_id|optionalProfile/)
  assert.match(source, /if \(!localPreview && withIdentity\)/)
  assert.match(app, /credentials: 'same-origin'/)
})

test('debug 仍发送浏览、打开、下载和复制埋点', async () => {
  const source = app.slice(app.indexOf('function track(event:'), app.indexOf('const rankingOpen'))
  const body = source.slice(source.indexOf('  if ('), source.lastIndexOf('}'))
  let count = 0
  const track = new Function('apiFetch', 'localPreview', 'eventPayload', 'anonymousContext', `return function(event, videoId, recommendation, context = anonymousContext()) {${body}}`)(async () => { count++ }, true, () => ({}), () => ({}))
  for (const event of ['page_view', 'claim_open', 'download_click', 'prompt_copy']) await track(event, 'video')
  assert.equal(count, 4)
})

/// <reference types="node" />
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { parse, compileScript } from 'vue/compiler-sfc'
import { createSSRApp } from 'vue'
import { renderToString } from 'vue/server-renderer'
import ts from 'typescript'

const source = readFileSync(new URL('./RuntimeLogDetails.vue', import.meta.url), 'utf8')
const { descriptor } = parse(source)
const compiled = compileScript(descriptor, { id: 'runtime-log-test', inlineTemplate: true }).content
  .replace(/import RuntimeLogJson from ['"].\/RuntimeLogJson.vue['"]/, 'const RuntimeLogJson = { render: () => null }')
  .replace(/import \{ showToast \} from ['"]\.\.\/utils\/toast['"]/, 'const showToast = () => {}')
  .replace(/from ["']vue["']/g, `from '${import.meta.resolve('vue')}'`)
const code = ts.transpileModule(compiled, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ESNext } }).outputText
const { default: component } = await import(`data:text/javascript;base64,${Buffer.from(code).toString('base64')}`)
const base = { id: '1', time: '2026-12-13T12:00:00Z', level: 'WARNING', logger: 'app.runtime', message: 'Skill 错误访问', request_id: 'request-123', details: 'reason=token_expired', http: { method: 'GET', url: '/s/example', status: 404, detailed_logging: true, request_headers: '[["x-debug","first"],["x-debug","second"]]' } }
async function render(entry: unknown) { return renderToString(createSSRApp(component, { entry })) }

test('Skill failure shows reason, status and context above HTTP tabs, defaults to raw request headers', async () => {
  const html = await render(base)
  assert.match(html, /令牌已过期.*token_expired/s)
  assert.match(html, /HTTP 状态.*404/s)
  assert.ok(html.indexOf('token_expired') < html.indexOf('aria-label="HTTP 详情"'))
  assert.match(html, /2026-12-13T12:00:00Z/)
  assert.match(html, /request-123/)
  assert.match(html, /aria-pressed="true">请求/)
  assert.match(html, /first/)
  assert.match(html, /second/)
  assert.match(html, /Skill 专用日志不采集请求正文/)
  assert.match(html, /Skill 专用日志不采集响应头和响应正文/)
  assert.match(html, /查看原文/)
  assert.match(html, /复制完整日志/)
})

test('Skill HTTP 200 keeps access decision distinct from HTTP success', async () => {
  const html = await render({ ...base, details: 'reason=client_headers_unrecognized', http: { ...base.http, status: 200 } })
  assert.match(html, /客户端请求头未通过识别.*client_headers_unrecognized/s)
  assert.match(html, /HTTP 状态.*200/s)
})

test('Skill nested JSON reason and status are supported without exposing unrelated fields', async () => {
  const html = await render({ ...base, details: JSON.stringify({ reason: 'database_failed:OperationalError', status: 503, secret: 'hidden-field' }), http: { ...base.http, status: undefined, exception: 'OperationalError: database unavailable' } })
  assert.match(html, /数据库访问失败.*database_failed:OperationalError/s)
  assert.match(html, /HTTP 状态.*503/s)
  assert.match(html, /OperationalError: database unavailable/)
  assert.doesNotMatch(html, /hidden-field/)
})

test('known Skill reasons retain Chinese explanations and original codes', async () => {
  const reasons = {
    signing_unconfigured: '未配置签名密钥', token_invalid: '令牌无效', token_not_found: '令牌不存在',
    task_missing_or_changed: '任务不存在或已变更', task_instruction_empty: '任务指令为空',
    browser_guidance: '浏览器访问，已返回引导页面', 'skill_processing_failed:ValueError': 'Skill 处理失败',
    http_405: 'HTTP 请求失败',
  }
  for (const [reason, label] of Object.entries(reasons)) {
    const html = await render({ ...base, details: `reason=${reason}` })
    assert.ok(html.includes(label), reason)
    assert.ok(html.includes(reason), reason)
  }
})

test('unknown reasons retain their exact code', async () => {
  assert.match(await render({ ...base, details: 'reason=future_reason' }), /future_reason/)
})

test('ordinary HTTP retains response default and detailed logging policy', async () => {
  const html = await render({ ...base, message: 'HTTP GET /api/test', details: null, http: { ...base.http, detailed_logging: false } })
  assert.match(html, /aria-pressed="true">响应/)
  assert.match(html, /已关闭详细日志/)
  assert.doesNotMatch(html, /Skill 专用日志/)
})

test('ordinary HTTP details remain visible and missing body does not imply an empty response', async () => {
  const html = await render({ ...base, message: 'HTTP GET /api/test', details: 'upstream request failed' })
  assert.match(html, /upstream request failed/)
  assert.match(html, /未采集正文/)
  assert.doesNotMatch(html, />正文为空</)
  assert.match(html, /不能据此判断实际正文为空/)
})

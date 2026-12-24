import {test} from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {hasResourcePhrase, resolveResourcePhrase} from './resource-phrase.mjs'

const code = 'BTT-abcdefghijklmnopqrstuvwx'
const phrase = `【复制此完整内容到简介中粘贴自动获取 ${code}】`
const result = {video_id: 'video', unlock_token: 'verified', title: '示例资源', entry: 'abcdefghijklmnop', url: 'https://example.com/toy?entry=abcdefghijklmnop'}

test('识别完整文案与单个口令，拒绝截断、超长和多口令', () => {
  for (const value of [phrase, code, `说明\n${phrase}\n结束`]) assert.equal(hasResourcePhrase(value), true)
  for (const value of ['', code.slice(0, -1), code + 'a', `prefix${code}`, `${phrase}\n${phrase}`]) assert.equal(hasResourcePhrase(value), false)
})

test('完整文案通过 POST 交给后端，携带校验头和取消信号', async () => {
  const signal = new AbortController().signal
  const resolved = await resolveResourcePhrase(phrase, async (path, options) => {
    assert.equal(path, '/api/public/resource-phrases/resolve')
    assert.equal(options.method, 'POST')
    assert.equal(options.signal, signal)
    assert.equal(options.headers['X-Requested-With'], 'BilibiliToyTools')
    assert.deepEqual(JSON.parse(options.body), {text: phrase})
    return Response.json(result)
  }, signal)
  assert.deepEqual(resolved, result)
})

test('指定视频时提交视频 ID，拒绝跨视频结果和缺失凭证', async () => {
  const request = async (_, options) => {
    assert.equal(JSON.parse(options.body).video_id, 'other')
    return Response.json(result)
  }
  await assert.rejects(resolveResourcePhrase(phrase, request, undefined, 'other'), /无效/)
  await assert.rejects(resolveResourcePhrase(phrase, async () => Response.json({...result, unlock_token: ''})), /无效/)
  await assert.rejects(resolveResourcePhrase(phrase, async () => new Response('', {status: 409})), /不匹配/)
})

test('格式错误不发送请求，后端异常可重试', async () => {
  const unexpected = () => { throw new Error('unexpected request') }
  await assert.rejects(resolveResourcePhrase('abc', unexpected), /完整/)
  await assert.rejects(resolveResourcePhrase(' '.repeat(4096) + phrase, unexpected), /完整/)
  for (const status of [404, 422, 503]) {
    await assert.rejects(resolveResourcePhrase(phrase, async () => new Response('', {status})), /重新获取|完整|重新解析/)
  }
})

test('解析结果只接受 HTTP(S) 地址和有效入口', async () => {
  for (const changes of [{url: 'javascript:alert(1)'}, {url: 'https://user:pass@example.com'}, {entry: 'wrong'}, {title: 1}]) {
    await assert.rejects(resolveResourcePhrase(phrase, async () => Response.json({...result, ...changes})), /无效/)
  }
})

test('首页保留原布局，口令输入只放在原有弹窗内且不展示明文地址或自动跳转', () => {
  const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')
  const decoder = readFileSync(new URL('./components/ResourcePhraseDecoder.vue', import.meta.url), 'utf8')
  const admin = readFileSync(new URL('../../frontend/src/views/VideosView.vue', import.meta.url), 'utf8')
  assert.match(app, /@resolved="loadResolvedEntry"/)
  const main = app.slice(app.indexOf('<main'), app.indexOf('</main>'))
  assert.doesNotMatch(main, /ResourcePhraseDecoder|phrase-decoder|粘贴口令，获取资源/)
  const modal = app.slice(app.indexOf('<div v-if="selected || phraseOpen"'))
  assert.match(modal, /role="dialog"/)
  assert.match(modal, /<ResourcePhraseDecoder/)
  assert.ok(modal.includes('<template v-if="selected && (unlockToken || claim)">'))
  assert.ok(modal.includes(':video-id="selected?.id"'))
  assert.match(app, /input, textarea, select/)
  assert.match(app, /watch\(\[selected, rankingOpen, phraseOpen\]/)
  assert.doesNotMatch(decoder, /box-shadow|phrase-heading|<h2/)
  assert.match(app, /id="library"/)
  assert.match(app, /loadInitialEntry\(result.entry, false, result\)/)
  assert.ok(app.includes('unlock_token: unlockToken.value'))
  assert.ok(app.includes('selected.value.id === result.video_id'))
  assert.match(decoder, /controller\?\.abort\(\)/)
  assert.match(decoder, /current !== version/)
  assert.match(decoder, /setTimeout/)
  assert.doesNotMatch(decoder, /\{\{\s*result.url\s*\}\}|location\.(assign|replace)|clipboard\.read/)
  assert.match(admin, /writeText\(text\)/)
  assert.match(admin, /field.value = text/)
  assert.match(admin, /复制口令文案/)
})

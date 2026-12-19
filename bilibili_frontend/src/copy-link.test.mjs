import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'

const app = readFileSync(new URL('./App.vue', import.meta.url), 'utf8')
const source = app.slice(app.indexOf('async function copyLink('), app.indexOf('async function copyPromoLink('))
  .replace('value: string', 'value').replace(' as HTMLElement | null', '')

function setup(clipboard, fallback = true) {
  const notices = []
  const writes = []
  let removed = false
  const document = {
    activeElement: null,
    body: { appendChild() {} },
    createElement: () => ({ style: {}, setAttribute() {}, focus() {}, select() {}, remove() { removed = true } }),
    execCommand: () => fallback,
  }
  const safeLink = value => {
    try {
      const url = new URL(value)
      return ['http:', 'https:'].includes(url.protocol) && !url.username && !url.password ? url.href : undefined
    } catch { return undefined }
  }
  const copy = new Function('navigator', 'document', 'dialog', 'showToast', 'safeLink', `${source}; return copyLink`)(
    { clipboard: clipboard && { async writeText(value) { writes.push(value); await clipboard() } } },
    document, { value: null }, value => notices.push(value), safeLink,
  )
  return { copy, notices, writes, removed: () => removed }
}

test('复制完整地址并提示到浏览器打开', async () => {
  const state = setup(async () => {})
  assert.equal(await state.copy('https://example.com/path?key=abc#download'), true)
  assert.deepEqual(state.writes, ['https://example.com/path?key=abc#download'])
  assert.match(state.notices[0], /链接已复制/)
})

test('剪贴板被拒绝时回退，失败时给出提示并清理临时输入框', async () => {
  const success = setup(async () => { throw new Error('denied') })
  assert.equal(await success.copy('https://example.com'), true)
  assert.equal(success.removed(), true)
  const failure = setup(null, false)
  assert.equal(await failure.copy('https://example.com'), false)
  assert.match(failure.notices[0], /复制失败/)
  assert.equal(failure.removed(), true)
})

test('无效地址不会进入剪贴板', async () => {
  const state = setup(async () => {})
  assert.equal(await state.copy('javascript:alert(1)'), false)
  assert.equal(await state.copy('https://user:password@example.com'), false)
  assert.deepEqual(state.writes, [])
})

test('第三方入口使用复制，站内导航保持可用', () => {
  assert.doesNotMatch(app, /:href="safeLink\(/)
  assert.doesNotMatch(app, /window\.open\(url,/)
  assert.match(app, /target\.origin === window\.location\.origin/)
  assert.match(app, /else await copyLink\(target.href\)/)
  assert.match(app, /@click="copyResourceLink\(link.url, task\)"/)
  assert.match(app, /if \(!await copyLink\(url\) \|\| version !== modalVersion\)/)
})

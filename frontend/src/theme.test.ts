import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync, readdirSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const root = dirname(fileURLToPath(import.meta.url))
const css = readFileSync(join(root, 'style.css'), 'utf8')

function sources(directory: string): string[] {
  return readdirSync(directory, { withFileTypes: true }).flatMap(entry => {
    const path = join(directory, entry.name)
    return entry.isDirectory() ? sources(path) : /\.(vue|css)$/.test(entry.name) ? [path] : []
  })
}

test('admin sources contain no legacy pink palette or theme variables', () => {
  for (const path of sources(root)) {
    const source = readFileSync(path, 'utf8')
    assert.doesNotMatch(source, /--pink|rgba\(251,\s*114,\s*153/i, path)
    for (const match of source.matchAll(/#([\da-f]{6})(?:[\da-f]{2})?\b/gi)) {
      const hex = match[1]!
      const [r, g, b] = [0, 2, 4].map(index => parseInt(hex.slice(index, index + 2), 16) / 255)
      const max = Math.max(r!, g!, b!)
      const min = Math.min(r!, g!, b!)
      const delta = max - min
      if (!delta) continue
      let hue = max === r ? ((g! - b!) / delta) % 6 : max === g ? (b! - r!) / delta + 2 : (r! - g!) / delta + 4
      hue = ((hue / 6) + 1) % 1
      assert.ok(!(hue >= .75 && delta > .04), `${path} contains a purple or pink color ${match[0]}`)
    }
  }
})

test('shared checkbox theme covers checked, mixed, focus and disabled states', () => {
  for (const state of ['checked', 'indeterminate', 'focus-visible', 'disabled']) {
    assert.ok(css.includes(`input[type="checkbox"]:${state}`), state)
  }
  assert.ok(css.includes('appearance: none'))
  assert.ok(css.includes('body > .admin-theme-overlay'))
  const videos = readFileSync(join(root, 'views/VideosView.vue'), 'utf8')
  assert.match(videos, /<fieldset class="admin-theme-overlay"/)
})

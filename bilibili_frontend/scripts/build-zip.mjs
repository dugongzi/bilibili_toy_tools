import {execFileSync} from 'node:child_process'
import {mkdir, readFile, writeFile} from 'node:fs/promises'
import {fileURLToPath} from 'node:url'
import {build} from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const result = await build({
  root,
  base: './',
  build: {
    write: false,
    copyPublicDir: false,
    assetsInlineLimit: () => true,
    cssCodeSplit: false,
    modulePreload: false,
    rolldownOptions: {output: {codeSplitting: false}},
  },
})

const files = new Map(result.output.map(file => [file.fileName, file]))
function take(path) {
  const name = path.replace(/^\.\//, '')
  const file = files.get(name)
  if (!file) throw new Error('找不到构建资源：' + name)
  files.delete(name)
  return file.type === 'chunk' ? file.code : Buffer.from(file.source).toString('utf8')
}

const icon = await readFile(new URL('../public/favicon.svg', import.meta.url), 'base64')
const html = take('index.html')
  .replace(/href="(?:\.?\/)?favicon\.svg"/, () => 'href="data:image/svg+xml;base64,' + icon + '"')
  .replace(/<link\b[^>]*\bhref="([^"]+\.css)"[^>]*>/gi, (_, path) =>
    '<style>' + take(path).replace(/<\/style/gi, '<\\/style') + '</style>')
  .replace(/<script\b[^>]*\bsrc="([^"]+\.js)"[^>]*>\s*<\/script>/gi, (_, path) =>
    '<script type="module">' + take(path).replace(/<\/script/gi, '<\\/script') + '</script>')

if (files.size || !html.includes('<script type="module">') || !html.includes('<style>') ||
    !html.includes('href="data:image/svg+xml;base64,')) {
  throw new Error('单文件打包未完成，请检查入口标签及未内嵌资源：' + [...files.keys()].join(', '))
}

const output = new URL('../dist/single/', import.meta.url)
await mkdir(output, {recursive: true})
await writeFile(new URL('index.html', output), html)
const cwd = fileURLToPath(output)
if (process.platform === 'win32') {
  execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
    "Compress-Archive -LiteralPath './index.html' -DestinationPath '../bilibili_frontend.zip' -CompressionLevel Optimal -Force -ErrorAction Stop"],
  {cwd, stdio: 'inherit'})
} else {
  execFileSync('python3', ['-m', 'zipfile', '-c', '../bilibili_frontend.zip', 'index.html'], {cwd, stdio: 'inherit'})
}
console.log('打包完成：dist/single/index.html 和 dist/bilibili_frontend.zip')

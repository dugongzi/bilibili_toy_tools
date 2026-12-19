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

// 构建期将外部地址编码进内嵌 WebAssembly 数据段，运行时按索引逐字节还原。
// 此转换用于减少产物中的明文地址，不承担访问控制或凭据保护。
const shieldedUrls = [
  'https://api.lsj.baby',
  'https://s1.hdslb.com/bfs/seed/toy/app/sdk/toy-sdk.js',
  'https://space.bilibili.com/',
  'https://www.bilibili.com/video/',
  'https://example.com/',
]

function uleb(value) {
  const out = []
  do {
    let byte = value & 0x7f
    value >>>= 7
    if (value) byte |= 0x80
    out.push(byte)
  } while (value)
  return out
}

function sleb(value) {
  const out = []
  for (;;) {
    const byte = value & 0x7f
    value >>= 7
    if ((value === 0 && !(byte & 0x40)) || (value === -1 && (byte & 0x40))) {
      out.push(byte)
      return out
    }
    out.push(byte | 0x80)
  }
}

// 最小 wasm 模块：记忆体存 XOR 密文，导出 memory "m" 与逐字节解密函数 "c"(i)->charCode
function buildWasm(secret, key) {
  const section = (id, body) => [id, ...uleb(body.length), ...body]
  const name = text => [...uleb(Buffer.byteLength(text)), ...Buffer.from(text)]
  const body = [0x00, 0x20, 0x00, 0x2d, 0x00, 0x00, 0x41, ...sleb(key), 0x73, 0x0b]
  return Uint8Array.from([
    0x00, 0x61, 0x73, 0x6d, 0x01, 0x00, 0x00, 0x00,
    ...section(1, [0x01, 0x60, 0x01, 0x7f, 0x01, 0x7f]),
    ...section(3, [0x01, 0x00]),
    ...section(5, [0x01, 0x00, 0x01]),
    ...section(7, [0x02, ...name('m'), 0x02, 0x00, ...name('c'), 0x00, 0x00]),
    ...section(10, [0x01, ...uleb(body.length), ...body]),
    ...section(11, [0x01, 0x00, 0x41, 0x00, 0x0b, ...uleb(secret.length), ...secret]),
  ])
}

function shield(code) {
  const key = 1 + Math.floor(Math.random() * 63)
  const plain = Buffer.concat(shieldedUrls.map(url => Buffer.from(url, 'utf8')))
  const ranges = new Map()
  let cursor = 0
  for (const url of shieldedUrls) {
    const length = Buffer.byteLength(url, 'utf8')
    ranges.set(url, [cursor, cursor + length])
    cursor += length
  }
  const wasm = buildWasm([...plain].map(byte => byte ^ key), key)
  const preamble =
    `const __t9=((W)=>{let c=null;try{c=new W.Instance(new W.Module(new Uint8Array([${wasm.join(',')}]))).exports.c}catch{}` +
    `return(s,e,f)=>{let r='';for(let i=s;i<e;i++)r+=String.fromCharCode(c?c(i):f[i-s]^${key});return r}})(globalThis['Web'+'Assembly']);\n`
  let output = code
  for (const url of shieldedUrls) {
    const [start, end] = ranges.get(url)
    const fallback = [...url].map(ch => ch.codePointAt(0) ^ key)
    let index = output.indexOf(url)
    while (index !== -1) {
      if (output[index - 1] !== '`') {
        throw new Error('外部地址不在模板字符串内，需单独处理：' + url)
      }
      const call = '${__t9(' + start + ',' + end + ',[' + fallback.join(',') + '])}'
      output = output.slice(0, index) + call + output.slice(index + url.length)
      index = output.indexOf(url, index + 1)
    }
  }
  return preamble + output
}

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
    '<script type="module">' + shield(take(path)).replace(/<\/script/gi, '<\\/script') + '</script>')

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

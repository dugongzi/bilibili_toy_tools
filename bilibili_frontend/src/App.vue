<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import qwenworkLogo from './assets/qwenwork-logo.png'

type TaskKind = 'qwen_office' | 'cloud_drive'
type TaskLink = { label: string; url: string; code: string }
type Task = { kind: TaskKind; title: string; intro: string; instruction: string; skill_name: string; skill_description: string; description: string; links: TaskLink[] }
type Resource = { id: number; bvid: string; title: string; description: string; category: string; cover: string; tag: string; date: string; views: string; claims: number; duration: string; tasks: Task[] }
const image = (prompt: string) => `https://coresg-normal.trae.ai/api/ide/v1/text_to_image?prompt=${encodeURIComponent(prompt)}&image_size=landscape_16_9`
const creator = {
  mid: '3546738940',
  name: '小林同学',
  intro: '分享实用工具、开源项目与 AI 玩法',
  avatar: `https://coresg-normal.trae.ai/api/ide/v1/text_to_image?prompt=${encodeURIComponent('Friendly young East Asian male creator portrait, short black hair, cream sweatshirt, soft pale pink studio background, natural daylight, professional profile headshot, centered face, realistic photography, no text')}&image_size=square`,
}
const client = {
  name: '配套桌面端',
  perks: [['注册', '送会员'], ['每天', '送积分'], ['大模型', '免费用']] as [string, string][],
  os: 'Windows 10 / 11 · 官方原包 · 免费',
  downloadUrl: 'https://down.example.com/toysuite-setup.exe',
}
// 注意：kind 只是后端内部的数据分类（qwen_office / cloud_drive），仅用于前端选择渲染方式，
// 不要以「任务型 / 资料型」等术语直接展示给用户。
const resources: Resource[] = [
  { id: 1, bvid: 'BV1kx4y1J7Zt', title: '让 AI 帮你完成重复工作，搭建你的自动化工作流', description: '从零开始连接常用工具，把时间留给更重要的事。', category: 'AI 工具', cover: image('Professional editorial product photograph of a white mechanical keyboard and translucent pink glass connected workflow blocks on a pale pink desk, soft studio daylight, minimal clean composition, no text, landscape'), tag: '本周精选', date: '2026.12.12', views: '2.4 万', claims: 1286, duration: '12:36', tasks: [
    { kind: 'qwen_office', title: '自动整理当日下载文件', intro: '让 AI 按类型自动分类今天的下载文件，并生成一份整理报告。', instruction: '请帮我整理「下载」文件夹里的文件：按文档、图片、压缩包、安装包四类分别移动到对应子文件夹，重命名时保留原始扩展名，最后输出一份整理清单。', skill_name: '文件自动归档', skill_description: '自动扫描指定文件夹并按规则归档，输出处理结果。', description: '适合每天下载大量文件的同学，一次配置长期复用。', links: [{ label: '归档规则模板.download', url: 'https://pan.example.com/s/workflow-rule-01', code: 'wk7f' }] },
    { kind: 'cloud_drive', title: '工作流配置文件', intro: '视频里演示的完整工作流配置，导入即可使用。', instruction: '', skill_name: '', skill_description: '', description: '包含 3 条常用触发规则，可直接导入编辑器。', links: [{ label: '工作流配置.bundle', url: 'https://pan.example.com/s/workflow-bundle-01', code: '9dk2' }] },
  ] },
  { id: 2, bvid: 'BV1yG4y167Cz', title: '告别文件夹混乱！这套开源工具让整理变得简单', description: '自动归档、快速检索，你的个人文件管理指南。', category: '开源软件', cover: image('Minimal editorial 3d product render of mint green and cream physical file folders neatly stacked with a small green storage box on a pale sage surface, realistic paper textures, soft studio lighting, no text, landscape'), tag: '开源免费', date: '2026.12.10', views: '1.8 万', claims: 964, duration: '08:24', tasks: [
    { kind: 'cloud_drive', title: '开源整理工具安装包', intro: '视频中使用的整理工具，免安装版与安装版均已打包。', instruction: '', skill_name: '', skill_description: '', description: '支持 Windows 10 / 11，解压后运行即可。', links: [{ label: 'FileSorter 安装版.zip', url: 'https://pan.example.com/s/filesorter-setup', code: 'fs08' }, { label: 'FileSorter 免安装版.zip', url: 'https://pan.example.com/s/filesorter-portable', code: 'fs09' }] },
    { kind: 'qwen_office', title: '批量重命名助手', intro: '让 AI 按规则批量重命名文件，避免手动逐个修改。', instruction: '请把「素材」文件夹里的所有文件按「项目名-序号」的格式重命名，序号从 001 开始补齐三位，并保留原扩展名。', skill_name: '批量重命名', skill_description: '按指定规则批量修改文件名，执行前给出预览。', description: '适合整理素材、照片与项目文件。', links: [] },
  ] },
  { id: 3, bvid: 'BV1Hr4y1Y7St', title: '我的高效学习系统，把碎片知识串成一张网', description: '一套可以直接复用的笔记模板与知识管理方法。', category: '学习效率', cover: image('Top down editorial photograph of an open cream notebook with abstract blue diagrams, blue pencil and small cobalt geometric objects on a pale blue desk, clean composition, soft natural shadows, no readable text, landscape'), tag: '附配套模板', date: '2026.12.08', views: '3.1 万', claims: 1532, duration: '15:08', tasks: [
    { kind: 'cloud_drive', title: '笔记模板合集', intro: '视频里展示的全部笔记模板，含使用说明。', instruction: '', skill_name: '', skill_description: '', description: '包含日记、读书笔记、项目管理三套模板。', links: [{ label: '笔记模板合集.zip', url: 'https://pan.example.com/s/note-templates', code: 'nt31' }] },
    { kind: 'cloud_drive', title: '知识管理清单', intro: '建立个人知识库前，先用这份清单理清结构。', instruction: '', skill_name: '', skill_description: '', description: '一份可打印的检查清单，PDF 格式。', links: [{ label: '知识管理清单.pdf', url: 'https://pan.example.com/s/knowledge-checklist', code: '' }] },
  ] },
  { id: 4, bvid: 'BV1aT4y1k7Bm', title: '网盘资源整理指南，让每一份收藏都有归处', description: '从分类到备份，建立清晰好用的个人资源库。', category: '网盘神器', cover: image('Photorealistic minimal studio scene of a white cloud shaped sculpture above a lavender translucent storage cube, pale lilac background, delicate soft shadows, premium technology editorial, no text, landscape'), tag: '实用指南', date: '2026.12.06', views: '1.2 万', claims: 726, duration: '09:42', tasks: [
    { kind: 'cloud_drive', title: '网盘整理工具包', intro: '配套的目录模板与命名规范文档。', instruction: '', skill_name: '', skill_description: '', description: '含目录结构模板与命名规范说明。', links: [{ label: '网盘整理工具包.zip', url: 'https://pan.example.com/s/pan-kit', code: 'pk42' }, { label: '命名规范.pdf', url: 'https://pan.example.com/s/pan-naming', code: '' }] },
  ] },
  { id: 5, bvid: 'BV1Xs4y1v7fD', title: '这几个桌面小工具，让你的电脑更顺手', description: '轻量、好用、无负担，日常工作的小小升级。', category: '实用工具', cover: image('Minimal professional desk still life with a small orange desk lamp, cream wireless mouse and white modular organizer on warm peach background, soft studio daylight, realistic materials, no text, landscape'), tag: '装机必备', date: '2026.12.04', views: '2.0 万', claims: 1108, duration: '10:16', tasks: [
    { kind: 'cloud_drive', title: '桌面工具全家桶', intro: '视频中出现的全部小工具，统一打包。', instruction: '', skill_name: '', skill_description: '', description: '共 6 款工具，均为绿色免安装版本。', links: [{ label: '桌面工具全家桶.zip', url: 'https://pan.example.com/s/desk-tools', code: 'dt55' }] },
  ] },
  { id: 6, bvid: 'BV1qL4y1J7Gp', title: '给生活留一点空白，试试这些有趣的小网站', description: '在忙碌之间，发现几个让心情变好的角落。', category: '摸鱼一下', cover: image('Playful minimal editorial still life of a pale yellow ceramic coffee cup and small pastel green abstract rounded sculpture on butter yellow surface, calm sunlight, premium realistic photography, no text, landscape'), tag: '轻松一刻', date: '2026.12.02', views: '8,642', claims: 582, duration: '06:50', tasks: [
    { kind: 'cloud_drive', title: '有趣网站收藏夹', intro: '视频里提到的全部网站，整理成书签文件。', instruction: '', skill_name: '', skill_description: '', description: '导入浏览器书签即可使用。', links: [{ label: '有趣网站.html', url: 'https://pan.example.com/s/fun-sites', code: '' }] },
  ] },
  { id: 7, bvid: 'BV1We4y1t7Ns', title: '日常写作 AI 提示词，从空白到初稿的实用方法', description: '整理思路、搭建大纲，让写作更轻松。', category: 'AI 工具', cover: image('Minimal editorial studio photograph of a white typewriter with blush pink keys and a blank paper sheet on soft pink background, warm natural lighting, realistic tactile materials, no text, landscape'), tag: '提示词合集', date: '2026.11.29', views: '1.6 万', claims: 842, duration: '11:28', tasks: [
    { kind: 'qwen_office', title: '从主题到初稿', intro: '给 AI 一个主题，让它帮你输出结构清晰的文章初稿。', instruction: '我想写一篇关于「如何坚持阅读」的文章：请先给出 5 条不同角度的切入建议，我选定后你再输出包含开头、三个小标题段落、结尾的完整初稿，语言口语化不堆砌辞藻。', skill_name: '写作初稿生成', skill_description: '根据主题与角度生成结构完整的文章初稿。', description: '先定角度再成文，避免 AI 写得空泛。', links: [{ label: '写作提示词汇总.md', url: 'https://pan.example.com/s/writing-prompts', code: 'wp77' }] },
  ] },
  { id: 8, bvid: 'BV1zv4y1k7Rw', title: '用开源工具搭建一个属于自己的阅读空间', description: '收藏、阅读、回顾，把好内容慢慢留下来。', category: '开源软件', cover: image('Minimal editorial photograph of stacked cream and mint books with a small white e-reader showing a blank screen on sage green surface, realistic textures, soft natural daylight, no text, landscape'), tag: '开源免费', date: '2026.11.26', views: '1.1 万', claims: 645, duration: '13:20', tasks: [
    { kind: 'cloud_drive', title: '阅读空间部署包', intro: '视频里演示的开源阅读工具，含 Docker 配置文件。', instruction: '', skill_name: '', skill_description: '', description: '一条命令即可本地启动，附部署说明。', links: [{ label: '阅读空间部署包.zip', url: 'https://pan.example.com/s/reading-stack', code: 'rs66' }] },
    { kind: 'qwen_office', title: '导入并分类收藏', intro: '让 AI 把散落在各处的链接整理进阅读空间。', instruction: '请把这批收藏链接按「技术、设计、生活」三个标签分类，并为每一条生成一句不超过 20 字的摘要，最后输出可直接导入的 JSON 格式。', skill_name: '收藏分类整理', skill_description: '对链接批量打标签并生成摘要。', description: '适合一次性迁移大量收藏。', links: [] },
  ] },
]
const categories = ['全部资源', 'AI 工具', '开源软件', '学习效率', '网盘神器', '实用工具', '摸鱼一下']
const search = ref('')
const category = ref('全部资源')
const sort = ref('latest')
const limit = ref(6)
const matches = computed(() => resources.filter(item => (category.value === '全部资源' || item.category === category.value) && `${item.title} ${item.description} ${item.category}`.toLowerCase().includes(search.value.trim().toLowerCase())).sort((a, b) => sort.value === 'popular' ? b.claims - a.claims : b.date.localeCompare(a.date)))
const visibleResources = computed(() => matches.value.slice(0, limit.value))
watch([category, search], () => { limit.value = 6 })
const modal = ref<'claim' | 'free' | 'rank' | null>(null)
const selected = ref<Resource>(resources[0]!)
const eligibility = ref<'locked' | 'checking' | 'unlocked'>('locked')
// 提示词门控：真实对接时，后端只有在检测到用户点击「打开安装包链接」后才会下发提示词数据，
// 未检测到该动作前前端不得持有提示词内容。此处的 clientReady 仅为假数据阶段的本地模拟开关。
const clientReady = ref(false)
const copied = ref('')
let copyTimer: ReturnType<typeof setTimeout> | undefined
const steps = [
  { key: 'followed', label: `关注 ${creator.name}` },
  { key: 'liked', label: '点赞视频' },
  { key: 'coined', label: '投币视频' },
  { key: 'favorited', label: '收藏视频' },
]
const checks = ref<boolean[]>([false, false, false, false])
const toast = ref('')
let toastTimer: ReturnType<typeof setTimeout> | undefined
let checkTimer: ReturnType<typeof setTimeout> | undefined
const ranked = computed(() => [...resources].sort((a, b) => b.claims - a.claims).slice(0, 5))
const dialog = ref<HTMLElement | null>(null)
let previousFocus: HTMLElement | null = null
function notify(message: string) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.value = '' }, 3000)
}
function openModal(type: 'claim' | 'free' | 'rank', resource = resources[0]!) {
  previousFocus = document.activeElement as HTMLElement | null
  selected.value = resource
  eligibility.value = type === 'free' ? 'unlocked' : 'locked'
  clientReady.value = false
  copied.value = ''
  checks.value = [false, false, false, false]
  modal.value = type
  void nextTick(() => dialog.value?.focus())
}
function closeModal() {
  clearTimeout(checkTimer)
  clearTimeout(copyTimer)
  modal.value = null
  previousFocus?.focus()
}
function checkStatus() {
  eligibility.value = 'checking'
  checkTimer = setTimeout(() => {
    eligibility.value = checks.value.every(Boolean) ? 'unlocked' : 'locked'
    if (eligibility.value === 'locked') notify('请先完成下方领取条件')
  }, 650)
}
async function copyText(text: string, key = '') {
  try {
    await navigator.clipboard.writeText(text)
    copied.value = key
    clearTimeout(copyTimer)
    copyTimer = setTimeout(() => { copied.value = '' }, 1600)
    notify('已复制到剪贴板')
    return true
  } catch {
    notify('浏览器未允许复制，请检查剪贴板权限')
    return false
  }
}
type ToyEnv = { navigate?: (options: { type: string; id: string }) => Promise<unknown> }
async function goBilibili(type: 'space' | 'video', id: string) {
  const toy = (window as unknown as { toy?: ToyEnv }).toy
  if (toy?.navigate) {
    try { await toy.navigate({ type, id }); return } catch { /* 回退到浏览器打开 */ }
  }
  window.open(type === 'space' ? `https://space.bilibili.com/${id}` : `https://www.bilibili.com/video/${id}/`, '_blank', 'noopener,noreferrer')
}
function openClientDownload() {
  window.open(client.downloadUrl, '_blank', 'noopener,noreferrer')
}
function unlockClient() {
  // 用户点击「打开安装包链接」：真实对接时需上报该动作，后端检测到后才返回提示词数据，
  // 这里用 clientReady = true 模拟「后端已下发提示词」的状态。
  openClientDownload()
  clientReady.value = true
  notify('安装包链接已打开，提示词已解锁')
}
const modalTitle = computed(() => modal.value === 'rank' ? '三连排行榜' : modal.value === 'free' ? '你的最新福利，已准备好' : selected.value.title)
const modalSub = computed(() => {
  if (modal.value === 'rank') return '按资源领取次数排名，看看大家都在用什么'
  if (modal.value === 'free') return '✓ 最新福利 · 免三连直接领'
  if (eligibility.value === 'checking') return '正在检测关注与三连状态…'
  if (eligibility.value === 'unlocked') return '✓ 关注与三连验证已通过'
  return `${selected.value.category} · 完成关注与三连后自动解锁`
})
const modalSubOk = computed(() => modal.value !== 'rank' && (modal.value === 'free' || eligibility.value === 'unlocked'))
function handleDialogKey(event: KeyboardEvent) {
  if (event.key === 'Escape') closeModal()
  if (event.key !== 'Tab' || !dialog.value) return
  const elements = Array.from(dialog.value.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], input, select, [tabindex="0"]'))
  const first = elements[0], last = elements.at(-1)
  if (!first || !last) return
  if (event.shiftKey && (document.activeElement === first || document.activeElement === dialog.value)) { event.preventDefault(); last.focus() }
  else if (!event.shiftKey && (document.activeElement === last || document.activeElement === dialog.value)) { event.preventDefault(); first.focus() }
}
watch(modal, value => { document.body.style.overflow = value ? 'hidden' : '' })
onBeforeUnmount(() => { clearTimeout(toastTimer); clearTimeout(checkTimer); clearTimeout(copyTimer); document.body.style.overflow = '' })
</script>

<template>
  <svg class="icon-definitions" aria-hidden="true" xmlns="http://www.w3.org/2000/svg"><defs>
    <symbol id="i-box" viewBox="0 0 24 24"><rect x="3" y="6" width="18" height="15" rx="4"/><path d="m7 2 3 4m7-4-3 4M8 12v3m8-3v3m-6 3h4"/></symbol>
    <symbol id="i-arrow" viewBox="0 0 24 24"><path d="M5 12h14m-5-5 5 5-5 5"/></symbol>
    <symbol id="i-search" viewBox="0 0 24 24"><circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/></symbol>
    <symbol id="i-gift" viewBox="0 0 24 24"><rect x="3" y="8" width="18" height="4" rx="1"/><path d="M5 12v9h14v-9M12 8v13"/><path d="M12 8C5 8 5 2 8 3c2 0 4 5 4 5Zm0 0c7 0 7-6 4-5-2 0-4 5-4 5Z"/></symbol>
    <symbol id="i-rank" viewBox="0 0 24 24"><path d="M8 4h8v5a4 4 0 0 1-8 0V4Zm4 9v7m-4 0h8M8 6H4v2a4 4 0 0 0 4 4m8-6h4v2a4 4 0 0 1-4 4"/></symbol>
    <symbol id="i-play" viewBox="0 0 24 24"><path d="m9 5 11 7-11 7Z"/></symbol>
    <symbol id="i-download" viewBox="0 0 24 24"><path d="M12 3v12m-4-4 4 4 4-4M4 16v5h16v-5"/></symbol>
    <symbol id="i-copy" viewBox="0 0 24 24"><rect x="8" y="8" width="12" height="13" rx="2"/><path d="M16 8V3H3v13h5"/></symbol>
    <symbol id="i-check" viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></symbol>
    <symbol id="i-close" viewBox="0 0 24 24"><path d="m6 6 12 12M6 18 18 6"/></symbol>
    <symbol id="i-lock" viewBox="0 0 24 24"><rect x="5" y="10" width="14" height="11" rx="3"/><path d="M8 10V7a4 4 0 0 1 8 0v3m-4 5v2"/></symbol>
    <symbol id="i-grid" viewBox="0 0 24 24"><rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/></symbol>
  </defs></svg>

  <header class="site-header">
    <div class="header-inner">
      <a class="creator-profile" href="#library" :aria-label="`${creator.name}的资源库`"><img class="profile-avatar" :src="creator.avatar" :alt="`${creator.name}的头像`"/><span class="profile-details"><strong>{{ creator.name }}<span class="up-badge">UP 主</span></strong><small>{{ creator.intro }}</small></span></a>
      <nav aria-label="主导航"><a class="nav-active" href="#library">资源广场</a><button @click="openModal('rank')"><svg class="icon"><use href="#i-rank"/></svg>三连排行榜</button></nav>
      <button class="button header-follow" @click="notify('主页暂不可用，请稍后再试')">UP 主主页 <svg class="icon"><use href="#i-arrow"/></svg></button>
    </div>
  </header>

  <main class="page-container">
    <section class="hero-section">
      <div class="hero-content"><div class="eyebrow"><span class="status-dot"></span> 关注 + 三连对应视频即可领取 · 最新一期免三连</div><h1><span class="headline-sticker">别找了！</span><span class="headline-outline">资源在这！</span></h1><p>视频里用到的工具、源码和提示词，都在这里。</p><div class="hero-actions"><button class="button primary" @click="openModal('free')"><svg class="icon"><use href="#i-gift"/></svg>免费领取最新福利<svg class="icon"><use href="#i-arrow"/></svg></button><button class="text-link" @click="notify('关注入口暂不可用，请稍后再试')">+ 去关注 UP 主</button><div class="hero-counts"><span><strong>{{ resources.length }}</strong> 份资料</span><span><strong>{{ resources.length }}</strong> 个视频</span><span><strong>{{ categories.length - 1 }}</strong> 个分类</span></div></div></div>
      <div class="hero-art" aria-hidden="true"><div class="art-grid"></div><div class="orbit orbit-one"></div><div class="orbit orbit-two"></div><span class="art-label art-label-top"><svg class="icon"><use href="#i-check"/></svg> 精选实用资源</span><div class="tool-stack stack-back"></div><div class="tool-stack stack-front"><div class="tool-window"><span></span><span></span><span></span><i>TOOLBOX</i></div><div class="mascot"><div class="antenna"></div><div class="mascot-eyes"><i></i><i></i></div><div class="mascot-mouth"></div></div><div class="tool-caption"><span>你的灵感补给站</span><small>GOOD TOOLS, GOOD IDEAS.</small></div><div class="art-line"></div></div><span class="floating-tile tile-grid"><svg class="icon"><use href="#i-grid"/></svg></span><span class="floating-tile tile-gift"><svg class="icon"><use href="#i-gift"/></svg></span><span class="art-label art-label-bottom"><span class="status-dot"></span> 好用 · 有趣 · 免费分享</span></div>
    </section>

    <!-- 首页广告由前端展示，广告文案、权益及 client.downloadUrl 下载链接后续由后台配置。 -->
    <section class="promo-wrap" aria-label="千问办公重点推荐">
      <div class="promo-pc">
        <div class="pp-left">
          <div class="pp-brand"><span class="pp-mini"><img :src="qwenworkLogo" width="16" height="16" alt=""/></span><span>千问办公</span></div>
          <h2 class="pp-hl">你的 AI 办公搭子，<br/>让琐事交给 AI。</h2>
          <div class="pp-pills"><span class="pp-pill g">签到送积分</span><span class="pp-pill y">大模型免费用</span></div>
          <div class="pp-foot">首次激活电脑端送个人版会员</div>
          <svg class="pp-art" viewBox="0 0 210 210" fill="none" aria-hidden="true">
            <path d="M36 22l3 8 8 3-8 3-3 8-3-8-8-3 8-3 3-8Z" fill="#16ad56"/><path d="M174 34l2.2 5.8 5.8 2.2-5.8 2.2-2.2 5.8-2.2-5.8-5.8-2.2 5.8-2.2 2.2-5.8Z" fill="#fbbf24"/>
            <g transform="translate(48 34) rotate(-8 54 54)"><rect x="4" y="4" width="102" height="102" rx="26" fill="#fff"/><image :href="qwenworkLogo" x="21" y="21" width="68" height="68" preserveAspectRatio="xMidYMid meet"/></g>
            <g transform="translate(106 112)"><path d="M24 14c-6-12 2-20 10-22" stroke="#16ad56" stroke-width="3.5" stroke-linecap="round"/><path d="M34 18c8-10 20-12 28-6" stroke="#34d399" stroke-width="3.2" stroke-linecap="round"/><rect x="48" y="-4" width="7" height="7" rx="1.5" transform="rotate(24 48 -4)" fill="#fbbf24"/><path d="M14 26 42 54 6 66Z" fill="#ecfdf5" stroke="#15803d" stroke-width="1.5"/><path d="M12 36 33 57 9 64Z" fill="#16ad56" opacity=".82"/><ellipse cx="28" cy="40" rx="19" ry="6" transform="rotate(45 28 40)" fill="#15803d"/></g>
          </svg>
        </div>
        <div class="pp-right">
          <span class="pp-tag">重点推荐</span>
          <h3 class="pp-title">领到提示词，交给桌面端自动帮你做</h3>
          <p class="pp-desc">签到送积分，大模型免费用。首次激活电脑端送个人版会员。</p>
          <div class="pp-acts"><button class="pp-btn" type="button" @click="openClientDownload"><svg class="icon"><use href="#i-download"/></svg>免费下载电脑版</button><button class="pp-alt" type="button" @click="copyText(client.downloadUrl)">复制安装包链接</button></div>
        </div>
      </div>
      <div class="promo-mob">
        <div class="pm-ic"><img :src="qwenworkLogo" width="25" height="25" alt=""/></div>
        <div class="pm-body"><div class="pm-top"><span class="pm-tag">重点推荐</span><span class="pm-brand">千问办公</span></div><div class="pm-title">领到提示词，交给桌面端自动帮你做</div><div class="pm-sub">签到送积分 · 大模型免费用</div></div>
        <div class="pm-acts"><button class="pm-btn" type="button" @click="copyText(client.downloadUrl)">复制安装包链</button></div>
      </div>
    </section>

    <section id="library" class="library-section">
      <div class="section-heading"><div><div class="section-kicker">{{ creator.name }}的资源库</div><h2>最新收录 <span>{{ resources.length }} 份资料</span></h2><p>工具、源码、提示词，按需查找，免费领取。</p></div><label class="search-box"><svg class="icon"><use href="#i-search"/></svg><input v-model="search" placeholder="搜索工具、教程或关键词" aria-label="搜索资源"/><button v-if="search" class="icon-button" aria-label="清空搜索" @click="search = ''"><svg class="icon"><use href="#i-close"/></svg></button><kbd v-else>搜索</kbd></label></div>
      <div class="filter-row"><div class="category-tabs" aria-label="资源分类"><button v-for="item in categories" :key="item" :class="{ active: category === item }" :aria-pressed="category === item" @click="category = item">{{ item }}<span v-if="item === '全部资源'">{{ resources.length }}</span></button></div><label class="sort-control"><select v-model="sort" aria-label="资源排序"><option value="latest">最新发布</option><option value="popular">最多领取</option></select></label></div>
      <p class="results-note" aria-live="polite">共 {{ matches.length }} 份资源<span>每一份分享，都有一点新发现</span></p>
      <div v-if="visibleResources.length" class="resource-grid"><article v-for="item in visibleResources" :key="item.id" class="resource-card" role="link" tabindex="0" :aria-label="`观看视频：${item.title}`" @click="goBilibili('video', item.bvid)" @keydown.enter.self.prevent="goBilibili('video', item.bvid)"><button class="cover-button" :aria-label="`观看视频：${item.title}`" @click.stop="goBilibili('video', item.bvid)"><img :src="item.cover" :alt="`${item.category}资源专题封面`" :loading="item.id > 3 ? 'lazy' : 'eager'"/><span class="cover-tag">{{ item.tag }}</span><span class="duration">{{ item.duration }}</span><span class="cover-play"><svg class="icon"><use href="#i-play"/></svg></span></button><div class="card-content"><div class="card-meta"><span class="category-label" :class="`category-${item.id % 4}`">{{ item.category }}</span><time>{{ item.date }}</time></div><h3><button @click.stop="goBilibili('video', item.bvid)">{{ item.title }}</button></h3><p>{{ item.description }}</p><div class="card-stats"><span><svg class="icon"><use href="#i-play"/></svg>{{ item.views }} 播放</span><span><svg class="icon"><use href="#i-gift"/></svg>{{ item.claims.toLocaleString() }} 次领取</span></div><div class="card-actions"><button class="claim-button" @click.stop="openModal('claim', item)"><svg class="icon"><use href="#i-download"/></svg>领取资源</button><button class="watch-button" @click.stop="goBilibili('video', item.bvid)">看视频 <svg class="icon"><use href="#i-arrow"/></svg></button></div></div></article></div>
      <div v-else class="empty-state"><svg class="icon"><use href="#i-search"/></svg><h3>暂时没有找到相关资源</h3><p>换个关键词，或看看其他分类吧。</p><button class="button" @click="search = ''; category = '全部资源'">查看全部资源</button></div>
      <div class="load-more"><button v-if="limit < matches.length" class="button" @click="limit += 6">展开更多资源 <span>↓</span></button><p v-else>已经看到全部啦，好工具还在持续更新中</p></div>
    </section>

    <section class="benefit-bar" aria-label="领取流程"><div><span class="benefit-icon"><svg class="icon"><use href="#i-grid"/></svg></span><div><strong>精选资源，持续更新</strong><p>实用工具与教程，一站收集</p></div></div><div><span class="benefit-icon"><svg class="icon"><use href="#i-play"/></svg></span><div><strong>视频讲解，上手更快</strong><p>每份资源都有对应使用指南</p></div></div><div><span class="benefit-icon"><svg class="icon"><use href="#i-gift"/></svg></span><div><strong>三连支持，免费领取</strong><p>你的支持，是持续分享的动力</p></div></div></section>

    <section class="creator-strip"><img class="creator-avatar" :src="creator.avatar" :alt="`${creator.name}的头像`"/><div><h2>关注 {{ creator.name }}，不错过下一份好资源。</h2><p>{{ creator.intro }}</p></div><button class="button" @click="notify('关注入口暂不可用，请稍后再试')">+ 去关注 UP 主 <svg class="icon"><use href="#i-arrow"/></svg></button></section>
    <footer class="site-footer"><span>关注 {{ creator.name }} + 三连对应视频，即可免费领取资源</span><small>资源来自公开网络整理，仅供学习交流</small></footer>
  </main>

  <Teleport to="body">
    <div v-if="modal" class="modal-backdrop" @click.self="closeModal"><section ref="dialog" class="modal" role="dialog" aria-modal="true" aria-labelledby="modal-title" aria-describedby="modal-description" tabindex="-1" @keydown="handleDialogKey"><button class="icon-button modal-close" aria-label="关闭弹窗" @click="closeModal"><svg class="icon"><use href="#i-close"/></svg></button>
      <div class="modal-head"><span class="modal-cover"><img v-if="modal !== 'rank'" :src="selected.cover" :alt="`${selected.category}资源封面`"/><svg v-else class="icon"><use href="#i-rank"/></svg></span><div><h2 id="modal-title">{{ modalTitle }}</h2><p id="modal-description" :class="{ 'ok-sub': modalSubOk }">{{ modalSub }}</p></div></div>

      <template v-if="modal === 'rank'"><ol class="rank-list"><li v-for="(item, index) in ranked" :key="item.id"><span class="rank-number" :class="{ 'rank-top': index < 3 }">{{ String(index + 1).padStart(2, '0') }}</span><div><strong>{{ item.title }}</strong><small>{{ item.category }}</small></div><span class="rank-total">{{ item.claims.toLocaleString() }}<small>次领取</small></span></li></ol><button class="button full-width" @click="notify('暂无更新')">刷新排行榜</button></template>

      <p v-else-if="eligibility === 'checking'" class="status-line"><svg class="icon spin"><use href="#i-lock"/></svg>正在检测关注与三连状态…</p>

      <template v-else-if="eligibility === 'locked'">
        <ul class="checklist"><li v-for="(step, index) in steps" :key="step.key" :class="{ done: checks[index] }"><svg class="icon"><use :href="checks[index] ? '#i-check' : '#i-lock'"/></svg><span>{{ step.label }}</span><small>{{ checks[index] ? '已完成' : '待完成' }}</small><input :id="`check-${step.key}`" v-model="checks[index]" type="checkbox" :aria-label="step.label"/></li></ul>
        <p class="helper">去 B 站完成关注与三连后返回此页，会自动重新检测。状态同步可能需要 1~3 秒。</p>
        <div class="go-actions"><button class="button primary" @click="goBilibili('space', creator.mid)"><svg class="icon"><use href="#i-gift"/></svg>去关注 UP 主</button><button class="button" @click="goBilibili('video', selected.bvid)"><svg class="icon"><use href="#i-play"/></svg>去视频三连</button></div>
        <button class="button full-width soft" @click="checkStatus">我已完成，重新检测</button>
      </template>

      <template v-else>
        <div class="success-note"><svg class="icon"><use href="#i-check"/></svg>{{ modal === 'free' ? '免三连福利 · 直接领取' : '领取成功' }}</div>
        <div class="client-card">
          <div class="client-head"><span class="panel-icon"><svg class="icon"><use href="#i-box"/></svg></span><div><strong>{{ client.name }} · 解锁配套提示词</strong><p>网页 AI 无法操作本地电脑环境 · 获取客户端后立即解锁提示词</p></div></div>
          <div class="client-perks"><div v-for="[top, bottom] in client.perks" :key="top"><span>{{ top }}</span><strong>{{ bottom }}</strong></div></div>
          <button v-if="!clientReady" class="button primary full-width" @click="unlockClient"><svg class="icon"><use href="#i-download"/></svg>打开安装包链接 · 解锁提示词</button>
          <div v-else class="client-done"><svg class="icon"><use href="#i-check"/></svg>安装包链接已打开 · 提示词已解锁<button class="mini-button" @click="unlockClient">重新打开</button></div>
          <small class="client-os">{{ client.os }} · 打开后在电脑上完成安装</small>
        </div>
        <div class="task-list">
          <div v-for="(task, ti) in selected.tasks" :key="ti" class="task-block">
            <div class="task-head"><strong>{{ task.title }}</strong></div>
            <p class="task-intro">{{ task.intro }}</p>
            <!-- 提示词面板：真实对接时，提示词内容需由后端在检测到用户点击「打开安装包链接」后才下发，
                 前端不得提前持有该数据；此处的 clientReady 仅为假数据阶段的本地模拟开关。 -->
            <div v-if="task.kind === 'qwen_office'" class="prompt-panel" :class="{ locked: !clientReady }">
              <strong>{{ clientReady ? task.skill_name : '提示词（获取上方安装包后立即解锁）' }}</strong>
              <p>{{ clientReady ? task.skill_description : '网页端无法操作本地电脑环境，装好客户端后回来复制。' }}</p>
              <button class="text-link" :disabled="!clientReady" @click="copyText(task.instruction, `instr-${ti}`)">{{ copied === `instr-${ti}` ? '已复制提示词 ✓' : '复制提示词' }} <svg class="icon"><use href="#i-copy"/></svg></button>
            </div>
            <div v-if="task.links.length" class="pan-links">
              <div class="pan-heading">{{ task.description }}</div>
              <ul><li v-for="(link, li) in task.links" :key="li"><strong>{{ link.label }}</strong><button class="mini-button" @click="copyText(link.url, `url-${ti}-${li}`)">{{ copied === `url-${ti}-${li}` ? '已复制 ✓' : '复制链接' }}</button><button v-if="link.code" class="mini-button" @click="copyText(link.code, `code-${ti}-${li}`)">{{ copied === `code-${ti}-${li}` ? '已复制 ✓' : '复制提取码' }}</button></li></ul>
            </div>
          </div>
        </div>
      </template>
    </section></div>
    <Transition name="toast"><div v-if="toast" class="toast-message" role="status"><svg class="icon"><use href="#i-check"/></svg>{{ toast }}</div></Transition>
  </Teleport>
</template>

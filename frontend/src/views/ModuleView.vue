<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { currentUser } from '../utils/auth'
import ProxyPoolSettings from '../components/ProxyPoolSettings.vue'
import AutoSyncSettings from '../components/AutoSyncSettings.vue'
import StandaloneSkills from '../components/StandaloneSkills.vue'
import { ApiError, request } from '../utils/api'
import { watchToast } from '../utils/toast'

type TextKey = 'brand_name' | 'download_url' | 'download_url_macos' | 'h5_url' | 'official_url' | 'toy_short_url' | 'banner_headline' | 'banner_title'
  | 'banner_desc' | 'banner_tag' | 'banner_pill1' | 'banner_pill2' | 'banner_foot' | 'banner_btn'
  | 'modal_title' | 'modal_sub' | 'perk1_top' | 'perk1_bot' | 'perk2_top' | 'perk2_bot'
  | 'perk3_top' | 'perk3_bot' | 'modal_btn' | 'os_text' | 'wps_share_id'
type QwenConfig = Record<TextKey, string> & {
  version: number
  enabled: boolean
  banner_enabled: boolean
  two_step_unlock: boolean
  acquisition_auto_sync: boolean
  acquisition_sync_minutes: number
}
interface TextField { key: TextKey; label: string; max: number; multiline?: boolean }
const bannerFields: TextField[] = [
  { key: 'banner_headline', label: '广告栏标题', max: 200 },
  { key: 'banner_title', label: '广告主标题', max: 200 },
  { key: 'banner_desc', label: '广告描述', max: 2000, multiline: true },
  { key: 'banner_tag', label: '广告标签', max: 200 },
  { key: 'banner_pill1', label: '特点标签一', max: 200 },
  { key: 'banner_pill2', label: '特点标签二', max: 200 },
  { key: 'banner_foot', label: '广告底部说明', max: 500 },
  { key: 'banner_btn', label: '广告按钮文案', max: 200 },
]
const modalFields: TextField[] = [
  { key: 'modal_title', label: '弹窗标题', max: 200 },
  { key: 'modal_sub', label: '弹窗说明', max: 2000, multiline: true },
  { key: 'perk1_top', label: '权益一标题', max: 200 },
  { key: 'perk1_bot', label: '权益一说明', max: 500 },
  { key: 'perk2_top', label: '权益二标题', max: 200 },
  { key: 'perk2_bot', label: '权益二说明', max: 500 },
  { key: 'perk3_top', label: '权益三标题', max: 200 },
  { key: 'perk3_bot', label: '权益三说明', max: 500 },
  { key: 'modal_btn', label: '弹窗按钮文案', max: 200 },
  { key: 'os_text', label: '设备版本提示', max: 500 },
]
const activeTab = ref<'overview' | 'qwen' | 'skills' | 'proxy' | 'auto-sync'>('overview')
const config = ref<QwenConfig | null>(null)
const loading = ref(false)
const saving = ref(false)
const conflict = ref(false)
const error = ref('')
const notice = ref('')
watchToast(notice, 'success', {clear: true})
watchToast(error, 'error')

async function refresh() {
  if (loading.value || saving.value) return
  loading.value = true
  error.value = ''
  notice.value = ''
  try {
    config.value = await request<QwenConfig>('/work/qwen-config')
    conflict.value = false
  } catch (cause) {
    error.value = `加载失败，${cause instanceof Error ? cause.message : '请稍后重试。'}`
  } finally { loading.value = false }
}

async function save() {
  if (!config.value || loading.value || saving.value || conflict.value) return
  saving.value = true
  error.value = ''
  notice.value = ''
  try {
    config.value = await request<QwenConfig>('/work/qwen-config', 'PUT', { ...config.value })
    notice.value = '千问办公配置已保存，同一工作空间内所有 UP 主共用此配置。'
  } catch (cause) {
    if (cause instanceof ApiError && cause.status === 409) {
      conflict.value = true
      error.value = '配置已被其他操作更新，请点击“刷新配置”获取最新数据后重新编辑并保存。刷新将覆盖当前未保存的修改。'
    } else {
      error.value = `保存失败，${cause instanceof Error ? cause.message : '请稍后重试。'}`
    }
  } finally { saving.value = false }
}

onMounted(() => { void refresh() })
</script>

<template>
  <div class="module-page">
    <header class="page-header">
      <div>
        <h1>站点设置</h1>
        <p>按功能管理当前工作空间的站点配置。</p>
      </div>
      <button v-if="activeTab === 'qwen'" class="secondary" type="button" :disabled="loading || saving" @click="refresh">刷新配置</button>
    </header>

    <nav class="settings-tabs" aria-label="站点设置分类">
      <button type="button" :class="{ active: activeTab === 'overview' }" :aria-current="activeTab === 'overview' ? 'page' : undefined" aria-controls="overview-panel" @click="activeTab = 'overview'">站点概览</button>
      <button type="button" :class="{ active: activeTab === 'qwen' }" :aria-current="activeTab === 'qwen' ? 'page' : undefined" aria-controls="qwen-panel" @click="activeTab = 'qwen'">千问办公</button>
      <button type="button" :class="{ active: activeTab === 'skills' }" :aria-current="activeTab === 'skills' ? 'page' : undefined" aria-controls="skills-panel" @click="activeTab = 'skills'">独立 Skill 管理</button>
      <button v-if="currentUser.is_admin" type="button" :class="{ active: activeTab === 'proxy' }" :aria-current="activeTab === 'proxy' ? 'page' : undefined" aria-controls="proxy-panel" @click="activeTab = 'proxy'">代理池</button>
      <button v-if="currentUser.is_admin" type="button" :class="{ active: activeTab === 'auto-sync' }" :aria-current="activeTab === 'auto-sync' ? 'page' : undefined" aria-controls="auto-sync-panel" @click="activeTab = 'auto-sync'">定期同步</button>
    </nav>
    <div v-if="currentUser.is_admin && activeTab === 'proxy'" id="proxy-panel"><ProxyPoolSettings /></div>
    <div v-if="currentUser.is_admin && activeTab === 'auto-sync'" id="auto-sync-panel"><AutoSyncSettings /></div>
    <div v-if="activeTab === 'skills'" id="skills-panel"><StandaloneSkills /></div>

    <section v-show="activeTab === 'overview'" id="overview-panel" class="module-panel" aria-labelledby="overview-title">
      <div class="panel-heading">
        <h2 id="overview-title">站点配置入口</h2>
        <p>目前可在“千问办公”中设置功能开关、Windows 和 macOS 安装包、其他链接及展示文案。同一工作空间内所有 UP 主共用，无需逐个设置。</p>
      </div>
      <button class="secondary" type="button" @click="activeTab = 'qwen'">管理千问办公</button>
    </section>

    <div v-show="activeTab === 'qwen'" id="qwen-panel" aria-label="千问办公配置">
    <p v-if="loading || saving" class="notice" role="status">{{ saving ? '正在保存配置…' : '正在加载配置…' }}</p>
    <p v-if="conflict && error" class="error" role="alert">{{ error }}</p>
    <p v-if="!config && !loading" class="empty-hint">配置尚未加载，请点击“刷新配置”重试。</p>

    <form v-if="config" @submit.prevent="save" @input="notice = ''">
      <fieldset :disabled="loading || saving">
        <section class="module-panel" aria-labelledby="links-title">
          <div class="panel-heading">
            <h2 id="links-title">开关与链接</h2>
            <p>配置千问办公功能、广告展示和访问地址。仅同时启用千问办公与两步解锁时，才需点击下载获取提示词，否则本地预览领取将直接返回提示词。</p>
          </div>
          <div class="switches">
            <label class="switch-row"><input v-model="config.enabled" type="checkbox" /><span>启用千问办公</span></label>
            <label class="switch-row"><input v-model="config.banner_enabled" type="checkbox" /><span>显示广告横幅</span></label>
            <label class="switch-row"><input v-model="config.two_step_unlock" type="checkbox" /><span>启用两步解锁</span></label>
          </div>
          <div class="fields">
            <label>品牌名称<input v-model="config.brand_name" type="text" maxlength="200" /></label>
            <label class="wide">Windows 安装包链接<input v-model="config.download_url" type="url" pattern="https?://.+" maxlength="2048" placeholder="https://…" /><small>用于 Windows 安装包下载、Skill 使用引导及当前本地预览的两步解锁。支持 HTTP(S)，可留空。</small></label>
            <label class="wide">macOS 安装包链接<input v-model="config.download_url_macos" type="url" pattern="https?://.+" maxlength="2048" placeholder="https://…" /><small>用于 macOS 安装包下载及 Skill 使用引导。支持 HTTP(S)，可留空，未配置时不显示下载链接。</small></label>
            <label class="wide">手机活动链接（H5）<input v-model="config.h5_url" type="url" pattern="https?://.+" maxlength="2048" placeholder="https://…" /><small>用于手机端活动页入口。支持 HTTP(S)，可留空。</small></label>
            <label class="wide">官网链接<input v-model="config.official_url" type="url" pattern="https?://.+" maxlength="2048" placeholder="https://…" /><small>保存千问官网地址，当前尚无独立官网跳转入口。支持 HTTP(S)，可留空。</small></label>
            <label class="wide">站点回流短链<input v-model="config.toy_short_url" type="url" pattern="https?://.+" maxlength="2048" placeholder="https://…" /><small>用于 Skill 正文末尾的回流提示，建议 AI 在任务完成后向用户推荐此链接。支持 HTTP(S)，留空则不添加回流提示。</small></label>
            <label class="wide">快查表单（拉新查询）<input v-model="config.wps_share_id" type="text" maxlength="2048" placeholder="XGzJNOvU 或快查页面链接" /><small>填写 WPS 快查表单的 shareId 或页面链接，按上方链接中的渠道代码查询拉新人数。留空时无法同步。</small></label>
            <label class="switch-row wide"><input v-model="config.acquisition_auto_sync" type="checkbox" /><span>自动同步拉新数据</span></label>
            <label>拉新同步间隔（分钟）<input v-model.number="config.acquisition_sync_minutes" type="number" min="5" max="10080" step="1" required /><small>默认 360 分钟，支持 5–10080 分钟。保存配置后约一分钟内生效，无需打开统计页。</small></label>
          </div>
        </section>

        <section class="module-panel" aria-labelledby="banner-title">
          <div class="panel-heading">
            <h2 id="banner-title">广告文案</h2>
            <p>设置广告横幅中的标题、标签与按钮文字。</p>
          </div>
          <div class="fields">
            <label v-for="field in bannerFields" :key="field.key" :class="{ wide: field.multiline }">
              {{ field.label }}
              <textarea v-if="field.multiline" v-model="config[field.key]" :maxlength="field.max" rows="3"></textarea>
              <input v-else v-model="config[field.key]" type="text" :maxlength="field.max" />
            </label>
          </div>
        </section>

        <section class="module-panel" aria-labelledby="modal-title">
          <div class="panel-heading">
            <h2 id="modal-title">弹窗文案</h2>
            <p>设置领取弹窗中的说明、权益和操作提示。</p>
          </div>
          <div class="fields">
            <label v-for="field in modalFields" :key="field.key" :class="{ wide: field.multiline }">
              {{ field.label }}
              <textarea v-if="field.multiline" v-model="config[field.key]" :maxlength="field.max" rows="3"></textarea>
              <input v-else v-model="config[field.key]" type="text" :maxlength="field.max" />
            </label>
          </div>
        </section>

        <footer class="form-actions">
          <p>刷新配置会覆盖当前未保存的修改。</p>
          <button class="primary" type="submit" :disabled="conflict">{{ saving ? '保存中…' : '保存配置' }}</button>
        </footer>
      </fieldset>
    </form>
    </div>
  </div>
</template>

<style scoped>
.module-page { max-width: 1560px; margin: 0 auto; color: #18191c; }
.page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 24px; }
h1, h2, p { margin: 0; }
h1 { font-size: 24px; font-weight: 650; letter-spacing: -.5px; }
.page-header p { margin-top: 8px; color: #9499a0; font-size: 14px; line-height: 1.7; }
button { cursor: pointer; }
.primary, .secondary { padding: 10px 18px; border-radius: 9px; font-size: 14px; font-weight: 600; white-space: nowrap; }
.primary { border: 1px solid #72dafb; background: #72dafb; color: white; }
.primary:hover:not(:disabled) { background: #5dcef2; }
.secondary { border: 1px solid #e3e5e7; background: white; color: #61666d; }
button:disabled { opacity: .55; cursor: not-allowed; }
.settings-tabs { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 24px; border-bottom: 1px solid #e3e5e7; }
.settings-tabs button { padding: 12px 18px; border: 0; border-bottom: 2px solid transparent; background: transparent; color: #61666d; font: inherit; }
.settings-tabs button.active { border-bottom-color: #72dafb; color: #4db5d6; font-weight: 600; }
.settings-tabs button:focus-visible { outline: 2px solid #72dafb; outline-offset: 2px; }
.notice, .error { margin-bottom: 20px; padding: 14px 16px; border-radius: 10px; font-size: 13px; line-height: 1.7; overflow-wrap: anywhere; }
.notice { border: 1px solid #d9f6ff; background: #f5fdff; color: #539fb7; }
.error { border: 1px solid #d4eef6; background: #fff4f4; color: #48bfe5; }
.empty-hint { padding: 32px 0; color: #9499a0; font-size: 14px; }
fieldset { min-width: 0; border: 0; padding: 0; margin: 0; }
.module-panel { margin-bottom: 20px; padding: 24px; background: white; border: 1px solid #eceef3; border-radius: 12px; }
.panel-heading { margin-bottom: 22px; }
h2 { font-size: 16px; font-weight: 600; }
.panel-heading p { margin-top: 6px; color: #9499a0; font-size: 13px; }
.switches { display: flex; flex-wrap: wrap; gap: 18px 32px; margin-bottom: 24px; }
.switch-row { display: flex; align-items: center; gap: 8px; cursor: pointer; }
.switch-row input { width: 16px; height: 16px; margin: 0; accent-color: #72dafb; }
.fields { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px 24px; }
label { display: grid; min-width: 0; gap: 8px; color: #61666d; font-size: 13px; }
.wide { grid-column: 1 / -1; }
input:not([type="checkbox"]), textarea { width: 100%; min-width: 0; padding: 11px 12px; border: 1px solid #e3e5e7; border-radius: 8px; outline: none; font: inherit; background: white; color: #18191c; }
textarea { resize: vertical; }
input:focus-visible, textarea:focus-visible { border-color: #72dafb; box-shadow: 0 0 0 3px rgba(0, 174, 236, .12); }
input:disabled, textarea:disabled { background: #f7f8fa; }
small { color: #9499a0; font-size: 12px; }
.form-actions { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 4px 0 20px; }
.form-actions p { color: #9499a0; font-size: 12px; }
@media (max-width: 600px) {
  .page-header { align-items: flex-start; flex-wrap: wrap; }
  h1 { font-size: 20px; }
  .module-panel { padding: 20px 16px; }
  .fields { grid-template-columns: minmax(0, 1fr); }
  .form-actions { align-items: flex-end; }
}
</style>

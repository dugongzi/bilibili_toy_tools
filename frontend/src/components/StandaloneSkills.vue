<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { request } from '../utils/api'
interface Skill { id: string; name: string; description: string; expires_at: number | null; expired: boolean; url?: string; read_count: number; last_read_at: string | null }
const rows = ref<Skill[]>([]), name = ref(''), description = ref(''), instruction = ref(''), duration = ref('604800')
const customSeconds = ref(3600)
const busy = ref(false), error = ref(''), notice = ref('')
async function load() { rows.value = await request<Skill[]>('/work/skills') }
async function create() {
  busy.value = true; error.value = ''; notice.value = ''
  try {
    const row = await request<Skill>('/work/skills', 'POST', { name: name.value, description: description.value, instruction: instruction.value, duration_seconds: duration.value ? duration.value === 'custom' ? customSeconds.value : Number(duration.value) : null })
    rows.value.unshift(row); notice.value = '链接已创建，可在列表中复制'
    name.value = ''; description.value = ''; instruction.value = ''
  } catch (e) { error.value = e instanceof Error ? e.message : '创建失败' } finally { busy.value = false }
}
async function action(work: () => Promise<void>) {
  busy.value = true; error.value = ''
  try { await work() } catch (e) { error.value = e instanceof Error ? e.message : '操作失败' } finally { busy.value = false }
}
async function remove(row: Skill) { if (!confirm('确认撤销此链接？撤销后将无法访问。')) return; await action(async () => { await request(`/work/skills/${row.id}`, 'DELETE'); await load() }) }
async function copy(row: Skill) { await action(async () => { await navigator.clipboard.writeText(row.url!); notice.value = '链接已复制' }) }
async function reset(row: Skill) { if (!confirm('重置后旧链接立即失效，确定继续？')) return; await action(async () => { await request(`/work/skills/${row.id}/link`, 'POST'); await load(); notice.value = '链接已重置，请复制新链接' }) }
onMounted(() => { void load().catch(e => error.value = e.message) })
</script>
<template>
  <div class="standalone-skills">
    <section class="module-panel"><div class="panel-heading"><h2>新建独立 Skill 链接</h2><p>此处创建的 Skill 与视频任务分开管理。沿用千问办公客户端识别，请求头识别无法保证客户端身份。</p></div>
      <form class="fields" @submit.prevent="create">
        <label>Skill 名称<input v-model="name" required maxlength="200"></label>
        <label>有效时长<select v-model="duration"><option value="3600">1 小时</option><option value="86400">1 天</option><option value="604800">7 天</option><option value="2592000">30 天</option><option value="custom">自定义</option><option value="">永久有效</option></select></label>
        <label v-if="duration === 'custom'">有效秒数<input v-model.number="customSeconds" type="number" min="60" max="3153600000" step="1" required></label>
        <label class="wide">简介<input v-model="description" maxlength="2000"></label>
        <label class="wide">Skill 指令<textarea v-model="instruction" required maxlength="20000" rows="10" /></label>
        <div class="wide"><button class="primary" :disabled="busy">{{ busy ? '创建中…' : '创建链接' }}</button></div>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p><p v-if="notice" class="notice" role="status">{{ notice }}</p>
    </section>
    <section class="module-panel"><div class="panel-heading"><h2>已创建的独立链接</h2></div>
      <p>成功读取仅统计返回 Skill 内容的 GET 请求，不代表任务完成，也不按访客去重。重置链接保留累计数据，撤销会删除该 Skill 及其统计。</p>
      <p v-if="!rows.length" class="empty-hint">暂无独立 Skill 链接</p>
      <button class="secondary" :disabled="busy" @click="action(load)">刷新列表与统计</button>
      <div v-for="row in rows" :key="row.id" class="skill-row"><div><strong>{{ row.name }}</strong><p>{{ row.description || '无简介' }}</p><p>成功读取 {{ row.read_count }} 次 · 最近读取 {{ row.last_read_at ? new Date(row.last_read_at).toLocaleString('zh-CN') : '暂无' }}</p><small>{{ row.expires_at ? `到期时间 ${new Date(row.expires_at * 1000).toLocaleString()}` : '永久有效' }}<span v-if="row.expired"> · 已过期</span></small><input :value="row.url" readonly aria-label="Skill 链接"></div><div class="actions"><button class="secondary" :disabled="busy || row.expired" @click="copy(row)">复制链接</button><button class="secondary" :disabled="busy" @click="reset(row)">重置链接</button><button class="secondary" :disabled="busy" @click="remove(row)">撤销</button></div></div>
    </section>
  </div>
</template>
<style scoped>
.module-panel{margin-bottom:20px;padding:24px;background:white;border:1px solid #eceef3;border-radius:12px}.panel-heading{margin-bottom:22px}.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px 24px}.fields label{display:grid;gap:8px;color:#61666d;font-size:13px}.wide{grid-column:1/-1}input,textarea,select{width:100%;padding:11px 12px;border:1px solid #e3e5e7;border-radius:8px;font:inherit}textarea{resize:vertical}.skill-row{display:flex;justify-content:space-between;align-items:center;gap:16px;padding:16px 0;border-top:1px solid #eceef3}.skill-row p{margin:6px 0;color:#61666d}.skill-row small{color:#9499a0}.actions{display:flex;gap:8px}.error{color:#c33}.notice{color:#27849e}.empty-hint{color:#9499a0}.primary,.secondary{padding:9px 14px;border-radius:8px;cursor:pointer}.primary{background:#72dafb;color:white;border:0}.secondary{background:white;border:1px solid #e3e5e7}@media(max-width:600px){.fields{grid-template-columns:1fr}.skill-row{align-items:flex-start;flex-direction:column}}
</style>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request, ApiError } from '../utils/api'
import { creators, videos, loadError, loading, refreshWorkData, errorMessage } from '../utils/demo'
import { validateRecommendation, recommendationConflicts, type RecommendationInput, type RecommendationScheme, type RecommendationRule } from '../utils/growth'

const schemes = ref<RecommendationScheme[]>([])
const busy = ref(false)
const error = ref('')
const notice = ref('')
const draft = ref<RecommendationInput | null>(null)
const editing = ref<RecommendationScheme | null>(null)
const deleting = ref<RecommendationScheme | null>(null)
const labels = { latest: '最新视频', hot: '最火视频（领取排行）', selected: '指定视频' }
const conflicts = computed(() => draft.value ? recommendationConflicts(draft.value, schemes.value, editing.value?.id) : [])
const quotaTotal = computed(() => draft.value?.rules.reduce((sum, rule) => sum + (rule.quota ?? 0), 0) ?? 0)
async function loadSchemes() { schemes.value = (await request<{ items: RecommendationScheme[] }>('/work/recommendations')).items }
async function refresh() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try { await Promise.all([loadSchemes(), refreshWorkData()]) }
  catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
function open(scheme?: RecommendationScheme) {
  editing.value = scheme ?? null
  draft.value = scheme ? JSON.parse(JSON.stringify({ name: scheme.name, enabled: scheme.enabled, allow_cross_creator: scheme.allow_cross_creator, creator_ids: scheme.creator_ids, count: scheme.count, rules: scheme.rules })) : {
    name: '', enabled: true, allow_cross_creator: false, creator_ids: [], count: 6,
    rules: [{ kind: 'latest', probability: 0, quota: 2, limit: 10, days: 7, items: [] },
      { kind: 'hot', probability: 0, quota: 2, limit: 10, days: 7, items: [] },
      { kind: 'selected', probability: 0, quota: 2, limit: 10, days: 7, items: [] }],
  }
  if (draft.value && draft.value.rules.some(rule => rule.quota == null)) {
    const value = draft.value
    const amounts = value.rules.map(rule => value.count * rule.probability / 100)
    const quotas = amounts.map(Math.floor)
    const remaining = value.count - quotas.reduce((sum, quota) => sum + quota, 0)
    amounts.map((amount, index) => ({index, remainder: amount - quotas[index]!}))
      .sort((a, b) => b.remainder - a.remainder).slice(0, remaining)
      .forEach(({index}) => { quotas[index] = quotas[index]! + 1 })
    value.rules.forEach((rule, index) => { rule.quota = quotas[index]! })
  }
  error.value = ''
  notice.value = ''
}
function addRule() { draft.value?.rules.push({ kind: 'latest', probability: 0, quota: 0, limit: 10, days: 7, items: [] }) }
function setKind(rule: RecommendationRule) { if (rule.kind !== 'selected') rule.items = [] }
async function save() {
  if (!draft.value || busy.value) return
  const problems = validateRecommendation(draft.value)
  if (problems.length || conflicts.value.length) { error.value = problems.join(' ') || '同一作者最多启用一个推荐方案，请先处理冲突。'; return }
  busy.value = true
  error.value = ''
  try {
    const body = { ...draft.value, name: draft.value.name.trim(), ...(editing.value ? { version: editing.value.version } : {}) }
    const saved = await request<RecommendationScheme>(`/work/recommendations${editing.value ? `/${editing.value.id}` : ''}`, editing.value ? 'PUT' : 'POST', body)
    schemes.value = [...schemes.value.filter(scheme => scheme.id !== saved.id), saved]
    draft.value = null
    notice.value = '推荐方案已保存。'
  } catch (cause) {
    error.value = errorMessage(cause)
    if (cause instanceof ApiError && cause.status === 409) await loadSchemes().catch(() => {})
  } finally { busy.value = false }
}
async function remove() {
  if (!deleting.value || busy.value) return
  busy.value = true
  error.value = ''
  try {
    const target = deleting.value
    await request(`/work/recommendations/${target.id}?version=${target.version}`, 'DELETE')
    schemes.value = schemes.value.filter(scheme => scheme.id !== target.id)
    deleting.value = null
    notice.value = '推荐方案已删除。'
  } catch (cause) { error.value = errorMessage(cause) }
  finally { busy.value = false }
}
async function reloadEditor() {
  const id = editing.value?.id
  await refresh()
  if (error.value) return
  if (id) {
    const latest = schemes.value.find(scheme => scheme.id === id)
    if (latest) open(latest)
    else { draft.value = null; error.value = '该方案已被删除。' }
  }
}
onMounted(() => { void refresh() })
</script>

<template>
  <div class="recommendations-page">
    <header><div><h1>推荐方案</h1><p>为多位作者配置推荐规则，同一作者最多启用一个方案。</p></div><div class="actions"><button :disabled="busy || loading" @click="refresh">刷新数据</button><button :disabled="busy || loading" @click="open()">新建方案</button></div></header>
    <p v-if="busy" role="status">正在处理…</p><p v-if="error || loadError" class="error" role="alert">{{ error || loadError }}</p><p v-if="notice" role="status">{{ notice }}</p>
    <section class="panel"><p v-if="!busy && !schemes.length">暂无推荐方案。</p><div class="table-wrap"><table v-if="schemes.length"><thead><tr><th>名称</th><th>状态</th><th>作者</th><th>数量 / 规则</th><th>操作</th></tr></thead><tbody><tr v-for="scheme in schemes" :key="scheme.id"><td>{{ scheme.name }}</td><td>{{ scheme.enabled ? '启用' : '停用' }} · {{ scheme.allow_cross_creator ? '允许跨账号' : '仅本账号' }}</td><td>{{ scheme.creator_ids.map(id => creators.find(creator => creator.id === id)?.name ?? '已删除作者').join('、') }}</td><td>{{ scheme.count }} 条 · {{ scheme.rules.map(rule => `${labels[rule.kind]} ${rule.quota != null ? `${rule.quota} 个` : `${rule.probability}%（旧方案）`}`).join(' / ') }}</td><td><div class="actions"><button :disabled="busy" @click="open(scheme)">编辑</button><button class="danger" :disabled="busy" @click="deleting = scheme; error = ''">删除</button></div></td></tr></tbody></table></div></section>
    <section v-if="draft" class="panel" aria-labelledby="editor-title">
      <h2 id="editor-title">{{ editing ? '编辑推荐方案' : '新建推荐方案' }}</h2>
      <form @submit.prevent="save"><fieldset :disabled="busy || loading" class="editor">
        <label>名称<input v-model="draft.name" maxlength="200" required></label>
        <label class="check"><input v-model="draft.enabled" type="checkbox">启用方案</label>
        <div>
          <label class="check"><input v-model="draft.allow_cross_creator" type="checkbox">允许推荐其他账号的视频</label>
          <p>{{ draft.allow_cross_creator ? '指定视频可来自同一工作空间内已配置 Toy 入口的其他账号。最新、热门和补位仍只使用当前账号的视频。' : '只推荐当前 UP 主的视频。其他账号的指定视频会保留在方案中，但不会推送。' }}</p>
        </div>
        <fieldset class="authors"><legend>作者（可多选，最多 100 位）</legend><label v-for="creator in creators" :key="creator.id" class="check"><input v-model="draft.creator_ids" type="checkbox" :value="creator.id">{{ creator.name }}（{{ creator.uid }}）</label><p v-if="!creators.length">暂无作者，请先导入作者。</p><label v-for="id in draft.creator_ids.filter(id => !creators.some(creator => creator.id === id))" :key="id" class="check error"><input v-model="draft.creator_ids" type="checkbox" :value="id">已删除作者 {{ id }}，请取消勾选</label></fieldset>
        <label>推荐数量（1–12）<input v-model.number="draft.count" type="number" min="1" max="12" step="1" required></label>
        <p :class="quotaTotal === draft.count ? '' : 'error'">固定名额合计 {{ quotaTotal }} 个，需等于每批推荐数量 {{ draft.count }} 个。旧概率方案在编辑时按比例转换为固定名额，保存后生效。</p>
        <p v-if="conflicts.length" class="error" role="alert">启用冲突 · {{ conflicts.map(scheme => scheme.name).join('、') }} 已覆盖所选作者。请修改作者或先停用冲突方案。</p>
        <fieldset v-for="(rule, index) in draft.rules" :key="index" class="rule"><legend>规则 {{ index + 1 }}</legend>
          <label>类型<select v-model="rule.kind" @change="setKind(rule)"><option v-for="(label, key) in labels" :key="key" :value="key">{{ label }}</option></select></label>
          <label>每批固定名额（0 表示停用该规则）<input v-model.number="rule.quota" type="number" min="0" :max="draft.count" step="1" required></label>
          <label>候选数量（1–100）<input v-model.number="rule.limit" type="number" min="1" max="100" step="1" required></label>
          <label v-if="rule.kind === 'hot'">领取排行天数<select v-model.number="rule.days"><option v-for="day in [1, 3, 7, 30, 90]" :key="day" :value="day">{{ day }} 天</option></select></label>
          <template v-if="rule.kind === 'selected'">
            <div v-for="(item, itemIndex) in rule.items" :key="itemIndex" class="selected-item">
              <label>指定视频<select v-model="item.video_id" required><option value="">请选择视频</option><option v-if="item.video_id && !videos.some(video => video.id === item.video_id)" :value="item.video_id">已删除视频，请重新选择</option><option v-for="video in videos" :key="video.id" :value="video.id">{{ video.title }} · {{ video.bvid }}</option></select></label>
              <label>权重（1–100）<input v-model.number="item.weight" type="number" min="1" max="100" step="1" required></label><button type="button" class="danger" @click="rule.items.splice(itemIndex, 1)">移除视频</button>
            </div>
            <button type="button" :disabled="rule.items.length >= 100" @click="rule.items.push({ video_id: '', weight: 1 })">添加指定视频</button>
            <p>指定视频需已配置任务。权重影响规则内的抽取顺序。</p>
            <p v-if="!rule.items.length" class="warning">当前指定视频池为空，此规则不会产生推荐。</p>
          </template>
          <button type="button" class="danger" :disabled="draft.rules.length <= 1" @click="draft.rules.splice(index, 1)">删除规则</button>
        </fieldset>
        <p>最新与最火从当前资源页作者的视频中选择，最火按所选天数的领取人数排序。各规则先满足固定名额，全批视频去重。候选不足时先由其他已启用规则补足，仍有空位则自动补入当前作者其他已配置任务的视频，按最新优先排列。排除当前领取视频，总候选不足时实际数量会减少。</p>
        <button type="button" :disabled="draft.rules.length >= 100" @click="addRule">添加规则</button>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <div class="actions"><button type="button" @click="draft = null">取消</button><button v-if="editing" type="button" @click="reloadEditor">刷新并重新编辑</button><button type="submit" :disabled="quotaTotal !== draft.count || !!conflicts.length">保存方案</button></div>
      </fieldset></form>
    </section>
    <div v-if="deleting" class="overlay"><section class="panel confirm" role="dialog" aria-modal="true" aria-labelledby="delete-title"><h2 id="delete-title">删除推荐方案</h2><p>确认删除“{{ deleting.name }}”？此操作无法撤销。</p><p v-if="error" class="error" role="alert">{{ error }}</p><div class="actions"><button :disabled="busy" @click="deleting = null">取消</button><button class="danger" :disabled="busy" @click="remove">确认删除</button></div></section></div>
  </div>
</template>

<style scoped>
.recommendations-page { display: grid; gap: 20px; max-width: 1560px; margin: auto; color: #505767; font-size: 13px; }
header, .actions { display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap; } .actions { justify-content: flex-start; }
h1 { margin: 0; color: #383d4b; font-size: 24px; } h2 { font-size: 16px; margin-top: 0; } p { line-height: 1.7; color: #737b8b; }
.panel { min-width: 0; padding: 24px; background: white; border: 1px solid #eceef3; border-radius: 11px; }
button { border: 0; border-radius: 6px; padding: 9px 14px; cursor: pointer; color: #5898ac; background: #f0fbff; } button:disabled { opacity: .5; cursor: not-allowed; } .danger { color: #3f9bb8; background: #f0fbff; }
.editor { display: grid; gap: 16px; border: 0; padding: 0; margin: 0; min-width: 0; } label { display: grid; gap: 7px; min-width: 0; } input, select { min-width: 0; max-width: 100%; box-sizing: border-box; padding: 9px; border: 1px solid #e8eaf0; border-radius: 6px; background: white; color: #4b5060; font: inherit; }
.check { display: flex; align-items: center; gap: 8px; padding: 5px; } .authors { max-height: 240px; overflow: auto; } .rule, .authors { border: 1px solid #e8eaf0; border-radius: 8px; padding: 16px; min-width: 0; } .rule { display: grid; gap: 12px; }
.selected-item { display: grid; grid-template-columns: minmax(0, 1fr) 140px auto; gap: 12px; align-items: end; } .error { color: #3f9bb8; } .warning { color: #a27638; } .table-wrap { overflow: auto; } table { width: 100%; border-collapse: collapse; text-align: left; } th, td { padding: 12px; border-bottom: 1px solid #f0f1f5; } th { background: #f8f9fb; }
.overlay { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; background: #20242f80; padding: 20px; } .confirm { max-width: 480px; }
@media (max-width: 600px) { .selected-item { grid-template-columns: minmax(0, 1fr); } .panel { padding: 16px; } }
</style>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { allRecords, request, saveRecord } from '../utils/api'

interface Category { id: string; name: string; version: number; associated_count: number }
const route = useRoute()
const space = computed(() => route.meta.workspace === 'benchmark' ? 'benchmark' : 'work')
const kind = ref<'creator' | 'video'>('creator')
const categories = ref<Category[]>([])
const name = ref('')
const creating = ref(false)
const createName = ref('')
const createKind = ref<'creator' | 'video'>('creator')
const editing = ref<Category | null>(null)
const deleting = ref<Category | null>(null)
const busy = ref(false)
const loading = ref(false)
const error = ref('')
const notice = ref('')
let sequence = 0
const path = computed(() => `/${space.value}/categories`)
async function load() {
  const run = ++sequence
  loading.value = true
  error.value = ''
  try {
    const rows = await allRecords(`${path.value}?kind=${kind.value}`)
    if (run === sequence) categories.value = rows.map(row => ({ id: row.id, name: row.name!, version: row.version, associated_count: row.associated_count ?? 0 }))
  } catch (cause) { if (run === sequence) error.value = cause instanceof Error ? cause.message : '加载失败' }
  finally { if (run === sequence) loading.value = false }
}
watch([space, kind], () => { categories.value = []; editing.value = null; deleting.value = null; name.value = ''; notice.value = ''; void load() }, { immediate: true, flush: 'sync' })
watch(space, () => { creating.value = false; createName.value = '' })
function openCreate() {
  if (busy.value || loading.value) return
  createName.value = ''
  createKind.value = kind.value
  error.value = ''
  creating.value = true
}
function closeCreate() {
  if (busy.value) return
  creating.value = false
  createName.value = ''
  error.value = ''
}
async function create() {
  if (!creating.value || busy.value || loading.value) return
  const targetKind = createKind.value
  const targetPath = path.value
  busy.value = true
  error.value = ''
  try {
    await saveRecord(`${targetPath}?kind=${targetKind}`, { name: createName.value }, false)
    if (targetPath !== path.value) return
    creating.value = false
    createName.value = ''
    if (kind.value !== targetKind) kind.value = targetKind
    else await load()
    notice.value = '分类已创建。'
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '创建失败' }
  finally { busy.value = false }
}
async function save() {
  if (!editing.value || busy.value || loading.value) return
  busy.value = true
  error.value = ''
  try {
    await saveRecord(`${path.value}/${editing.value.id}?kind=${kind.value}`, { name: name.value, version: editing.value.version }, true)
    editing.value = null
    name.value = ''
    notice.value = '分类已保存。'
    await load()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '保存失败' }
  finally { busy.value = false }
}
async function remove() {
  if (!deleting.value || busy.value || loading.value) return
  busy.value = true
  error.value = ''
  try {
    const result = await request<{ affected_count: number }>(`${path.value}/${deleting.value.id}?kind=${kind.value}&version=${deleting.value.version}`, 'DELETE')
    if (editing.value?.id === deleting.value.id) { editing.value = null; name.value = '' }
    deleting.value = null
    notice.value = `分类已删除，已解除 ${result.affected_count} 个关联，账号和视频均保留。`
    await load()
  } catch (cause) { error.value = cause instanceof Error ? cause.message : '删除失败' }
  finally { busy.value = false }
}
</script>

<template>
  <main class="categories-page">
    <header><div><h1>分类管理</h1><p>{{ space === 'work' ? '仅当前用户可见，各用户独立管理。' : '已登录用户共享对标分类。' }}账号分类与视频分类分别管理，可多选关联。</p></div><button :disabled="busy || loading" @click="load">刷新数据</button></header>
    <div v-if="error" class="error" role="alert">{{ error }}</div><p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <section class="panel">
      <div class="toolbar"><label>分类类型<select v-model="kind" :disabled="busy"><option value="creator">账号分类</option><option value="video">视频分类</option></select></label><button class="primary" type="button" :disabled="busy || loading" @click="openCreate">创建分类</button></div>
      <form v-if="editing" @submit.prevent="save"><label>重命名分类<input v-model="name" maxlength="120" required :disabled="busy || loading"></label><button class="primary" :disabled="busy || loading">保存</button><button type="button" :disabled="busy" @click="editing = null; name = ''">取消编辑</button></form>
      <p v-if="loading" role="status">正在加载…</p>
      <table v-else><thead><tr><th>名称</th><th>关联{{ kind === 'creator' ? '账号' : '视频' }}数</th><th>操作</th></tr></thead><tbody><tr v-for="category in categories" :key="category.id"><td>{{ category.name }}</td><td>{{ category.associated_count }}</td><td><button :disabled="busy" @click="editing = category; name = category.name">重命名</button><button :disabled="busy" @click="deleting = category">删除</button></td></tr></tbody></table>
      <p v-if="!loading && !categories.length && !error">暂无分类。</p>
    </section>
    <div v-if="creating" class="modal-backdrop">
      <section class="dialog" role="dialog" aria-modal="true" aria-labelledby="create-category-title">
        <header><h2 id="create-category-title">创建分类</h2><button type="button" :disabled="busy" @click="closeCreate">关闭</button></header>
        <form class="create-form" @submit.prevent="create">
          <label>分类名称<input v-model="createName" maxlength="120" required :disabled="busy || loading"></label>
          <label>分类类型<select v-model="createKind" :disabled="busy || loading"><option value="creator">账号分类</option><option value="video">视频分类</option></select></label>
          <p v-if="error" class="error" role="alert">{{ error }}</p>
          <footer><button type="button" :disabled="busy" @click="closeCreate">取消</button><button class="primary" type="submit" :disabled="busy || loading">{{ busy ? '正在创建…' : '创建分类' }}</button></footer>
        </form>
      </section>
    </div>
    <div v-if="deleting" class="modal-backdrop"><section class="dialog" role="dialog" aria-modal="true" aria-labelledby="delete-category-title"><h2 id="delete-category-title">删除分类</h2><p>确认删除“{{ deleting.name }}”？当前关联 {{ deleting.associated_count }} 个{{ kind === 'creator' ? '账号' : '视频' }}。删除仅解除分类关联，保留账号和视频。</p><p v-if="error" class="error" role="alert">{{ error }}</p><footer><button :disabled="busy" @click="deleting = null">取消</button><button class="primary" :disabled="busy || loading" @click="remove">确认删除</button></footer></section></div>
  </main>
</template>

<style scoped>
.categories-page { max-width: 1560px; margin: 0 auto; color: #737b8b; }
header, footer, .toolbar, form { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
header { justify-content: space-between; margin-bottom: 24px; } h1 { margin: 0; color: #383d4b; font-size: 24px; } h2 { font-size: 16px; color: #383d4b; } p { font-size: 12px; line-height: 1.7; }
.panel { padding: 24px; border: 1px solid #eceef3; border-radius: 11px; background: white; }
.toolbar { margin-bottom: 22px; align-items: flex-end; } .primary { color: white; background: #7dcee7; }
button { padding: 9px 13px; border: 0; border-radius: 6px; color: #717989; background: #f4f5f8; font: inherit; font-size: 12px; cursor: pointer; } button:disabled { opacity: .5; cursor: not-allowed; }
form { align-items: flex-end; } label { display: grid; gap: 7px; font-size: 12px; } input, select { min-height: 36px; padding: 0 10px; border: 1px solid #e9ebf0; border-radius: 6px; color: inherit; background: white; font: inherit; }
.create-form { display: grid; align-items: stretch; } .create-form input, .create-form select { box-sizing: border-box; width: 100%; }
table { margin-top: 24px; width: 100%; border-collapse: collapse; text-align: left; font-size: 12px; } th, td { padding: 12px; border-bottom: 1px solid #f0f1f5; } th { background: #f8f9fb; font-weight: 400; } td button { margin-right: 8px; }
.error, .notice { padding: 12px; border-radius: 7px; margin-bottom: 14px; } .error { color: #4491a9; background: #fff5f5; } .notice { color: #56886c; background: #f5fbf7; }
.modal-backdrop { position: fixed; z-index: 100; inset: 0; display: grid; place-items: center; padding: 16px; background: #26253270; } .dialog { width: min(100%, 420px); box-sizing: border-box; padding: 24px; border-radius: 12px; background: white; } footer { justify-content: flex-end; margin-top: 20px; }
</style>

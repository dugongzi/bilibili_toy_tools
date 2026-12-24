<script setup lang="ts">
import {onBeforeUnmount, onMounted, ref, watch} from 'vue'
import {apiFetch} from '../api'
import {hasResourcePhrase, resolveResourcePhrase} from '../resource-phrase.mjs'

const props = defineProps<{videoId?: string}>()
type Result = {video_id: string; unlock_token: string; title: string; entry: string; url: string}
const emit = defineEmits<{
  resolved: [result: Result]
  copy: [url: string]
}>()
const text = ref('')
const field = ref<HTMLTextAreaElement | null>(null)
const result = ref<Result | null>(null)
const message = ref('')
const loading = ref(false)
let version = 0
let timer: ReturnType<typeof setTimeout> | undefined
let controller: AbortController | undefined

function cancel() {
  ++version
  clearTimeout(timer)
  controller?.abort()
  loading.value = false
}

async function resolve() {
  cancel()
  const current = version
  controller = new AbortController()
  loading.value = true
  result.value = null
  message.value = ''
  try {
    const data = await resolveResourcePhrase(text.value, apiFetch,
      AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]), props.videoId)
    if (current !== version) return
    result.value = data
    message.value = '口令验证成功。'
    emit('resolved', data)
  } catch (error) {
    if (current === version) message.value = error instanceof Error ? error.message : '解析失败，请重试。'
  } finally {
    if (current === version) loading.value = false
  }
}

watch(text, value => {
  cancel()
  result.value = null
  message.value = ''
  if (value.length <= 4096 && hasResourcePhrase(value)) timer = setTimeout(() => { void resolve() }, 350)
}, {flush: 'sync'})
onBeforeUnmount(cancel)
onMounted(() => field.value?.focus())
</script>

<template>
  <div class="phrase-decoder">
    <label for="resource-phrase">资源口令文案</label>
    <textarea id="resource-phrase" ref="field" v-model="text" rows="2" maxlength="4096"
              placeholder="粘贴完整口令文案，自动解析" spellcheck="false" autocomplete="off" />
    <div class="phrase-actions"><button class="button primary" type="button" :disabled="loading || !text.trim()" @click="resolve">{{ loading ? '正在解析…' : '解析口令' }}</button>
      <button v-if="text" class="button" type="button" @click="text = ''">清空</button></div>
    <p v-if="message || loading" class="helper" role="status" aria-live="polite">{{ message || '正在解析，请稍候…' }}</p>
    <div v-if="result" class="prompt-panel phrase-result"><strong>{{ result.title }}</strong><div class="phrase-actions">
      <button class="button" type="button" @click="emit('copy', result.url)">复制链接</button>
      <a class="button primary" :href="result.url" target="_blank" rel="noopener noreferrer" referrerpolicy="no-referrer">打开链接</a>
    </div></div>
  </div>
</template>

<style scoped>
.phrase-decoder { display: grid; gap: 10px; margin: 16px 0; }
.phrase-decoder p { margin: 0; overflow-wrap: anywhere; }
.phrase-decoder label { font-weight: 700; }
.phrase-decoder textarea { box-sizing: border-box; width: 100%; min-width: 0; padding: 10px; resize: vertical; font: inherit; border: 2px solid var(--ink); border-radius: 5px; }
.phrase-actions { display: flex; flex-wrap: wrap; gap: 12px; }
.phrase-result { display: grid; gap: 10px; margin: 0; overflow-wrap: anywhere; }
</style>

<script setup lang="ts">
import { computed } from 'vue'

defineOptions({ name: 'RuntimeLogJson' })
const props = defineProps<{ value: unknown; depth?: number }>()
const entries = computed(() => props.value !== null && typeof props.value === 'object' ? Object.entries(props.value) : null)
function literal(value: unknown) { return JSON.stringify(value) ?? String(value) }
function kind(value: unknown) { return value === null ? 'null' : typeof value }
</script>

<template>
  <details v-if="entries" :open="(depth ?? 0) < 2" class="json-node">
    <summary>{{ Array.isArray(value) ? '数组' : '对象' }} <span>{{ entries.length }} 项</span></summary>
    <div v-if="entries.length" class="json-children">
      <div v-for="[key, item] in entries" :key="key" class="json-row">
        <span class="json-key">{{ key }}</span>
        <RuntimeLogJson :value="item" :depth="(depth ?? 0) + 1" />
      </div>
    </div>
    <span v-else class="json-empty">{{ Array.isArray(value) ? '[]' : '{}' }}</span>
  </details>
  <span v-else class="json-value" :class="`json-${kind(value)}`">{{ literal(value) }}</span>
</template>

<style scoped>
.json-node { min-width: 0; }
summary { cursor: pointer; color: #b9c5d7; user-select: none; }
summary span, .json-empty { color: #7e8da3; margin-left: 6px; }
.json-children { margin: 5px 0 5px 5px; padding-left: 14px; border-left: 1px solid #334155; }
.json-row { display: grid; grid-template-columns: minmax(80px, max-content) minmax(0, 1fr); gap: 14px; padding: 3px 0; }
.json-key { color: #7dcfff; overflow-wrap: anywhere; }
.json-value { white-space: pre-wrap; overflow-wrap: anywhere; user-select: text; }
.json-string { color: #b4d88b; }
.json-number { color: #e8b879; }
.json-boolean { color: #c5a3ef; }
.json-null { color: #8794a8; }
</style>

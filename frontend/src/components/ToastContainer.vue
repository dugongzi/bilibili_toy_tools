<script setup lang="ts">
import { dismissToast, toasts } from '../utils/toast'
</script>

<template>
  <Teleport to="body">
    <section class="toast-stack" aria-label="操作通知" aria-live="polite" aria-relevant="additions">
      <TransitionGroup name="toast">
        <div v-for="toast in toasts" :key="toast.id" class="toast-item" :class="`toast-${toast.kind}`" :role="toast.kind === 'error' ? 'alert' : 'status'">
          <span class="toast-icon" aria-hidden="true">{{ toast.kind === 'success' ? '✓' : toast.kind === 'error' ? '!' : 'i' }}</span>
          <div class="toast-content">
            <div class="toast-message">{{ toast.message }}</div>
            <details v-if="toast.details?.lines.length" class="toast-details"><summary>{{ toast.details.label }}（{{ toast.details.lines.length }} 条）</summary><ul><li v-for="(line, index) in toast.details.lines" :key="index">{{ line }}</li></ul></details>
            <template v-if="toast.sync">
              <div v-if="toast.sync.running" class="sync-summary">{{ toast.sync.total === null ? '正在获取数量' : `详情 ${toast.sync.done} / ${toast.sync.total}` }} · 跳过 {{ toast.sync.failures.length }} 条</div>
              <progress v-if="toast.sync.running && toast.sync.total !== null && toast.sync.total > 0" :value="toast.sync.done" :max="toast.sync.total" aria-label="视频同步进度" />
              <details v-if="toast.sync.failures.length"><summary>查看跳过的 {{ toast.sync.failures.length }} 条</summary><ul><li v-for="(failure, index) in toast.sync.failures" :key="index">{{ failure.bvid }} · {{ failure.message || '详情读取失败' }}</li></ul></details>
              <div v-if="!toast.sync.running" class="sync-actions"><button v-if="toast.sync.refresh" type="button" @click="toast.sync.refresh(); dismissToast(toast.id)">刷新确认</button><button v-if="toast.sync.retry" type="button" @click="toast.sync.retry(); dismissToast(toast.id)">重新同步</button></div>
            </template>
          </div>
          <button type="button" aria-label="关闭通知" @click="dismissToast(toast.id)">×</button>
        </div>
      </TransitionGroup>
    </section>
  </Teleport>
</template>

<style scoped>
.toast-stack { position: fixed; z-index: 10000; top: 20px; right: 20px; width: min(390px, calc(100vw - 32px)); display: grid; gap: 10px; pointer-events: none; }
.toast-item { display: flex; align-items: flex-start; gap: 10px; padding: 13px 14px; border: 2px solid #171717; border-radius: 7px; background: white; box-shadow: 3px 3px #171717; color: #171717; font: 600 13px/1.5 system-ui, sans-serif; pointer-events: auto; }
.toast-icon { flex: 0 0 21px; display: grid; place-items: center; width: 21px; height: 21px; border: 2px solid #171717; border-radius: 50%; background: #a5e8fb; line-height: 1; }
.toast-success .toast-icon { background: #ffef00; }.toast-error .toast-icon { background: #ffc3bd; }
.toast-content { flex: 1; min-width: 0; max-height: 55vh; overflow-y: auto; }.toast-message { white-space: pre-wrap; overflow-wrap: anywhere; }.sync-summary { margin-top: 5px; color: #536a74; font-size: 12px; } progress { width: 100%; height: 6px; accent-color: #00aeec; } details { margin-top: 7px; font-size: 12px; } summary { cursor: pointer; } ul { max-height: 160px; overflow-y: auto; margin: 6px 0 0; padding-left: 18px; font-weight: 400; overflow-wrap: anywhere; }.sync-actions { display: flex; gap: 8px; margin-top: 8px; }.sync-actions button { font-size: 12px; border: 1px solid #171717; border-radius: 3px; padding: 4px 7px; }
.toast-details ul { max-height: 180px; }
button { border: 0; background: transparent; padding: 0 2px; color: #171717; font-size: 21px; line-height: 1; cursor: pointer; }
.toast-enter-active, .toast-leave-active { transition: opacity .18s ease, transform .18s ease; }.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(-7px); }
@media (max-width: 480px) { .toast-stack { top: 12px; right: 16px; } }
@media (prefers-reduced-motion: reduce) { .toast-enter-active, .toast-leave-active { transition: none; } }
</style>

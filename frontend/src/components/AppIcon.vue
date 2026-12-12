<script setup lang="ts">
/**
 * 线性图标集：统一 24 视口、1.7 描边，颜色继承 currentColor。
 * 新增图标时在下方模板中补一个 <g v-else-if> 分支，并扩展 IconName 联合类型。
 */
export type IconName =
  | 'dashboard'
  | 'site'
  | 'resource'
  | 'content'
  | 'settings'
  | 'promotion'
  | 'campaign'
  | 'diagnostics'

defineProps<{ name: IconName }>()
</script>

<template>
  <svg
    class="app-icon"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.7"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
  >
    <g v-if="name === 'dashboard'">
      <rect x="3" y="3" width="7.5" height="8.5" rx="2" />
      <rect x="13.5" y="3" width="7.5" height="5.5" rx="2" />
      <rect x="3" y="15" width="7.5" height="6" rx="2" />
      <rect x="13.5" y="12" width="7.5" height="9" rx="2" />
    </g>
    <g v-else-if="name === 'site'">
      <circle cx="12" cy="12" r="9" />
      <path d="M3 12h18" />
      <path d="M12 3c2.6 3.2 2.6 14.8 0 18" />
      <path d="M12 3c-2.6 3.2-2.6 14.8 0 18" />
    </g>
    <g v-else-if="name === 'resource'">
      <rect x="2.5" y="4.5" width="19" height="15" rx="3" />
      <path d="m10.2 9.3 5.2 2.7-5.2 2.7z" fill="currentColor" stroke="none" />
    </g>
    <g v-else-if="name === 'content'">
      <rect x="4.5" y="3.5" width="15" height="17" rx="2.5" />
      <path d="M8.5 8h7M8.5 12h7M8.5 16h4.5" />
    </g>
    <g v-else-if="name === 'settings'">
      <path d="M4 7h9M18.5 7H20M4 12h3M12.5 12H20M4 17h6M15.5 17H20" />
      <circle cx="15.5" cy="7" r="2.2" />
      <circle cx="9.5" cy="12" r="2.2" />
      <circle cx="12.5" cy="17" r="2.2" />
    </g>
    <g v-else-if="name === 'promotion'">
      <path d="M3.5 10v4h3l4.5 3.5v-11L6.5 10h-3Z" />
      <path d="M14.5 8.6a4.6 4.6 0 0 1 0 6.8" />
      <path d="M17.6 6a8.6 8.6 0 0 1 0 12" />
    </g>
    <g v-else-if="name === 'campaign'">
      <path d="m12 3.5 2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8L3.5 9.7l5.9-.9z" />
    </g>
    <g v-else-if="name === 'diagnostics'">
      <path d="M3 13h3.6l2-5.4 3 10.2 2.4-6.6H21" />
    </g>
  </svg>
</template>

<style scoped>
.app-icon {
  width: 1em;
  height: 1em;
  flex: none;
}
</style>

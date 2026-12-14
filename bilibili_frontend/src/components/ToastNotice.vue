<script setup lang="ts">
defineProps<{ message: string }>()
const emit = defineEmits<{ 'update:message': [value: string] }>()
</script>

<template>
  <Teleport to="body">
    <div v-if="message" class="toast-message" role="status">
      <span>{{ message }}</span>
      <button type="button" aria-label="关闭提示" @click="emit('update:message', '')">×</button>
    </div>
  </Teleport>
</template>

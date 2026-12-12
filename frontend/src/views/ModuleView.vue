<script setup lang="ts">
import { RouterLink } from 'vue-router'
import AppIcon from '../components/AppIcon.vue'
</script>

<template>
  <div class="module-page">
    <h1>站点设置</h1>
    <section class="module-panel">
      <span class="empty-symbol"><AppIcon name="settings" /></span>
      <h2>功能规划中</h2>
      <p>后续将在这里配置本站基础信息</p>
      <RouterLink to="/dashboard">返回概览 →</RouterLink>
    </section>
  </div>
</template>

<style scoped>
.module-page { max-width: 1560px; margin: 0 auto; }
h1 { font-size: 24px; font-weight: 650; letter-spacing: -.5px; margin: 0 0 28px; }
.module-panel { min-height: 390px; display: flex; flex-direction: column; align-items: center; justify-content: center; text-align: center; padding: 32px 24px; background: white; border: 1px solid #eceef3; border-radius: 12px; }
.empty-symbol { display: grid; place-items: center; width: 70px; height: 70px; border-radius: 20px; background: #faf5f8; color: #dba9bc; font-size: 32px; margin-bottom: 20px; }
h2 { font-size: 15px; font-weight: 500; color: #747e8f; margin: 0; }
p { font-size: 12px; color: #acb2be; margin: 10px 0 24px; line-height: 1.8; }
a { font-size: 12px; color: #e67c9b; text-decoration: none; }
@media (max-width: 600px) { .module-panel { min-height: 320px; padding: 24px 14px; } }
</style>

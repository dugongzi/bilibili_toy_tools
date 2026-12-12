import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  devtools: {
    // Remove this `apply` property to enable devtools for build as well
    apply: 'serve',
  },
  plugins: [vue()],
  // 与后端共用仓库根目录的 .env，保持单一配置源
  envDir: fileURLToPath(new URL('..', import.meta.url)),
  // 额外暴露 ADMIN_ 前缀变量（管理员账号，仅用于后端接入前的演示登录）
  envPrefix: ['VITE_', 'ADMIN_'],
})

/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 管理员登录邮箱（来自仓库根目录 .env，仅用于后端接入前的演示登录） */
  readonly ADMIN_EMAIL: string
  /** 管理员登录密码（来自仓库根目录 .env，仅用于后端接入前的演示登录） */
  readonly ADMIN_PASSWORD: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}

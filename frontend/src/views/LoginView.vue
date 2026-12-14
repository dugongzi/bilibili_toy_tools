<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { login } from '../utils/auth'
import { apiMode } from '../utils/api'

const router = useRouter()

const email = ref('')
const password = ref('')
const showPassword = ref(false)
const remember = ref(true)
const loading = ref(false)
const error = ref('')
const shake = ref(false)

const canSubmit = computed(
  () => email.value.trim() !== '' && password.value !== '' && !loading.value,
)

function togglePassword() {
  showPassword.value = !showPassword.value
}

async function handleSubmit() {
  if (!canSubmit.value) return

  error.value = ''
  loading.value = true
  try {
    await login(email.value, password.value, remember.value)
    password.value = ''
    await router.replace('/dashboard')
  } catch (cause) {
    error.value = cause instanceof Error ? cause.message : '登录失败'
    shake.value = true
    setTimeout(() => (shake.value = false), 450)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <!-- 登录页 -->
  <div class="auth-page">
    <aside class="brand-panel">
      <div class="glow glow--accent"></div>
      <div class="glow glow--blue"></div>
      <div class="grid-lines" aria-hidden="true"></div>

      <div class="brand">
        <span class="brand-logo" aria-hidden="true">
          <svg viewBox="0 0 24 24" fill="none">
            <rect x="2.5" y="4.5" width="19" height="13" rx="3.2" stroke="currentColor" stroke-width="1.6" />
            <path d="M7.5 21l2.4-3.2M16.5 21l-2.4-3.2" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" />
            <circle cx="9" cy="11" r="1.3" fill="currentColor" />
            <circle cx="15" cy="11" r="1.3" fill="currentColor" />
          </svg>
        </span>
        <span class="brand-name">BiliToy<b>Tools</b></span>
      </div>

      <div class="brand-copy">
        <h1>让每一份热爱<br /><em>都被领取</em></h1>
        <p>B 站 UP 主资源领取站 · 后台管理系统</p>
      </div>

      <ul class="feature-list">
        <li>
          <span class="dot"></span>资源与领取内容统一管理
        </li>
        <li>
          <span class="dot"></span>三连校验与免三连分发策略
        </li>
        <li>
          <span class="dot"></span>短链技能网关与全流程埋点
        </li>
      </ul>

      <p class="brand-footer">© 2026 BiliToy Tools · 仅供学习交流</p>
    </aside>

    <main class="form-panel">
      <div class="login-card" :class="{ shake }">
        <header class="card-head">
          <h2>欢迎回来</h2>
          <p>{{ apiMode ? '请使用服务端已启用的账号登录' : '本地演示模式，请使用演示账号登录' }}</p>
        </header>

        <form novalidate @submit.prevent="handleSubmit">
          <label class="field">
            <span class="field-label">邮箱</span>
            <div class="input-wrap">
              <svg class="input-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="2.8" y="5" width="18.4" height="14" rx="3" stroke="currentColor" stroke-width="1.7" />
                <path d="m4 7.5 8 5.6 8-5.6" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
              </svg>
              <input
                v-model="email"
                type="email"
                name="email"
                placeholder="admin@example.com"
                autocomplete="username"
                spellcheck="false"
              />
            </div>
          </label>

          <label class="field">
            <span class="field-label">密码</span>
            <div class="input-wrap">
              <svg class="input-icon" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <rect x="4" y="10" width="16" height="10" rx="2.6" stroke="currentColor" stroke-width="1.7" />
                <path d="M8 10V7.6a4 4 0 1 1 8 0V10" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" />
                <circle cx="12" cy="15" r="1.4" fill="currentColor" />
              </svg>
              <input
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                name="password"
                placeholder="请输入登录密码"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="eye-btn"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="togglePassword"
              >
                <svg v-if="!showPassword" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M2.6 12S6.2 5.8 12 5.8 21.4 12 21.4 12 17.8 18.2 12 18.2 2.6 12 2.6 12Z" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" />
                  <circle cx="12" cy="12" r="3" stroke="currentColor" stroke-width="1.7" />
                </svg>
                <svg v-else viewBox="0 0 24 24" fill="none" aria-hidden="true">
                  <path d="M4 4l16 16M9.9 6.2A9.8 9.8 0 0 1 12 5.8c5.8 0 9.4 6.2 9.4 6.2a17.4 17.4 0 0 1-3.2 3.9M6.3 8.1A17.3 17.3 0 0 0 2.6 12S6.2 18.2 12 18.2a9.6 9.6 0 0 0 3.4-.6" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </button>
            </div>
          </label>

          <div class="form-row">
            <label class="checkbox">
              <input v-model="remember" type="checkbox" />
              <span class="box" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none">
                  <path d="m5 12.5 4.5 4.5L19 7.5" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" />
                </svg>
              </span>
              <span>记住登录状态</span>
            </label>
            <span class="forgot">忘记密码？</span>
          </div>

          <transition name="fade">
            <p v-if="error" class="error-tip" role="alert">
              <svg viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <circle cx="12" cy="12" r="9" stroke="currentColor" stroke-width="1.8" />
                <path d="M12 7.6v5.2" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" />
                <circle cx="12" cy="16.4" r="1.1" fill="currentColor" />
              </svg>
              {{ error }}
            </p>
          </transition>

          <button type="submit" class="submit-btn" :disabled="!canSubmit">
            <span v-if="loading" class="spinner" aria-hidden="true"></span>
            {{ loading ? '登录中…' : '登 录' }}
          </button>
        </form>

      </div>
    </main>
  </div>
</template>

<style scoped>
.auth-page {
  --accent-color: #72dafb;
  --accent-deep: #5dcef2;
  --blue: #00aeec;
  --ink: #18191c;
  --ink-soft: #61666d;
  --line: #e3e5e7;

  display: flex;
  min-height: 100vh;
  background: #f4f5f7;
  font-family: var(--sans);
  color: var(--ink);
}

/* ---------- 左侧品牌区 ---------- */
.brand-panel {
  position: relative;
  flex: 0 0 46%;
  max-width: 620px;
  padding: 48px 56px;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(120% 90% at 0% 0%, #2a2140 0%, transparent 60%),
    radial-gradient(100% 80% at 100% 100%, #10233a 0%, transparent 55%),
    #16171d;
}

.glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(90px);
  pointer-events: none;
}

.glow--accent-color {
  width: 420px;
  height: 420px;
  top: -140px;
  right: -120px;
  background: rgba(0, 174, 236, 0.35);
}

.glow--blue {
  width: 360px;
  height: 360px;
  bottom: -140px;
  left: -100px;
  background: rgba(0, 174, 236, 0.22);
}

.grid-lines {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(rgba(255, 255, 255, 0.045) 1px, transparent 1px),
    linear-gradient(90deg, rgba(255, 255, 255, 0.045) 1px, transparent 1px);
  background-size: 44px 44px;
  mask-image: radial-gradient(75% 75% at 50% 45%, #000 30%, transparent 100%);
  pointer-events: none;
}

.brand {
  position: relative;
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand-logo {
  width: 42px;
  height: 42px;
  display: grid;
  place-items: center;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(140deg, var(--accent-color), #9de7ff);
  box-shadow: 0 8px 24px -8px rgba(0, 174, 236, 0.8);
}

.brand-logo svg {
  width: 24px;
  height: 24px;
}

.brand-name {
  font-size: 20px;
  font-weight: 600;
  letter-spacing: 0.4px;
}

.brand-name b {
  color: var(--accent-color);
  font-weight: 700;
}

.brand-copy {
  position: relative;
  margin-top: auto;
}

.brand-copy h1 {
  margin: 0;
  font-size: 40px;
  line-height: 1.32;
  font-weight: 700;
  letter-spacing: 1px;
  color: #fff;
}

.brand-copy h1 em {
  font-style: normal;
  background: linear-gradient(100deg, var(--accent-color) 10%, #b3edff 60%, var(--blue) 130%);
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.brand-copy p {
  margin: 14px 0 0;
  font-size: 14px;
  letter-spacing: 0.6px;
  color: rgba(255, 255, 255, 0.55);
}

.feature-list {
  position: relative;
  list-style: none;
  margin: 40px 0 0;
  padding: 0;
  display: grid;
  gap: 14px;
}

.feature-list li {
  display: flex;
  align-items: center;
  gap: 10px;
  font-size: 14px;
  color: rgba(255, 255, 255, 0.72);
}

.feature-list .dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent-color);
  box-shadow: 0 0 0 4px rgba(0, 174, 236, 0.18);
}

.brand-footer {
  position: relative;
  margin: 40px 0 0;
  font-size: 12px;
  letter-spacing: 0.4px;
  color: rgba(255, 255, 255, 0.32);
}

/* ---------- 右侧表单区 ---------- */
.form-panel {
  flex: 1;
  display: grid;
  place-items: center;
  padding: 40px 24px;
}

.login-card {
  width: 100%;
  max-width: 400px;
  padding: 8px 4px;
  animation: card-in 0.5s cubic-bezier(0.22, 1, 0.36, 1) both;
}

@keyframes card-in {
  from {
    opacity: 0;
    transform: translateY(14px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}

.login-card.shake {
  animation: shake 0.42s cubic-bezier(0.36, 0.07, 0.19, 0.97) both;
}

@keyframes shake {
  10%,
  90% {
    transform: translateX(-2px);
  }
  20%,
  80% {
    transform: translateX(4px);
  }
  30%,
  50%,
  70% {
    transform: translateX(-7px);
  }
  40%,
  60% {
    transform: translateX(7px);
  }
}

.card-head h2 {
  margin: 0;
  font-size: 28px;
  font-weight: 700;
  color: var(--ink);
  letter-spacing: 0.5px;
}

.card-head p {
  margin: 8px 0 0;
  font-size: 14px;
  color: var(--ink-soft);
}

form {
  margin-top: 32px;
}

.field {
  display: block;
  margin-bottom: 18px;
}

.field-label {
  display: block;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-soft);
  letter-spacing: 0.3px;
}

.input-wrap {
  position: relative;
  display: flex;
  align-items: center;
  height: 48px;
  padding: 0 14px;
  border: 1.5px solid var(--line);
  border-radius: 12px;
  background: #fff;
  transition:
    border-color 0.2s,
    box-shadow 0.2s;
}

.input-wrap:focus-within {
  border-color: var(--accent-color);
  box-shadow: 0 0 0 4px rgba(0, 174, 236, 0.13);
}

.input-icon {
  flex: 0 0 19px;
  width: 19px;
  height: 19px;
  color: #a7abb2;
  transition: color 0.2s;
}

.input-wrap:focus-within .input-icon {
  color: var(--accent-color);
}

.input-wrap input {
  flex: 1;
  min-width: 0;
  height: 100%;
  padding: 0 10px;
  border: none;
  outline: none;
  background: transparent;
  font-size: 15px;
  color: var(--ink);
}

.input-wrap input::placeholder {
  color: #c4c8ce;
}

.input-wrap input:-webkit-autofill {
  -webkit-box-shadow: 0 0 0 40px #fff inset;
  -webkit-text-fill-color: var(--ink);
}

.eye-btn {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  padding: 0;
  border: none;
  border-radius: 8px;
  background: transparent;
  color: #a7abb2;
  cursor: pointer;
  transition:
    color 0.2s,
    background 0.2s;
}

.eye-btn:hover {
  color: var(--ink-soft);
  background: #f2f3f5;
}

.eye-btn svg {
  width: 18px;
  height: 18px;
}

.form-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 22px 0 0;
}

.checkbox {
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 13px;
  color: var(--ink-soft);
  cursor: pointer;
  user-select: none;
}

.checkbox input {
  position: absolute;
  opacity: 0;
  width: 0;
  height: 0;
}

.checkbox .box {
  display: grid;
  place-items: center;
  width: 17px;
  height: 17px;
  border: 1.5px solid #d0d3d8;
  border-radius: 5px;
  background: #fff;
  color: #fff;
  transition:
    background 0.18s,
    border-color 0.18s;
}

.checkbox .box svg {
  width: 12px;
  height: 12px;
  opacity: 0;
  transform: scale(0.6);
  transition:
    opacity 0.15s,
    transform 0.15s;
}

.checkbox input:checked + .box {
  background: var(--accent-color);
  border-color: var(--accent-color);
}

.checkbox input:checked + .box svg {
  opacity: 1;
  transform: scale(1);
}

.checkbox input:focus-visible + .box {
  box-shadow: 0 0 0 3px rgba(0, 174, 236, 0.22);
}

.forgot {
  font-size: 13px;
  color: var(--ink-soft);
  cursor: pointer;
  transition: color 0.2s;
}

.forgot:hover {
  color: var(--accent-color);
}

.error-tip {
  display: flex;
  align-items: center;
  gap: 6px;
  margin: 16px 0 0;
  font-size: 13px;
  color: #48bfe5;
}

.error-tip svg {
  flex: 0 0 15px;
  width: 15px;
  height: 15px;
}

.fade-enter-active,
.fade-leave-active {
  transition:
    opacity 0.2s,
    transform 0.2s;
}

.fade-enter-from,
.fade-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}

.submit-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  width: 100%;
  height: 48px;
  margin-top: 28px;
  border: none;
  border-radius: 12px;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: 4px;
  color: #fff;
  background: linear-gradient(100deg, var(--accent-color) 0%, var(--accent-deep) 100%);
  box-shadow: 0 10px 22px -12px rgba(0, 174, 236, 0.95);
  cursor: pointer;
  transition:
    transform 0.15s,
    box-shadow 0.2s,
    opacity 0.2s;
}

.submit-btn:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 14px 26px -12px rgba(0, 174, 236, 1);
}

.submit-btn:active:not(:disabled) {
  transform: translateY(0);
}

.submit-btn:disabled {
  cursor: not-allowed;
  opacity: 0.55;
  box-shadow: none;
}

.spinner {
  width: 16px;
  height: 16px;
  border: 2px solid rgba(255, 255, 255, 0.45);
  border-top-color: #fff;
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.card-tip {
  margin: 22px 0 0;
  padding: 10px 12px;
  border: 1px dashed #e0e2e6;
  border-radius: 10px;
  font-size: 12px;
  line-height: 1.7;
  color: #9aa0a8;
  background: rgba(255, 255, 255, 0.6);
}

.card-tip code {
  padding: 1px 5px;
  border-radius: 4px;
  font-family: var(--mono);
  font-size: 11px;
  color: var(--accent-deep);
  background: rgba(0, 174, 236, 0.1);
}

/* ---------- 响应式 ---------- */
@media (max-width: 960px) {
  .auth-page {
    flex-direction: column;
  }

  .brand-panel {
    flex: none;
    max-width: none;
    padding: 32px 28px 36px;
  }

  .brand-copy {
    margin-top: 36px;
  }

  .brand-copy h1 {
    font-size: 30px;
  }

  .feature-list,
  .brand-footer {
    display: none;
  }

  .form-panel {
    padding: 32px 20px 48px;
    align-items: flex-start;
  }
}

.auth-page { background: var(--paper); }
.brand-panel {
  background: repeating-conic-gradient(from 8deg at 75% 42%, transparent 0deg 15deg, #ffffff36 15deg 18deg, transparent 18deg 32deg), var(--cyan);
  border-right: var(--outline);
}
.glow, .grid-lines { display: none; }
.brand-panel :is(.brand-name, .brand-copy p, .brand-footer, .feature-list li) { color: var(--ink); font-weight: 650; }
.brand-name b, .brand-copy h1 em { background: var(--yellow); color: var(--ink); padding: 0 6px; border: var(--outline); }
.brand-copy h1 { -webkit-text-stroke: 4px var(--ink); paint-order: stroke fill; text-shadow: 4px 4px var(--ink); }
.brand-copy h1 em { display: inline-block; margin-top: 8px; transform: rotate(-3deg); -webkit-text-stroke: 0; text-shadow: none; box-shadow: var(--lift); }
.login-card, .brand-logo, .submit-btn { border: var(--outline); border-radius: 8px; box-shadow: var(--lift); }
.brand-logo { background: var(--accent-color); color: var(--ink); }
.checkbox .box { border: var(--outline); border-radius: 4px; box-shadow: 2px 2px var(--ink); color: var(--ink); }
.checkbox input:checked + .box { border-color: var(--ink); background: var(--yellow); }
.checkbox input:focus-visible + .box { outline: 3px solid #007ca9; outline-offset: 4px; box-shadow: 2px 2px var(--ink); }
.login-card { padding: clamp(18px, 4vw, 36px); background: white; box-shadow: 6px 6px var(--ink); }
.input-wrap { border: var(--outline); border-radius: 6px; }
.submit-btn { background: var(--yellow); color: var(--ink); font-weight: 800; }
.submit-btn:hover:not(:disabled) { background: #fff9b5; box-shadow: 4px 4px var(--ink); }
@media (max-width: 960px) {
  .brand-panel { border-right: none; border-bottom: var(--outline); padding: 20px; }
  .brand-copy { display: none; }
  .input-wrap input { min-width: 0; font-size: 16px; }
  .form-panel { grid-template-columns: minmax(0, 1fr); }
}
</style>

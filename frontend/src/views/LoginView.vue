<script setup>
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NAlert, NButton, NInput } from 'naive-ui'
import {
  ArrowRight,
  KeyRound,
  LockKeyhole,
  Moon,
  ShieldCheck,
  Sparkles,
  Sun,
  UserRound,
} from 'lucide-vue-next'

import { useAuthStore } from '@/stores/auth'
import { useUiStore } from '@/stores/ui'
import { safeInternalPath } from '@/utils/url'

const auth = useAuthStore()
const ui = useUiStore()
const route = useRoute()
const router = useRouter()

const username = ref('')
const password = ref('')
const error = ref('')
const submitting = ref(false)

const locked = computed(() => auth.initialized === false)
const passwordChanged = computed(() => route.query.changed === '1')
const statusError = computed(() => auth.statusError)

function describeLoginError(reason) {
  if (!reason || !reason.status) return '无法连接服务，请检查网络后重试'
  if (reason.status === 401) return reason.message || '账号或密码不正确'
  if (reason.status === 429) return reason.message || '登录尝试过于频繁，请稍后再试'
  if (reason.status === 503) return reason.message || '登录服务暂不可用，请稍后重试'
  return reason.message || '登录失败，请稍后重试'
}

async function submit() {
  if (submitting.value || locked.value) return
  error.value = ''
  const name = username.value.trim()
  if (!name) {
    error.value = '请输入登录账号'
    return
  }
  if (!password.value) {
    error.value = '请输入登录密码'
    return
  }
  submitting.value = true
  try {
    await auth.login(name, password.value)
    const requested = typeof route.query.redirect === 'string' ? route.query.redirect : ''
    const target = safeInternalPath(requested)
    await router.replace(target && target !== '/login' ? target : '/chat')
  } catch (reason) {
    error.value = describeLoginError(reason)
    password.value = ''
  } finally {
    submitting.value = false
  }
}

onMounted(() => {
  auth.fetchStatus()
})
</script>

<template>
  <div class="login-page">
    <header class="login-topbar">
      <div class="brand">
        <span class="brand-mark"><Sparkles :size="16" /></span>
        <span class="brand-text">MachineFX</span>
        <span class="brand-badge">单账号门禁</span>
      </div>
      <button
        class="icon-btn"
        type="button"
        :aria-label="ui.isDark ? '切换到浅色' : '切换到深色'"
        :title="ui.isDark ? '切换到浅色' : '切换到深色'"
        @click="ui.toggleTheme()"
      >
        <Sun v-if="ui.isDark" :size="16" />
        <Moon v-else :size="16" />
      </button>
    </header>

    <main class="login-main">
      <section class="login-card" aria-labelledby="login-heading">
        <div class="login-intro">
          <div class="intro-glow" aria-hidden="true" />
          <p class="eyebrow"><ShieldCheck :size="14" /> PRIVATE WORKSPACE</p>
          <h1>你的模型、会话与交付，<br /><span>都在登录之后。</span></h1>
          <p class="intro-copy">
            这里是 MachineFX 的单账号入口。登录后即可继续你的多模型对话、项目运行与答辩交付包。
          </p>
          <ul class="feature-list">
            <li>
              <span class="feature-icon"><ShieldCheck :size="15" /></span>
              <span><strong>不开放公开注册</strong><small>账号只在服务器上初始化，外部访客无法自行创建。</small></span>
            </li>
            <li>
              <span class="feature-icon"><LockKeyhole :size="15" /></span>
              <span><strong>会话与写操作双重保护</strong><small>登录态存入 HttpOnly Cookie，写请求需 CSRF 令牌。</small></span>
            </li>
            <li>
              <span class="feature-icon"><KeyRound :size="15" /></span>
              <span><strong>一个入口，统一管理</strong><small>登录后可访问全部会话、文件、项目与 API 密钥设置。</small></span>
            </li>
          </ul>
          <p class="intro-foot">MachineFX · 多模型 Agent 工作台</p>
        </div>

        <div class="login-panel">
          <div class="panel-head">
            <p class="panel-kicker">WELCOME BACK</p>
            <h2 id="login-heading">欢迎回来</h2>
            <p class="panel-sub">使用服务器上初始化的唯一账号继续</p>
          </div>

          <n-alert v-if="passwordChanged" type="success" :bordered="false" class="notice">
            密码已修改，全部旧会话已失效，请使用新密码重新登录。
          </n-alert>

          <n-alert v-if="locked" type="warning" :bordered="false" class="notice">
            <template #header>登录账号尚未初始化</template>
            <p>请先在服务器上创建唯一登录账号（无需重启服务）：</p>
            <code class="cmd">python -m chatbot.cli.account init</code>
            <p>完整命令见部署文档；完成后刷新此页面即可登录。</p>
          </n-alert>

          <n-alert v-if="statusError" type="error" :bordered="false" class="notice">
            {{ statusError }}
          </n-alert>

          <form class="login-form" @submit.prevent="submit">
            <div class="field">
              <label for="login-username">登录账号</label>
              <n-input
                id="login-username"
                v-model:value="username"
                size="large"
                placeholder="请输入登录名"
                :disabled="submitting || locked"
                :maxlength="64"
                :input-props="{
                  autocomplete: 'username',
                  autocapitalize: 'none',
                  spellcheck: false,
                }"
              >
                <template #prefix><UserRound :size="16" /></template>
              </n-input>
            </div>

            <div class="field">
              <label for="login-password">密码</label>
              <n-input
                id="login-password"
                v-model:value="password"
                type="password"
                show-password-on="click"
                size="large"
                placeholder="请输入登录密码"
                :disabled="submitting || locked"
                :maxlength="128"
                :input-props="{ autocomplete: 'current-password' }"
              >
                <template #prefix><LockKeyhole :size="16" /></template>
              </n-input>
            </div>

            <p v-if="error" class="form-error" role="alert">{{ error }}</p>

            <n-button
              attr-type="submit"
              type="primary"
              size="large"
              block
              :loading="submitting"
              :disabled="locked"
            >
              <template #icon><ArrowRight :size="17" /></template>
              {{ submitting ? '正在登录…' : '登录并进入工作台' }}
            </n-button>
          </form>

          <p class="login-foot">
            本实例不提供注册入口。忘记密码时，请在服务器上重置账号密码。
          </p>
        </div>
      </section>
    </main>
  </div>
</template>

<style scoped>
.login-page {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  min-height: 100vh;
  overflow-y: auto;
  padding: 22px 28px 40px;
}

.login-topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: min(1080px, 100%);
  margin: 0 auto 24px;
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 32px;
  height: 32px;
  border-radius: 10px;
  color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  box-shadow: 0 8px 22px var(--accent-glow);
}

.brand-text {
  font-size: 14px;
  font-weight: 700;
  letter-spacing: -0.01em;
}

.brand-badge {
  padding: 2px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 10.5px;
  color: var(--text-3);
  background: var(--panel-2);
}

.login-main {
  display: grid;
  place-items: center;
  flex: 1;
  width: 100%;
}

.login-card {
  display: grid;
  grid-template-columns: minmax(0, 1.08fr) minmax(0, 0.92fr);
  width: min(1040px, 100%);
  border: 1px solid var(--border);
  border-radius: 26px;
  overflow: hidden;
  background: var(--panel);
  box-shadow: var(--shadow);
  backdrop-filter: blur(20px);
}

.login-intro {
  position: relative;
  display: flex;
  flex-direction: column;
  padding: 48px 46px 40px;
  overflow: hidden;
  border-right: 1px solid var(--border);
  background:
    linear-gradient(155deg, rgba(124, 92, 255, 0.15), transparent 56%),
    linear-gradient(20deg, rgba(79, 140, 255, 0.08), transparent 48%);
}

.intro-glow {
  position: absolute;
  top: -120px;
  right: -120px;
  width: 320px;
  height: 320px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(124, 92, 255, 0.34), transparent 68%);
  pointer-events: none;
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-bottom: 26px;
  font-size: 10.5px;
  font-weight: 700;
  letter-spacing: 0.16em;
  color: var(--accent);
}

.login-intro h1 {
  position: relative;
  font-size: clamp(28px, 3.4vw, 40px);
  font-weight: 720;
  line-height: 1.28;
  letter-spacing: -0.035em;
}

.login-intro h1 span {
  background: linear-gradient(120deg, var(--accent), var(--accent-2));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}

.intro-copy {
  max-width: 420px;
  margin-top: 18px;
  font-size: 13px;
  line-height: 1.85;
  color: var(--text-2);
}

.feature-list {
  display: flex;
  flex-direction: column;
  gap: 18px;
  margin: 36px 0 0;
  padding: 0;
  list-style: none;
}

.feature-list li {
  display: flex;
  align-items: flex-start;
  gap: 12px;
}

.feature-icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  border: 1px solid var(--border);
  border-radius: 9px;
  color: var(--accent);
  background: var(--panel-2);
}

.feature-list strong {
  display: block;
  font-size: 12.5px;
  font-weight: 650;
  color: var(--text);
}

.feature-list small {
  display: block;
  margin-top: 2px;
  font-size: 11.5px;
  line-height: 1.65;
  color: var(--text-3);
}

.intro-foot {
  margin-top: auto;
  padding-top: 36px;
  font-size: 10.5px;
  letter-spacing: 0.04em;
  color: var(--text-3);
}

.login-panel {
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 46px 42px 40px;
  background: var(--panel-solid);
}

.panel-kicker {
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.16em;
  color: var(--text-3);
}

.panel-head h2 {
  margin-top: 8px;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.panel-sub {
  margin-top: 6px;
  font-size: 12px;
  color: var(--text-2);
}

.notice {
  margin-top: 18px;
  font-size: 12px;
  line-height: 1.7;
}

.cmd {
  display: block;
  margin: 8px 0;
  padding: 8px 10px;
  border-radius: 8px;
  overflow-x: auto;
  font-family: "SFMono-Regular", Consolas, "Liberation Mono", monospace;
  font-size: 11px;
  color: var(--text);
  background: var(--panel-2);
}

.login-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin-top: 26px;
}

.field {
  display: flex;
  flex-direction: column;
  gap: 7px;
}

.field label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-2);
}

.form-error {
  padding: 9px 11px;
  border: 1px solid rgba(240, 97, 109, 0.28);
  border-radius: 10px;
  font-size: 12px;
  line-height: 1.55;
  color: #ff9b9b;
  background: rgba(240, 97, 109, 0.09);
}

html[data-theme="light"] .form-error {
  color: #b4232f;
}

.login-foot {
  margin-top: 22px;
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-3);
}

@media (max-width: 860px) {
  .login-page {
    padding: 18px 16px 28px;
  }
  .login-card {
    grid-template-columns: 1fr;
    max-width: 520px;
  }
  .login-intro {
    padding: 28px 28px 24px;
    border-right: 0;
    border-bottom: 1px solid var(--border);
  }
  .eyebrow {
    margin-bottom: 14px;
  }
  .login-intro h1 {
    font-size: 25px;
  }
  .intro-copy {
    margin-top: 10px;
    font-size: 12px;
  }
  .feature-list {
    display: none;
  }
  .intro-foot {
    display: none;
  }
  .login-panel {
    padding: 28px;
  }
}

@media (max-width: 420px) {
  .brand-badge {
    display: none;
  }
  .login-topbar {
    margin-bottom: 16px;
  }
  .login-panel {
    padding: 24px 20px;
  }
  .login-intro {
    padding: 24px 20px 20px;
  }
}
</style>

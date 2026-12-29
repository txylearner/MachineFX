<script setup>
import { computed, ref, watch } from 'vue'
import { RouterLink, RouterView, useRoute, useRouter } from 'vue-router'
import { darkTheme, NConfigProvider, NMessageProvider } from 'naive-ui'
import { KeyRound, LockKeyhole, LogOut, Moon, Sparkles, Sun, UserRound } from 'lucide-vue-next'

import ChangePasswordModal from './components/ChangePasswordModal.vue'
import ProviderKeyModal from './components/ProviderKeyModal.vue'
import { createThemeOverrides } from './theme'
import { useAuthStore } from './stores/auth'
import { useUiStore } from './stores/ui'

const ui = useUiStore()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()
const themeOverrides = computed(() => createThemeOverrides(ui.isDark))
const showKeys = ref(false)
const showPassword = ref(false)

const isLoginPage = computed(() => route.name === 'login')
// 首次进入等待路由守卫校验登录态；退出/会话失效后等待跳转登录页，避免闪现受保护页面。
const booting = computed(() => !auth.checked || (!isLoginPage.value && !auth.username))

async function logout() {
  await auth.logout()
  await router.replace({ name: 'login' })
}

function onPasswordChanged() {
  auth.clear()
  showPassword.value = false
  router.replace({ name: 'login', query: { changed: '1' } })
}

// 离开应用壳时关闭敏感弹窗；重新登录后不会自动再次弹出。
watch(isLoginPage, (value) => {
  if (value) {
    showKeys.value = false
    showPassword.value = false
  }
})
</script>

<template>
  <n-config-provider :theme="ui.isDark ? darkTheme : null" :theme-overrides="themeOverrides">
    <n-message-provider :max="2" placement="top-right">
      <div v-if="booting" class="boot-screen" role="status" aria-live="polite">
        <span class="boot-mark"><Sparkles :size="17" /></span>
        <span>正在验证登录状态…</span>
      </div>

      <div v-else-if="isLoginPage" class="login-host">
        <router-view />
      </div>

      <div v-else class="app">
        <nav class="topnav">
          <router-link to="/chat" class="brand">
            <span class="brand-mark"><Sparkles :size="15" /></span>
            <span class="brand-text">MachineFX</span>
          </router-link>

          <div class="nav-links">
            <router-link to="/chat" class="nav-link" active-class="active">聊天</router-link>
            <router-link to="/about" class="nav-link" active-class="active">会话</router-link>
            <router-link
              to="/projects"
              class="nav-link"
              :class="{ active: $route.path === '/projects' || $route.path.startsWith('/projects/') }"
            >
              项目
            </router-link>
          </div>

          <span class="nav-spacer" />
          <span class="nav-tag">多模型 Agent</span>

          <div class="user-actions">
            <span class="user-chip" :title="`当前登录：${auth.username}`">
              <UserRound :size="14" />
              <span class="user-name">{{ auth.username }}</span>
            </span>
            <button
              class="key-entry"
              type="button"
              aria-label="API 密钥"
              title="配置各模型供应商的 API 密钥"
              @click="showKeys = true"
            >
              <KeyRound :size="14" />
              <span>API 密钥</span>
            </button>
            <button
              class="icon-btn"
              type="button"
              aria-label="修改密码"
              title="修改登录密码"
              @click="showPassword = true"
            >
              <LockKeyhole :size="15" />
            </button>
            <button
              class="icon-btn"
              type="button"
              aria-label="退出登录"
              title="退出登录"
              @click="logout"
            >
              <LogOut :size="15" />
            </button>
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
          </div>
        </nav>

        <main class="page">
          <router-view />
        </main>
      </div>

      <ChangePasswordModal
        v-if="!isLoginPage && auth.isAuthenticated"
        v-model:show="showPassword"
        @changed="onPasswordChanged"
      />
      <ProviderKeyModal v-if="!isLoginPage && auth.isAuthenticated" v-model:show="showKeys" />
    </n-message-provider>
  </n-config-provider>
</template>

<style scoped>
.app {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  height: 100vh;
  overflow: hidden;
}

.login-host {
  position: relative;
  z-index: 1;
  height: 100vh;
  overflow-y: auto;
}

.boot-screen {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  height: 100vh;
  font-size: 12px;
  color: var(--text-2);
}

.boot-mark {
  display: grid;
  place-items: center;
  width: 38px;
  height: 38px;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  box-shadow: 0 10px 26px var(--accent-glow);
}

.topnav {
  display: flex;
  align-items: center;
  gap: 14px;
  flex: 0 0 auto;
  height: 56px;
  padding: 0 20px;
  border-bottom: 1px solid var(--border);
  background: rgba(8, 10, 16, 0.55);
  backdrop-filter: blur(14px);
}

html[data-theme='light'] .topnav {
  background: rgba(255, 255, 255, 0.72);
}

.brand {
  display: inline-flex;
  align-items: center;
  flex: 0 0 auto;
  gap: 9px;
  color: var(--text);
  text-decoration: none;
}

.brand-mark {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  border-radius: 10px;
  color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  box-shadow: 0 8px 20px var(--accent-glow);
}

.brand-text {
  font-size: 13px;
  font-weight: 650;
  letter-spacing: -0.01em;
}

.nav-links {
  display: flex;
  flex: 0 0 auto;
  gap: 4px;
  margin-left: 6px;
}

.nav-link {
  padding: 6px 12px;
  border-radius: 9px;
  font-size: 12.5px;
  white-space: nowrap;
  color: var(--text-2);
  text-decoration: none;
  transition: background-color 0.15s ease, color 0.15s ease;
}

.nav-link:hover {
  background: var(--panel-2);
  color: var(--text);
}

.nav-link.active {
  color: var(--text);
  background: var(--accent-soft);
}

.nav-spacer {
  flex: 1;
}

.nav-tag {
  font-size: 10.5px;
  color: var(--text-3);
  white-space: nowrap;
}

.user-actions {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
}

.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  max-width: 150px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 9px;
  color: var(--text-2);
  background: var(--panel-2);
  font-size: 11.5px;
}

.user-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.key-entry {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 32px;
  padding: 0 10px;
  border: 1px solid var(--border);
  border-radius: 9px;
  color: var(--text-2);
  background: var(--panel-2);
  font-size: 11.5px;
  transition: color 0.15s ease, border-color 0.15s ease;
}

.key-entry:hover {
  color: var(--text);
  border-color: var(--border-strong);
}

.page {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  position: relative;
}

@media (max-width: 760px) {
  .nav-tag {
    display: none;
  }
  .topnav {
    padding: 0 12px;
    gap: 6px;
  }
  .nav-links {
    margin-left: 0;
    gap: 0;
  }
  .nav-link {
    padding: 6px 8px;
  }
  .key-entry {
    padding: 0 9px;
  }
  .key-entry span {
    display: none;
  }
  .user-chip {
    width: 32px;
    padding: 0;
    justify-content: center;
  }
  .user-name {
    display: none;
  }
}

@media (max-width: 460px) {
  .user-chip {
    display: none;
  }
  .brand-text {
    display: none;
  }
  .user-actions {
    gap: 2px;
  }
}
</style>

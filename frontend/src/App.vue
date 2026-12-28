<script setup>
import { computed, ref } from 'vue'
import { RouterLink, RouterView } from 'vue-router'
import { darkTheme, NConfigProvider, NMessageProvider } from 'naive-ui'
import { KeyRound, Moon, Sparkles, Sun } from 'lucide-vue-next'

import ProviderKeyModal from './components/ProviderKeyModal.vue'
import { createThemeOverrides } from './theme'
import { useUiStore } from './stores/ui'

const ui = useUiStore()
const themeOverrides = computed(() => createThemeOverrides(ui.isDark))
const showKeys = ref(false)
</script>

<template>
  <n-config-provider :theme="ui.isDark ? darkTheme : null" :theme-overrides="themeOverrides">
    <n-message-provider :max="2" placement="top-right">
      <div class="app">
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
            :aria-label="ui.isDark ? '切换到浅色' : '切换到深色'"
            @click="ui.toggleTheme()"
          >
            <Sun v-if="ui.isDark" :size="16" />
            <Moon v-else :size="16" />
          </button>
        </nav>

        <main class="page">
          <router-view />
        </main>
      </div>
      <ProviderKeyModal v-model:show="showKeys" />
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

@media (max-width: 640px) {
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
}

@media (max-width: 420px) {
  .brand-text {
    display: none;
  }
  .nav-link {
    padding: 6px 7px;
    font-size: 12px;
  }
}
</style>

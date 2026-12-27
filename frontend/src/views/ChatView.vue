<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { NSelect, NSwitch } from 'naive-ui'

import AppSidebar from '@/components/AppSidebar.vue'
import ChatHeader from '@/components/ChatHeader.vue'
import ChatComposer from '@/components/ChatComposer.vue'
import MessageList from '@/components/MessageList.vue'
import AgentSteps from '@/components/AgentSteps.vue'
import { useChatStore } from '@/stores/chat'
import { useUiStore } from '@/stores/ui'

const chat = useChatStore()
const ui = useUiStore()
const route = useRoute()
const router = useRouter()

const composerRef = ref(null)
const elapsedMs = ref(0)
let elapsedTimer = null
let elapsedStartedAt = 0

const retryLabel = computed(() => (chat.sessions.length ? '重试' : '重新连接'))
const elapsedLabel = computed(() => `${(elapsedMs.value / 1000).toFixed(1)}s`)

function openChat(id) {
  return router.push({ name: 'chat', params: { sessionId: id } })
}

async function selectSession(id) {
  ui.toggleSidebar(false)
  if (id === chat.activeId) return
  await openChat(id)
}

async function createSession() {
  const id = chat.newSession()
  await router.push({ name: 'chat', params: { sessionId: id } })
  composerRef.value?.focus()
}

async function removeSession(id) {
  if (!id) return
  await chat.removeSession(id)
  if (chat.sessions.length) {
    await router.replace({ name: 'chat', params: { sessionId: chat.sessions[0].id } })
  } else {
    await createSession()
  }
}

async function retry() {
  await chat.loadSessions()
  if (chat.activeId) {
    await chat.loadMessages(chat.activeId)
  } else if (chat.sessions.length) {
    await openChat(chat.sessions[0].id)
  } else {
    await createSession()
  }
}

function pickSuggestion(text) {
  composerRef.value?.fill(text)
}

async function handleSend(text) {
  const finished = await chat.send(text)
  if (!finished) composerRef.value?.fill(text)
}

function handleAttach(files) {
  chat.uploadFiles(files)
}

// 路由参数变化（点侧栏、前进后退）时加载对应会话
watch(
  () => route.params.sessionId,
  (id) => {
    if (!id || id === chat.activeId) return
    chat.loadMessages(id)
  },
)

// 实时耗时：发送期间每 100ms 刷新一次，结束后由消息里的 elapsedMs 展示最终用时。
watch(
  () => chat.sending,
  (sending) => {
    if (elapsedTimer) {
      clearInterval(elapsedTimer)
      elapsedTimer = null
    }
    if (sending) {
      elapsedStartedAt = performance.now()
      elapsedMs.value = 0
      elapsedTimer = setInterval(() => {
        elapsedMs.value = performance.now() - elapsedStartedAt
      }, 100)
    }
  },
)

onMounted(async () => {
  await Promise.all([chat.loadProviders(), chat.loadSessions()])
  const id = route.params.sessionId
  if (id) {
    await chat.loadMessages(id)
    return
  }
  if (chat.sessions.length) {
    await router.replace({ name: 'chat', params: { sessionId: chat.sessions[0].id } })
    return
  }
  await createSession()
})

onBeforeUnmount(() => {
  if (elapsedTimer) clearInterval(elapsedTimer)
  chat.stop()
})
</script>

<template>
  <div class="chat-shell">
    <AppSidebar
      :conversations="chat.filteredSessions"
      :active-id="chat.activeId"
      :search="chat.search"
      :theme="ui.theme"
      :open="ui.sidebarOpen"
      :online="chat.online"
      @update:search="chat.search = $event"
      @select="selectSession"
      @new="createSession"
      @remove="removeSession"
      @toggle-theme="ui.toggleTheme()"
      @close="ui.toggleSidebar(false)"
    />

    <transition name="fade">
      <div v-if="ui.sidebarOpen" class="backdrop" @click="ui.toggleSidebar(false)" />
    </transition>

    <main class="main">
      <ChatHeader
        :title="chat.title"
        :subtitle="chat.subtitle"
        :count="chat.messageCount"
        :model-label="chat.modelLabel"
        @menu="ui.toggleSidebar(true)"
        @clear="removeSession(chat.activeId)"
      />

      <div v-if="chat.error" class="error-bar">
        <span>{{ chat.error }}</span>
        <button @click="retry">{{ retryLabel }}</button>
      </div>

      <section class="messages-wrap">
        <MessageList
          :messages="chat.messages"
          :loading="chat.loading"
          :trace="chat.steps.length + chat.sources.length + chat.fileCount"
          @pick="pickSuggestion"
        >
          <AgentSteps v-if="chat.hasTrace" :steps="chat.steps" :sources="chat.sources" />
        </MessageList>
      </section>

      <footer class="composer-wrap">
        <div class="agent-row">
          <div class="model-picker">
            <span class="model-picker-label">模型</span>
            <n-select
              class="model-select"
              size="small"
              :value="chat.provider"
              :options="chat.providerOptions"
              :disabled="chat.sending || !chat.providers.length"
              :consistent-menu-width="false"
              placeholder="选择模型"
              @update:value="chat.setProvider"
            />
          </div>
          <n-switch :value="chat.agentMode" size="small" @update:value="chat.toggleAgent()" />
          <span class="agent-name">Agent 模式</span>
          <span class="agent-hint">
            {{
              chat.agentMode
                ? '调用 /agent：联网搜索、生成 Word / PPT / PDF / Excel，并返回来源'
                : '调用 /chat/stream：流式回复，不联网'
            }}
          </span>
          <span v-if="chat.sending" class="agent-phase">正在处理… {{ elapsedLabel }}</span>
        </div>

        <ChatComposer
          ref="composerRef"
          :sending="chat.sending"
          :uploading="chat.uploading"
          :files="chat.pendingFiles"
          :placeholder="chat.composerPlaceholder"
          @send="handleSend"
          @stop="chat.stop"
          @attach="handleAttach"
          @remove="chat.removePendingFile"
        />
        <p class="composer-note">对话保存在 SQLite，刷新或重启服务后仍然在</p>
      </footer>
    </main>
  </div>
</template>

<style scoped>
.chat-shell {
  position: relative;
  display: grid;
  grid-template-columns: 292px minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  flex: 1;
  min-height: 0;
  overflow: hidden;
}

.main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.messages-wrap {
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.composer-wrap {
  padding: 0 24px 14px;
}

.error-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 24px;
  font-size: 11.5px;
  color: #ffb4b4;
  background: rgba(240, 97, 109, 0.12);
  border-bottom: 1px solid rgba(240, 97, 109, 0.28);
}

html[data-theme='light'] .error-bar {
  color: #b4232f;
}

.error-bar button {
  flex: 0 0 auto;
  padding: 3px 10px;
  border-radius: 999px;
  border: 1px solid rgba(255, 180, 180, 0.4);
  color: inherit;
  font-size: 11px;
}

.error-bar button:hover {
  background: rgba(240, 97, 109, 0.2);
}

.agent-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
  width: min(900px, 100%);
  margin: 0 auto 8px;
  font-size: 11px;
  color: var(--text-3);
}

.model-picker {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
}

.model-picker-label {
  font-weight: 600;
  color: var(--text-2);
}

.model-select {
  width: 220px;
}

.agent-name {
  font-weight: 600;
  color: var(--text-2);
}

.agent-hint {
  flex: 1;
  min-width: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.agent-phase {
  flex: 0 0 auto;
  padding: 2px 9px;
  border-radius: 999px;
  color: var(--accent);
  background: var(--accent-soft);
}

.composer-note {
  margin-top: 9px;
  text-align: center;
  font-size: 11px;
  color: var(--text-3);
}

.backdrop {
  position: fixed;
  inset: 0;
  z-index: 20;
  background: rgba(0, 0, 0, 0.45);
  backdrop-filter: blur(2px);
}

@media (max-width: 960px) {
  .chat-shell {
    grid-template-columns: minmax(0, 1fr);
  }
  .composer-wrap {
    padding: 0 14px 12px;
  }
  .error-bar {
    padding: 8px 14px;
  }
}

@media (max-width: 640px) {
  .agent-hint {
    display: none;
  }
  .model-picker-label {
    display: none;
  }
  .model-select {
    width: 140px;
  }
}
</style>

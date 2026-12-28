<script setup>
import { reactive, ref, watch } from 'vue'
import { NAlert, NButton, NInput, NModal, NPopconfirm, NTag, useMessage } from 'naive-ui'

import { api } from '@/api/client'
import { useChatStore } from '@/stores/chat'

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(['update:show'])

const chat = useChatStore()
const message = useMessage()
const drafts = reactive({})
const adminToken = ref('')
const busy = ref(false)
const error = ref('')
const TOKEN_KEY = 'chat-admin-token'

function syncDrafts() {
  for (const provider of chat.providers) {
    if (provider.requires_key === false) continue
    if (!(provider.id in drafts)) drafts[provider.id] = ''
  }
}
watch(() => chat.providers.map((item) => item.id), syncDrafts, { immediate: true })

function onVisibleChange(value) {
  if (!busy.value) emit('update:show', value)
}

watch(
  () => props.show,
  async (visible) => {
    if (!visible) return
    error.value = ''
    for (const key of Object.keys(drafts)) drafts[key] = ''
    adminToken.value = sessionStorage.getItem(TOKEN_KEY) || ''
    await chat.loadProviders()
    syncDrafts()
  },
)

function sourceLabel(provider) {
  if (provider.requires_key === false) return '无需 Key'
  if (provider.key_source === 'runtime') return '界面配置'
  if (provider.key_source === 'env') return '环境变量'
  return '未配置'
}

function sourceType(provider) {
  if (provider.requires_key === false) return 'success'
  if (!provider.available) return 'default'
  return provider.key_source === 'runtime' ? 'success' : 'info'
}

function placeholder(provider) {
  return provider.available ? '已配置，留空表示不修改' : '输入 API Key'
}

function requireAdmin() {
  if (!chat.adminRequired) {
    error.value = '服务端未配置管理员口令，API 密钥管理已锁定'
    return false
  }
  if (!adminToken.value.trim()) {
    error.value = '请填写管理员口令'
    return false
  }
  return true
}

async function save() {
  if (busy.value) return
  error.value = ''
  const pending = chat.providers.filter(
    (item) => item.requires_key !== false && String(drafts[item.id] || '').trim(),
  )
  if (!pending.length) {
    message.info('没有填写新的 API Key')
    return
  }
  if (!requireAdmin()) return
  busy.value = true
  try {
    for (const provider of pending) {
      await api.saveProviderKey(
        provider.id,
        drafts[provider.id].trim(),
        adminToken.value.trim(),
      )
      drafts[provider.id] = ''
    }
    sessionStorage.setItem(TOKEN_KEY, adminToken.value.trim())
    await chat.loadProviders()
    message.success('API 密钥已保存')
  } catch (reason) {
    error.value = reason?.message || '保存失败'
  } finally {
    busy.value = false
  }
}

async function clearKey(provider) {
  if (busy.value) return
  error.value = ''
  if (!requireAdmin()) return
  busy.value = true
  try {
    await api.clearProviderKey(provider.id, adminToken.value.trim())
    sessionStorage.setItem(TOKEN_KEY, adminToken.value.trim())
    await chat.loadProviders()
    message.success(`${provider.label} 的界面密钥已清除`)
  } catch (reason) {
    error.value = reason?.message || '清除失败'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="API 密钥"
    :style="{ width: 'min(660px, 94vw)' }"
    :closable="!busy"
    :mask-closable="!busy"
    @update:show="onVisibleChange"
  >
    <div class="key-modal">
      <p class="lead">
        本地 Ollama 模型无需 API Key；云端供应商的密钥只保存在服务端，任何接口都不会回显明文；保存后立即生效，并覆盖环境变量中的同名 Key。
      </p>

      <n-alert v-if="!chat.adminRequired" type="warning" :bordered="false">
        服务端尚未配置 CHATBOT_ADMIN_TOKEN，API 密钥管理已锁定。请先在服务端 .env 中设置管理员口令并重启服务。
      </n-alert>
      <n-alert v-else type="info" :bordered="false">
        修改密钥需要管理员口令（服务端 CHATBOT_ADMIN_TOKEN）；口令只保存在当前浏览器会话中。
      </n-alert>

      <div v-if="!chat.providers.length" class="empty">正在加载供应商…</div>
      <div v-else class="provider-list">
        <section v-for="provider in chat.providers" :key="provider.id" class="provider-row">
          <div class="provider-head">
            <div class="provider-title">
              <span class="provider-name">{{ provider.label }}</span>
              <span class="provider-model">{{ provider.model }}</span>
            </div>
            <div class="provider-side">
              <n-tag size="tiny" round :bordered="false" :type="sourceType(provider)">
                {{ sourceLabel(provider) }}
              </n-tag>
              <n-popconfirm
                v-if="provider.key_source === 'runtime'"
                @positive-click="clearKey(provider)"
              >
                <template #trigger>
                  <button
                    class="clear-btn"
                    type="button"
                    :disabled="busy || !chat.adminRequired"
                  >
                    清除
                  </button>
                </template>
                清除界面保存的密钥，回退到环境变量？
              </n-popconfirm>
            </div>
          </div>
          <p v-if="provider.requires_key === false" class="local-note">
            本地模型由本机 Ollama 提供，无需 API Key；请确认 Ollama 已启动并已拉取对应模型。
          </p>
          <n-input
            v-else
            v-model:value="drafts[provider.id]"
            type="password"
            show-password-on="click"
            :placeholder="placeholder(provider)"
            :disabled="busy || !chat.adminRequired"
            :maxlength="512"
            autocomplete="off"
          />
        </section>
      </div>

      <div v-if="chat.adminRequired" class="admin-row">
        <label class="admin-label" for="provider-admin-token">管理员口令</label>
        <n-input
          id="provider-admin-token"
          v-model:value="adminToken"
          type="password"
          show-password-on="click"
          placeholder="输入服务端 CHATBOT_ADMIN_TOKEN"
          :disabled="busy"
          autocomplete="off"
        />
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </div>

    <template #footer>
      <div class="footer">
        <span class="footer-hint">保存后立即生效</span>
        <div class="footer-actions">
          <n-button :disabled="busy" @click="onVisibleChange(false)">取消</n-button>
          <n-button
            type="primary"
            :loading="busy"
            :disabled="!chat.adminRequired"
            @click="save"
          >
            保存
          </n-button>
        </div>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.key-modal {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.lead {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-2);
}

.provider-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: min(48vh, 420px);
  overflow-y: auto;
  padding-right: 4px;
}

.provider-row {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 12px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--panel-2);
}

.provider-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.provider-title {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}

.provider-name {
  font-size: 12.5px;
  font-weight: 650;
  color: var(--text);
}

.provider-model {
  font-size: 10.5px;
  color: var(--text-3);
  overflow-wrap: anywhere;
}

.local-note {
  margin: 0;
  padding: 8px 10px;
  border: 1px dashed var(--border);
  border-radius: 8px;
  background: var(--panel);
  font-size: 11.5px;
  line-height: 1.6;
  color: var(--text-2);
}

.provider-side {
  display: flex;
  align-items: center;
  gap: 6px;
  flex: 0 0 auto;
}

.clear-btn {
  padding: 2px 4px;
  border: 0;
  background: transparent;
  color: var(--text-3);
  font-size: 11px;
  cursor: pointer;
}

.clear-btn:hover:not(:disabled) {
  color: #ff9b9b;
  text-decoration: underline;
}

.clear-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.admin-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.admin-label {
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-2);
}

.empty {
  padding: 16px 0;
  text-align: center;
  font-size: 12px;
  color: var(--text-3);
}

.error {
  margin: 0;
  font-size: 11.5px;
  color: #ff9b9b;
}

html[data-theme="light"] .error {
  color: #b4232f;
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.footer-hint {
  font-size: 11px;
  color: var(--text-3);
}

.footer-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}
</style>

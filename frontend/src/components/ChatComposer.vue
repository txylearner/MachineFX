<script setup>
import { computed, ref } from 'vue'
import { NInput } from 'naive-ui'
import { Paperclip, Send, Square, X } from 'lucide-vue-next'

const props = defineProps({
  sending: { type: Boolean, default: false },
  uploading: { type: Boolean, default: false },
  placeholder: { type: String, default: '给 AI 发消息…' },
  files: { type: Array, default: () => [] },
})
const emit = defineEmits(['send', 'stop', 'attach', 'remove'])

const value = ref('')
const inputRef = ref(null)
const fileInputRef = ref(null)
const canSend = computed(
  () => value.value.trim().length > 0 && !props.sending && !props.uploading,
)

function submit() {
  const text = value.value.trim()
  if (!text || props.sending || props.uploading) return
  emit('send', text)
  value.value = ''
}

function pickFiles() {
  if (props.sending || props.uploading) return
  fileInputRef.value?.click()
}

function onFiles(event) {
  const files = Array.from(event.target.files || [])
  event.target.value = ''
  if (files.length) emit('attach', files)
}

function sizeLabel(size) {
  const bytes = Number(size) || 0
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function onKeydown(event) {
  if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {
    event.preventDefault()
    submit()
  }
}

defineExpose({
  focus: () => inputRef.value?.focus(),
  fill: (text) => {
    value.value = text
    inputRef.value?.focus()
  },
})
</script>

<template>
  <div class="composer" :class="{ muted: sending }" @keydown="onKeydown">
    <n-input
      ref="inputRef"
      v-model:value="value"
      type="textarea"
      :bordered="false"
      :autosize="{ minRows: 1, maxRows: 6 }"
      :placeholder="placeholder"
    />

    <div v-if="files.length || uploading" class="attachments">
      <span v-for="file in files" :key="file.id" class="attachment-chip">
        <Paperclip :size="12" />
        <span class="attachment-name">{{ file.name }}</span>
        <span class="attachment-size">{{ sizeLabel(file.size) }}</span>
        <button
          type="button"
          class="attachment-remove"
          :disabled="sending"
          aria-label="移除附件"
          @click="emit('remove', file.id)"
        >
          <X :size="12" />
        </button>
      </span>
      <span v-if="uploading" class="attachment-chip uploading">正在上传…</span>
    </div>

    <div class="bar">
      <div class="left">
        <button
          type="button"
          class="attach-btn"
          :disabled="sending || uploading"
          aria-label="上传附件（txt / md / docx）"
          title="上传附件：.txt / .md / .docx（最多 3 个，单个最大 10MB）"
          @click="pickFiles"
        >
          <Paperclip :size="15" />
        </button>
        <input
          ref="fileInputRef"
          class="file-input"
          type="file"
          accept=".txt,.md,.docx"
          multiple
          @change="onFiles"
        />
        <span class="hint">
          <kbd>Enter</kbd> 发送 · <kbd>Shift</kbd> + <kbd>Enter</kbd> 换行
        </span>
      </div>
      <div class="right">
        <span v-if="value.length" class="count">{{ value.length }}</span>
        <button
          v-if="sending"
          class="send stop"
          aria-label="停止生成"
          title="停止生成"
          @click="$emit('stop')"
        >
          <Square :size="14" />
        </button>
        <button v-else class="send" :disabled="!canSend" aria-label="发送" @click="submit">
          <Send :size="17" />
        </button>
      </div>
    </div>
  </div>
</template>

<style scoped>
.composer {
  width: min(900px, 100%);
  margin: 0 auto;
  padding: 10px 12px 8px;
  border-radius: 16px;
  border: 1px solid var(--border-strong);
  background: var(--panel-solid);
  box-shadow: var(--shadow);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.composer:focus-within {
  border-color: rgba(124, 92, 255, 0.55);
  box-shadow: 0 0 0 4px rgba(124, 92, 255, 0.12), var(--shadow);
}

.bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 6px 4px 0;
}

.left {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.attach-btn {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  border-radius: 9px;
  color: var(--text-3);
  transition: background-color 0.15s ease, color 0.15s ease;
}

.attach-btn:hover:not(:disabled) {
  background: var(--panel-2);
  color: var(--text);
}

.attach-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.file-input {
  display: none;
}

.attachments {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 2px 4px 8px;
}

.attachment-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  max-width: 280px;
  padding: 4px 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  color: var(--text-2);
  font-size: 10.5px;
}

.attachment-name {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.attachment-size {
  flex: 0 0 auto;
  color: var(--text-3);
}

.attachment-remove {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  padding: 2px;
  color: var(--text-3);
  border-radius: 4px;
}

.attachment-remove:hover:not(:disabled) {
  color: var(--text);
  background: var(--accent-soft);
}

.attachment-chip.uploading {
  color: var(--accent);
}

.hint {
  font-size: 10.5px;
  color: var(--text-3);
}

.right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.count {
  font-size: 10.5px;
  color: var(--text-3);
  font-variant-numeric: tabular-nums;
}

.send {
  display: grid;
  place-items: center;
  width: 36px;
  height: 36px;
  border-radius: 12px;
  color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  box-shadow: 0 8px 20px var(--accent-glow);
  transition: transform 0.15s ease, opacity 0.15s ease, box-shadow 0.15s ease;
}

.send:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 12px 24px var(--accent-glow);
}

.send:disabled {
  cursor: not-allowed;
  opacity: 0.42;
  box-shadow: none;
}

.send.stop {
  background: var(--panel-2);
  color: var(--text);
  border: 1px solid var(--border-strong);
  box-shadow: none;
}

@media (max-width: 640px) {
  .hint {
    display: none;
  }
}
</style>

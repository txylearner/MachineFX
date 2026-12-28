<script setup>
import { Download, FileSpreadsheet, FileText, Paperclip, Presentation } from 'lucide-vue-next'

defineProps({
  files: { type: Array, default: () => [] },
})

function iconFor(file) {
  const name = String(file.name || '').toLowerCase()
  if (name.endsWith('.pptx')) return Presentation
  if (name.endsWith('.xlsx')) return FileSpreadsheet
  if (name.endsWith('.pdf') || name.endsWith('.docx')) return FileText
  return Paperclip
}

function kindLabel(file) {
  return file.kind === 'upload' ? '上传附件' : '生成文件'
}

function sizeLabel(size) {
  const bytes = Number(size) || 0
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
</script>

<template>
  <div v-if="files.length" class="file-cards">
    <a
      v-for="file in files"
      :key="file.id"
      class="file-card"
      :href="file.download_url"
      :download="file.name"
      target="_blank"
      rel="noopener noreferrer"
    >
      <span class="file-icon"><component :is="iconFor(file)" :size="16" /></span>
      <span class="file-main">
        <span class="file-name">{{ file.name }}</span>
        <span class="file-sub">{{ kindLabel(file) }} · {{ sizeLabel(file.size) }}</span>
      </span>
      <Download :size="14" class="file-download" />
    </a>
  </div>
</template>

<style scoped>
.file-cards {
  display: flex;
  flex-direction: column;
  gap: 6px;
  width: 100%;
  margin-top: 8px;
}

.file-cards.is-user-files {
  align-items: flex-end;
}

.file-card {
  display: flex;
  align-items: center;
  gap: 9px;
  width: 100%;
  max-width: 360px;
  padding: 8px 10px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background: var(--panel-2);
  color: var(--text);
  text-decoration: none;
  transition: border-color 0.15s ease, transform 0.15s ease;
}

.file-card:hover {
  border-color: var(--border-strong);
  transform: translateY(-1px);
}

.file-icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 30px;
  height: 30px;
  border-radius: 9px;
  color: var(--accent);
  background: var(--accent-soft);
}

.file-main {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  flex: 1;
}

.file-name {
  font-size: 11.5px;
  font-weight: 600;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.file-sub {
  font-size: 10px;
  color: var(--text-3);
}

.file-download {
  flex: 0 0 auto;
  color: var(--text-3);
}
</style>

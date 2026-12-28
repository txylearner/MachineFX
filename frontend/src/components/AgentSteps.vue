<script setup>
import { Search } from 'lucide-vue-next'

import { safeHttpUrl } from '@/utils/url'

defineProps({
  steps: { type: Array, default: () => [] },
  sources: { type: Array, default: () => [] },
})
</script>

<template>
  <section class="trace">
    <div v-if="steps.length" class="steps">
      <span v-for="(step, index) in steps" :key="index" class="step">
        <Search :size="12" />
        <span>已搜索：{{ step.query || '（空关键词）' }}（{{ step.count }} 条）</span>
      </span>
    </div>

    <ul v-if="sources.length" class="sources">
      <li v-for="source in sources" :key="source.url">
        <template v-if="safeHttpUrl(source.url)">
          <a :href="safeHttpUrl(source.url)" target="_blank" rel="noopener noreferrer">
            {{ source.title || source.url }}
          </a>
        </template>
        <span v-else class="source-text">{{ source.title || source.url }}</span>
      </li>
    </ul>
  </section>
</template>

<style scoped>
.trace {
  width: min(78%, 680px);
  margin: -10px 0 22px 46px;
  padding: 10px 13px;
  border-radius: 12px;
  border: 1px dashed var(--border-strong);
  background: var(--panel-2);
  font-size: 11.5px;
  color: var(--text-2);
}

.steps {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.step {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  color: var(--text-2);
}

.step svg {
  color: var(--accent);
  flex: 0 0 auto;
}

.sources {
  margin: 8px 0 0;
  padding: 0 0 0 2px;
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.sources li {
  min-width: 0;
}

.sources a {
  display: block;
  color: var(--accent);
  text-decoration: none;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.sources a:hover {
  text-decoration: underline;
}

.sources .source-text {
  display: block;
  color: var(--text-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

@media (max-width: 640px) {
  .trace {
    width: calc(86% - 46px);
    margin-left: 46px;
  }
}
</style>

<script setup>
import { computed, onMounted, ref } from "vue"
import { useRouter } from "vue-router"
import { NButton } from "naive-ui"
import {
  ArrowRight,
  CircleCheck,
  CircleX,
  Clock,
  FileText,
  FolderOpen,
  ListChecks,
  LoaderCircle,
  Plus,
  RefreshCw,
  Sparkles,
  TriangleAlert,
} from "lucide-vue-next"

import ProjectFormModal from "@/components/ProjectFormModal.vue"
import { api } from "@/api/client"
import { formatRelative } from "@/utils/format"
import { runStatusLabel } from "@/utils/projects"

const router = useRouter()
const projects = ref([])
const loading = ref(true)
const error = ref("")
const showCreate = ref(false)

const activeCount = computed(() => projects.value.filter((item) => item.status === "active").length)
const totalRuns = computed(() =>
  projects.value.reduce((sum, item) => sum + (Number(item.run_count) || 0), 0),
)

async function loadProjects() {
  loading.value = true
  error.value = ""
  try {
    const data = await api.listProjects()
    projects.value = Array.isArray(data?.projects) ? data.projects : []
  } catch (reason) {
    error.value = (reason && reason.message) || "项目列表加载失败，请稍后重试"
  } finally {
    loading.value = false
  }
}

onMounted(loadProjects)

function openProject(id) {
  if (id) router.push({ name: "project-detail", params: { id } })
}

function handleCreated(project) {
  showCreate.value = false
  if (project?.id) {
    router.push({ name: "project-detail", params: { id: project.id } })
  } else {
    loadProjects()
  }
}

function latestTone(project) {
  if (!project.latest_run) return "idle"
  if (project.latest_run.status === "succeeded") return "ok"
  if (project.latest_run.status === "failed") return "bad"
  return "idle"
}

function latestLabel(project) {
  if (!project.latest_run) return "暂无运行"
  return project.latest_run.status === "succeeded"
    ? "最近运行成功"
    : project.latest_run.status === "failed"
      ? "最近运行失败"
      : runStatusLabel(project.latest_run.status)
}

function latestIcon(project) {
  if (!project.latest_run) return Clock
  return project.latest_run.status === "succeeded" ? CircleCheck : CircleX
}
</script>

<template>
  <div class="projects-page">
    <div class="inner">
      <header class="hero">
        <div class="hero-copy">
          <p class="eyebrow"><FolderOpen :size="14" /> 项目 · 交付工作台</p>
          <h1>项目：一个项目只解决一个问题</h1>
          <p class="sub">
            用一句具体问题、一份验收标准和少量资料，把一次课程任务或答辩准备变成可运行、可检查、可导出的交付。
          </p>
        </div>
        <div class="hero-side">
          <span v-if="!loading && !error" class="stat">{{ activeCount }} 个进行中 · 累计 {{ totalRuns }} 次运行</span>
          <n-button type="primary" size="large" @click="showCreate = true">
            <template #icon><Plus :size="16" /></template>
            新建项目
          </n-button>
        </div>
      </header>

      <div v-if="loading" class="state-card">
        <LoaderCircle :size="22" class="spin" />
        <p>正在加载项目…</p>
      </div>

      <div v-else-if="error" class="state-card error-state" role="alert">
        <span class="state-icon bad"><TriangleAlert :size="22" /></span>
        <h2>项目列表加载失败</h2>
        <p>{{ error }}</p>
        <n-button @click="loadProjects">
          <template #icon><RefreshCw :size="15" /></template>
          重试
        </n-button>
      </div>

      <div v-else-if="!projects.length" class="state-card empty-state">
        <span class="state-icon"><FolderOpen :size="28" /></span>
        <h2>还没有项目</h2>
        <p>一个项目只解决一个具体问题。先写下一句话问题、验收标准和资料，再绑定一个 Skill 开始交付。</p>
        <n-button type="primary" @click="showCreate = true">
          <template #icon><Plus :size="15" /></template>
          新建第一个项目
        </n-button>
      </div>

      <template v-else>
        <div class="project-grid">
          <button
            v-for="item in projects"
            :key="item.id"
            type="button"
            class="project-card"
            @click="openProject(item.id)"
          >
            <div class="card-head">
              <span class="folder-badge"><FolderOpen :size="19" /></span>
              <span class="skill-badge">
                <Sparkles :size="12" />
                {{ item.skill_name || item.skill_id }}
                <span class="skill-version">v{{ item.skill_version }}</span>
              </span>
            </div>
            <h2 class="card-name">{{ item.name }}</h2>
            <p class="card-goal">{{ item.goal }}</p>
            <div class="card-stats">
              <span><FileText :size="13" /> {{ item.material_count ?? 0 }} 份资料</span>
              <span><ListChecks :size="13" /> {{ item.run_count ?? 0 }} 次运行</span>
            </div>
            <div class="card-foot">
              <span class="run-state" :class="latestTone(item)">
                <component :is="latestIcon(item)" :size="13" />
                {{ latestLabel(item) }}
                <template v-if="item.latest_run"> · {{ formatRelative(item.latest_run.created_at) || "—" }}</template>
              </span>
              <span class="open-hint">打开 <ArrowRight :size="13" /></span>
            </div>
            <div class="card-updated">更新于 {{ formatRelative(item.updated_at) || "—" }}</div>
          </button>
        </div>

        <div class="list-foot">
          <p>每次运行都会记录结果并生成检查报告；成功运行可导出交付包。点开项目即可运行与查看历史。</p>
          <p class="shared-note">
            共享工作区：当前没有账号与权限隔离，所有站点访问者都能查看并运行全部项目；本轮暂不支持编辑 / 删除项目或追加资料。
          </p>
        </div>
      </template>
    </div>

    <ProjectFormModal v-model:show="showCreate" @created="handleCreated" />
  </div>
</template>

<style scoped>
.projects-page {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 30px 24px 48px;
}

.inner {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
}

.hero {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 22px;
  margin-bottom: 24px;
}

.hero-copy {
  min-width: 0;
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin: 0 0 9px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--accent);
}

.hero h1 {
  margin: 0;
  font-size: clamp(21px, 2.4vw, 27px);
  font-weight: 680;
  line-height: 1.35;
  letter-spacing: -0.02em;
}

.sub {
  max-width: 680px;
  margin: 10px 0 0;
  font-size: 12.5px;
  line-height: 1.75;
  color: var(--text-2);
}

.hero-side {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 9px;
  flex: 0 0 auto;
}

.stat {
  font-size: 10.5px;
  color: var(--text-3);
  white-space: nowrap;
}

.project-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(310px, 1fr));
  gap: 14px;
}

.project-card {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  width: 100%;
  min-height: 214px;
  padding: 18px 18px 14px;
  text-align: left;
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--panel-solid);
  color: var(--text);
  transition: border-color 0.15s ease, transform 0.15s ease, box-shadow 0.15s ease;
}

.project-card:hover {
  transform: translateY(-2px);
  border-color: rgba(124, 92, 255, 0.42);
  box-shadow: var(--shadow);
}

.project-card:focus-visible {
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}

.card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.folder-badge {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 36px;
  height: 36px;
  border-radius: 11px;
  color: #fff;
  background: linear-gradient(135deg, var(--accent), var(--accent-2));
  box-shadow: 0 8px 18px var(--accent-glow);
}

.skill-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  max-width: 70%;
  padding: 4px 8px;
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 10px;
  color: var(--text-2);
  background: var(--panel-2);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.skill-version {
  color: var(--text-3);
}

.card-name {
  margin: 13px 0 0;
  font-size: 15px;
  font-weight: 650;
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.card-goal {
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  margin: 7px 0 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-2);
}

.card-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 13px;
  font-size: 10.5px;
  color: var(--text-3);
}

.card-stats span {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.card-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: auto;
  padding-top: 13px;
}

.run-state {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  font-size: 10.5px;
  color: var(--text-3);
}

.run-state.ok {
  color: #62d6a0;
}

.run-state.bad {
  color: #ff8f8f;
}

html[data-theme="light"] .run-state.ok {
  color: #168a57;
}

html[data-theme="light"] .run-state.bad {
  color: #c03939;
}

.open-hint {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  flex: 0 0 auto;
  font-size: 11px;
  color: var(--accent);
}

.card-updated {
  margin-top: 6px;
  font-size: 10px;
  color: var(--text-3);
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  margin-top: 38px;
  padding: 44px 22px;
  border: 1px solid var(--border);
  border-radius: 18px;
  background: var(--panel);
  text-align: center;
}

.state-card h2 {
  margin: 2px 0 0;
  font-size: 16px;
  font-weight: 650;
}

.state-card p {
  max-width: 500px;
  margin: 0;
  font-size: 12px;
  line-height: 1.75;
  color: var(--text-2);
}

.state-icon {
  display: grid;
  place-items: center;
  width: 54px;
  height: 54px;
  border-radius: 16px;
  color: var(--accent);
  background: var(--accent-soft);
}

.state-icon.bad {
  color: #ff9a9a;
  background: rgba(240, 97, 109, 0.12);
}

.spin {
  color: var(--accent);
  animation: spin 0.9s linear infinite;
}

@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}

.list-foot {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 22px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--text-3);
}

.list-foot p {
  margin: 0;
}

.shared-note {
  color: var(--text-3);
}

@media (max-width: 960px) {
  .projects-page {
    padding: 24px 18px 40px;
  }
}

@media (max-width: 640px) {
  .projects-page {
    padding: 18px 14px 32px;
  }

  .hero {
    flex-direction: column;
    gap: 14px;
    margin-bottom: 18px;
  }

  .hero-side {
    align-items: stretch;
    width: 100%;
    flex-direction: row-reverse;
    justify-content: space-between;
    flex-wrap: wrap;
  }

  .project-grid {
    grid-template-columns: 1fr;
  }

  .state-card {
    margin-top: 22px;
    padding: 32px 16px;
  }
}
</style>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue"
import { useRoute } from "vue-router"
import { NAlert, NButton, NInput } from "naive-ui"
import {
  ArrowLeft,
  BookOpen,
  CircleCheck,
  CircleX,
  Clock,
  Download,
  ExternalLink,
  FolderOpen,
  Info,
  ListChecks,
  LoaderCircle,
  Package,
  Play,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Target,
  TriangleAlert,
} from "lucide-vue-next"

import FileCards from "@/components/FileCards.vue"
import { api, projectExportUrl } from "@/api/client"
import {
  DEFAULT_RUN_INSTRUCTION,
  checkReportSummary,
  checkTone,
  formatDateTime,
  formatElapsed,
  runStatusLabel,
  safeHttpUrl,
  toolLabel,
} from "@/utils/projects"

const route = useRoute()
const projectId = computed(() => String(route.params.id || ""))
const project = ref(null)
const loading = ref(true)
const loadError = ref("")
const notFound = ref(false)

const runMessage = ref("")
const runMessageInitialized = ref(false)
const running = ref(false)
const elapsedMs = ref(0)
const runError = ref("")
const latestRunId = ref("")

let elapsedTimer = null
let startedAt = 0

const elapsedLabel = computed(() => `${(elapsedMs.value / 1000).toFixed(1)}s`)
const hasRuns = computed(() => (project.value?.runs?.length || 0) > 0)
const canRun = computed(() => Boolean(project.value) && !running.value && project.value.status === "active")

function stopTimer() {
  if (elapsedTimer) {
    clearInterval(elapsedTimer)
    elapsedTimer = null
  }
}

function defaultInstruction(proj) {
  return proj?.skill?.starters?.[0] || DEFAULT_RUN_INSTRUCTION
}

async function fetchProject({ silent = false } = {}) {
  if (!silent) {
    loading.value = true
    loadError.value = ""
    notFound.value = false
  }
  try {
    const data = await api.getProject(projectId.value)
    project.value = data
    if (!runMessageInitialized.value) {
      runMessage.value = defaultInstruction(data)
      runMessageInitialized.value = true
    }
    return true
  } catch (reason) {
    if (!silent) {
      project.value = null
      if (reason && reason.status === 404) {
        notFound.value = true
      } else {
        loadError.value = (reason && reason.message) || "项目详情加载失败，请稍后重试"
      }
    }
    return false
  } finally {
    if (!silent) loading.value = false
  }
}

onMounted(() => fetchProject())

watch(
  () => route.params.id,
  async (id) => {
    if (!id) return
    stopTimer()
    running.value = false
    project.value = null
    runMessage.value = ""
    runMessageInitialized.value = false
    runError.value = ""
    latestRunId.value = ""
    await fetchProject()
  },
)

onBeforeUnmount(stopTimer)

function handleStarter(text) {
  if (running.value) return
  runMessage.value = text
  runError.value = ""
}

async function handleRun() {
  if (!canRun.value) return
  runError.value = ""
  running.value = true
  elapsedMs.value = 0
  startedAt = performance.now()
  stopTimer()
  elapsedTimer = setInterval(() => {
    elapsedMs.value = performance.now() - startedAt
  }, 100)
  try {
    const result = await api.runProject(projectId.value, runMessage.value.trim() || null)
    latestRunId.value = result?.id || ""
    const refreshed = await fetchProject({ silent: true })
    if (!refreshed) {
      runError.value = "运行已完成，但刷新项目详情失败；请点击右上角重试加载。"
    } else {
      await nextTick()
      if (latestRunId.value) {
        document
          .getElementById(`run-${latestRunId.value}`)
          ?.scrollIntoView({ behavior: "smooth", block: "nearest" })
      }
    }
  } catch (reason) {
    runError.value = (reason && reason.message) || "运行失败，请稍后重试"
    // 失败运行可能已写入历史：静默刷新一次，让用户看到失败原因；不覆盖当前错误提示。
    await fetchProject({ silent: true })
  } finally {
    stopTimer()
    running.value = false
  }
}

function checkSummary(run) {
  return checkReportSummary(run?.checks)
}

function canExportRun(run) {
  if (!run || run.status !== "succeeded") return false
  if (!run.checks || !run.files?.length) return false
  return Number(checkSummary(run).fail || 0) === 0
}
</script>

<template>
  <div class="project-page">
    <div class="inner">
      <router-link to="/projects" class="back-link">
        <ArrowLeft :size="14" />
        返回项目列表
      </router-link>

      <div v-if="loading" class="state-card">
        <LoaderCircle :size="22" class="spin" />
        <p>正在加载项目…</p>
      </div>

      <div v-else-if="notFound" class="state-card">
        <span class="state-icon"><FolderOpen :size="26" /></span>
        <h2>项目不存在</h2>
        <p>这个项目可能已被删除，或者链接有误。请返回项目列表重新选择。</p>
        <router-link to="/projects" class="back-btn"><ArrowLeft :size="14" /> 返回项目列表</router-link>
      </div>

      <div v-else-if="loadError" class="state-card error-state" role="alert">
        <span class="state-icon bad"><TriangleAlert :size="24" /></span>
        <h2>项目详情加载失败</h2>
        <p>{{ loadError }}</p>
        <n-button @click="fetchProject()">
          <template #icon><RefreshCw :size="15" /></template>
          重试
        </n-button>
      </div>

      <template v-else-if="project">
        <header class="hero">
          <div class="hero-main">
            <div class="hero-meta">
              <span class="status-pill"><span class="status-dot" /> 进行中</span>
              <span class="meta-text">创建于 {{ formatDateTime(project.created_at) || "—" }}</span>
              <span v-if="project.default_provider" class="meta-text">默认模型：{{ project.default_provider }}</span>
            </div>
            <h1>{{ project.name }}</h1>
            <p class="hero-goal">
              <Target :size="17" class="goal-icon" />
              <span>{{ project.goal }}</span>
            </p>
          </div>
          <div class="hero-skill">
            <span class="eyebrow"><Sparkles :size="13" /> 绑定 Skill</span>
            <template v-if="project.skill">
              <strong>{{ project.skill.name }} <span class="skill-version">v{{ project.skill.version }}</span></strong>
              <p>{{ project.skill.description }}</p>
            </template>
            <p v-else>未绑定 Skill</p>
          </div>
        </header>

        <div class="layout">
          <div class="main-col">
            <section class="panel contract-panel">
              <header class="panel-head">
                <span class="panel-icon"><ListChecks :size="16" /></span>
                <div>
                  <h2>交付契约</h2>
                  <p>这一页定义“要解决什么、怎样算完成、不做什么”。</p>
                </div>
              </header>

              <div class="contract-block">
                <h3><Target :size="13" /> 要解决的问题</h3>
                <p class="contract-goal">{{ project.goal }}</p>
              </div>

              <div class="contract-grid">
                <div class="contract-block">
                  <h3>
                    <CircleCheck :size="13" />
                    验收标准
                    <span class="count">{{ project.acceptance?.length || 0 }} 条</span>
                  </h3>
                  <ul class="acceptance-list">
                    <li v-for="(item, index) in project.acceptance" :key="index">
                      <span class="check-box"><CircleCheck :size="14" /></span>
                      <span>{{ item }}</span>
                    </li>
                  </ul>
                </div>
                <div class="contract-side">
                  <div v-if="project.out_of_scope" class="contract-block">
                    <h3><CircleX :size="13" /> 不做什么（排除项）</h3>
                    <p class="pre-line">{{ project.out_of_scope }}</p>
                  </div>
                  <div v-if="project.instructions" class="contract-block">
                    <h3><ShieldCheck :size="13" /> 项目指令</h3>
                    <p class="pre-line">{{ project.instructions }}</p>
                  </div>
                  <div v-if="!project.out_of_scope && !project.instructions" class="contract-block muted-block">
                    <p class="hint">创建时未填写排除项与项目指令。</p>
                  </div>
                </div>
              </div>
            </section>

            <section class="panel run-panel">
              <header class="panel-head">
                <span class="panel-icon"><Play :size="16" /></span>
                <div>
                  <h2>运行交付</h2>
                  <p>按项目契约、当前 Skill 与资料运行一次 Agent；结果和检查会记入下方历史。</p>
                </div>
              </header>

              <div v-if="project.skill?.starters?.length" class="starter-row">
                <span class="starter-label">推荐提问</span>
                <button
                  v-for="(starter, index) in project.skill.starters"
                  :key="index"
                  type="button"
                  class="starter-chip"
                  :disabled="running"
                  @click="handleStarter(starter)"
                >
                  {{ starter }}
                </button>
              </div>

              <label for="run-message" class="field-label">本次要求</label>
              <n-input
                id="run-message"
                v-model:value="runMessage"
                type="textarea"
                :autosize="{ minRows: 3, maxRows: 7 }"
                :disabled="running"
                placeholder="输入本次运行的要求，或直接使用 Skill 的推荐提问"
              />
              <div class="run-bar">
                <div class="run-info">
                  <template v-if="running">
                    <LoaderCircle :size="15" class="spin" />
                    正在运行… 已用 {{ elapsedLabel }}
                  </template>
                  <template v-else>
                    <Info :size="14" />
                    运行通常需要数秒，请勿关闭页面；结果与检查报告会持久保存。
                  </template>
                </div>
                <n-button type="primary" :loading="running" :disabled="!canRun" @click="handleRun">
                  <template #icon><Play :size="15" /></template>
                  {{ running ? "正在运行" : "开始运行" }}
                </n-button>
              </div>

              <n-alert v-if="runError" type="error" :bordered="false" class="run-error" role="alert">
                <div class="run-error-line">
                  <span>{{ runError }}</span>
                  <button type="button" class="text-btn" :disabled="running" @click="handleRun">重试</button>
                </div>
              </n-alert>
            </section>

            <section class="panel history-panel">
              <header class="panel-head">
                <span class="panel-icon"><Clock :size="16" /></span>
                <div>
                  <h2>运行历史</h2>
                  <p>最新在前；每次运行保存模型、耗时、产物、来源与确定性检查结果。</p>
                </div>
              </header>

              <div v-if="!hasRuns" class="empty-inline">
                <span class="empty-icon"><Package :size="22" /></span>
                <div>
                  <strong>还没有运行记录</strong>
                  <p>填好本次要求并点击「开始运行」，第一次交付会出现在这里；成功后可以导出交付包。</p>
                </div>
              </div>

              <div v-else class="run-list">
                <article
                  v-for="run in project.runs"
                  :id="`run-${run.id}`"
                  :key="run.id"
                  class="run-card"
                  :class="{ 'is-new': run.id === latestRunId, 'is-failed': run.status === 'failed' }"
                >
                  <header class="run-head">
                    <div class="run-head-main">
                      <span class="run-pill" :class="run.status === 'succeeded' ? 'ok' : 'bad'">
                        <component :is="run.status === 'succeeded' ? CircleCheck : CircleX" :size="13" />
                        {{ runStatusLabel(run.status) }}
                      </span>
                      <span v-if="run.id === latestRunId" class="new-pill">本次运行</span>
                      <span class="run-time"><Clock :size="12" /> {{ formatDateTime(run.created_at) || "—" }}</span>
                    </div>
                    <span class="run-elapsed">{{ formatElapsed(run.elapsed_ms) }}</span>
                  </header>

                  <div class="run-meta">
                    <span>{{ run.provider || "—" }} / {{ run.model || "—" }}</span>
                    <span>Skill：{{ run.skill_id }}@{{ run.skill_version }}</span>
                  </div>

                  <div v-if="run.instruction" class="run-block">
                    <h4>本次要求</h4>
                    <p class="pre-line instruction-text">{{ run.instruction }}</p>
                  </div>

                  <template v-if="run.status === 'succeeded'">
                    <div v-if="run.reply" class="run-block">
                      <h4>交付结果</h4>
                      <p class="pre-line reply-text">{{ run.reply }}</p>
                    </div>

                    <div v-if="run.files?.length" class="run-block">
                      <h4><Download :size="13" /> 交付物</h4>
                      <FileCards :files="run.files" />
                    </div>

                    <div v-if="run.steps?.length" class="run-block">
                      <h4>执行步骤</h4>
                      <div class="steps">
                        <span v-for="(step, index) in run.steps" :key="index" class="step-chip">
                          已搜索：{{ step.query || "（空关键词）" }}（{{ step.count }} 条）
                        </span>
                      </div>
                    </div>

                    <div v-if="run.sources?.length" class="run-block">
                      <h4>来源</h4>
                      <ul class="sources">
                        <li v-for="(source, index) in run.sources" :key="index">
                          <template v-if="safeHttpUrl(source.url)">
                            <a :href="safeHttpUrl(source.url)" target="_blank" rel="noopener noreferrer">
                              {{ source.title || source.url }}
                              <ExternalLink :size="11" />
                            </a>
                          </template>
                          <span v-else>{{ source.title || source.url }}</span>
                        </li>
                      </ul>
                    </div>

                    <div v-if="run.checks" class="run-block checks-block">
                      <div class="checks-head">
                        <h4><ShieldCheck :size="14" /> 确定性检查</h4>
                        <div class="check-summary">
                          <span class="check-pill pass">PASS {{ checkSummary(run).pass }}</span>
                          <span class="check-pill warn">WARN {{ checkSummary(run).warn }}</span>
                          <span class="check-pill fail">FAIL {{ checkSummary(run).fail }}</span>
                        </div>
                      </div>
                      <ul v-if="run.checks.items?.length" class="check-list">
                        <li v-for="item in run.checks.items" :key="item.id" class="check-item">
                          <span class="check-pill" :class="checkTone(item.status)">{{ item.status }}</span>
                          <div class="check-copy">
                            <strong>{{ item.label }}</strong>
                            <p>{{ item.detail }}</p>
                          </div>
                        </li>
                      </ul>
                      <div v-if="run.checks.not_checked?.length" class="not-checked-block">
                        <h5><TriangleAlert :size="13" /> 未检查项（需人工核对）</h5>
                        <ul class="not-checked">
                          <li v-for="(item, index) in run.checks.not_checked" :key="index">{{ item }}</li>
                        </ul>
                      </div>
                      <p class="checks-note">检查只做确定性规则核对，不代表内容真实、来源可靠或排版美观；请按人工复核清单确认。</p>
                    </div>
                  </template>

                  <template v-else>
                    <div class="run-failure">
                      <TriangleAlert :size="18" />
                      <div>
                        <strong>本次运行失败</strong>
                        <p>{{ run.error || "模型或上游服务暂时不可用，未生成交付物。" }}</p>
                      </div>
                    </div>
                  </template>

                  <footer class="run-foot">
                    <span v-if="canExportRun(run)" class="export-hint">
                      导出 zip：交付物 + 运行清单 + 检查报告 + 来源 + 人工复核清单（不含密钥 / 数据库）
                    </span>
                    <span v-else-if="run.status === 'succeeded'" class="export-hint export-blocked">
                      本次运行存在 FAIL 检查或没有生成交付物，不能导出交付包；请修正后重试。
                    </span>
                    <span v-else class="export-hint">失败运行不会进入交付包；可调整要求后重试。</span>
                    <a
                      v-if="canExportRun(run)"
                      class="export-btn"
                      :href="projectExportUrl(projectId, run.id)"
                      download
                    >
                      <Download :size="14" /> 导出交付包
                    </a>
                  </footer>
                </article>
              </div>
            </section>
          </div>

          <aside class="side-col">
            <section class="panel side-panel">
              <header class="panel-head">
                <span class="panel-icon"><Sparkles :size="15" /></span>
                <div><h2>当前 Skill</h2></div>
              </header>
              <template v-if="project.skill">
                <div class="skill-title">
                  <strong>{{ project.skill.name }}</strong>
                  <span class="version-badge">v{{ project.skill.version }}</span>
                </div>
                <p class="side-desc">{{ project.skill.description }}</p>
                <div class="side-block">
                  <h4>允许工具</h4>
                  <div class="tool-list">
                    <span v-for="tool in project.skill.tools" :key="tool" class="tool-chip">
                      {{ toolLabel(tool) }}
                    </span>
                    <span v-if="!project.skill.tools?.length" class="hint">无（纯写作 / 分析）</span>
                  </div>
                </div>
                <p v-if="project.skill.requires_agent" class="agent-note">
                  <Info :size="13" /> 该项目运行时始终使用 Agent 流程。
                </p>
                <p class="side-note">
                  Skill 是版本化任务配方，只收窄可用工具，不执行任意代码；工具白名单由服务端强制。
                </p>
              </template>
              <p v-else class="hint">项目未绑定 Skill。</p>
            </section>

            <section class="panel side-panel">
              <header class="panel-head">
                <span class="panel-icon"><BookOpen :size="15" /></span>
                <div>
                  <h2>项目资料</h2>
                  <p>{{ project.materials?.length || 0 }} 份 · 运行时按预算注入</p>
                </div>
              </header>
              <FileCards v-if="project.materials?.length" :files="project.materials" />
              <p v-else class="hint">创建项目时未选择资料。Skill 仍可运行，但本次交付不会引用项目资料。</p>
              <p v-if="project.materials?.length" class="side-note">
                资料仅作为参考上下文，不写入聊天历史；本轮不支持追加 / 删除资料。
              </p>
            </section>

            <div class="shared-note">
              单账号模式：登录后所有会话、文件和项目由当前唯一账号统一管理，不区分成员权限；外部访客无法访问。本轮不支持编辑 / 删除项目。
            </div>
          </aside>
        </div>
      </template>
    </div>
  </div>
</template>

<style scoped>
.project-page {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 24px 24px 48px;
}

.inner {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
}

.back-link {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  margin-bottom: 14px;
  font-size: 11.5px;
  color: var(--text-2);
  text-decoration: none;
}

.back-link:hover {
  color: var(--text);
}

.hero {
  display: flex;
  align-items: stretch;
  justify-content: space-between;
  gap: 18px;
  margin-bottom: 18px;
}

.hero-main {
  flex: 1;
  min-width: 0;
  padding: 20px 22px;
  border: 1px solid var(--border);
  border-radius: 18px;
  background: var(--panel);
}

.hero-meta {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 9px;
  margin-bottom: 10px;
}

.status-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 10px;
  color: #62d6a0;
  background: rgba(65, 196, 140, 0.12);
}

.status-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: currentColor;
}

.meta-text {
  font-size: 10.5px;
  color: var(--text-3);
}

.hero h1 {
  margin: 0;
  font-size: clamp(22px, 2.5vw, 29px);
  font-weight: 680;
  line-height: 1.35;
  letter-spacing: -0.02em;
  overflow-wrap: anywhere;
}

.hero-goal {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin: 10px 0 0;
  font-size: 13.5px;
  line-height: 1.75;
  color: var(--text-2);
  overflow-wrap: anywhere;
}

.goal-icon {
  flex: 0 0 auto;
  margin-top: 4px;
  color: var(--accent);
}

.hero-skill {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 5px;
  flex: 0 0 255px;
  padding: 18px 18px;
  border: 1px solid var(--border);
  border-radius: 18px;
  background: linear-gradient(150deg, var(--accent-soft), transparent 72%), var(--panel-solid);
}

.eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 10px;
  font-weight: 600;
  color: var(--accent);
}

.hero-skill strong {
  font-size: 14px;
  font-weight: 650;
}

.skill-version {
  font-size: 10.5px;
  font-weight: 500;
  color: var(--text-3);
}

.hero-skill p {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.65;
  color: var(--text-2);
}

.layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
  align-items: start;
}

.main-col,
.side-col {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.panel {
  border: 1px solid var(--border);
  border-radius: 16px;
  background: var(--panel-solid);
  padding: 18px 20px;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  gap: 9px;
  margin-bottom: 14px;
}

.panel-icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  border-radius: 9px;
  color: var(--accent);
  background: var(--accent-soft);
}

.panel-head h2 {
  margin: 0;
  font-size: 14px;
  font-weight: 650;
}

.panel-head p {
  margin: 3px 0 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-3);
}

.contract-block {
  min-width: 0;
}

.contract-block + .contract-block {
  margin-top: 14px;
}

.contract-block h3 {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 0 0 7px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--text-2);
}

.contract-block h3 svg {
  color: var(--accent);
}

.count {
  margin-left: auto;
  font-size: 10px;
  font-weight: 400;
  color: var(--text-3);
}

.contract-goal {
  margin: 0;
  font-size: 13px;
  line-height: 1.75;
  color: var(--text);
  overflow-wrap: anywhere;
}

.contract-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 18px;
  margin-top: 15px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
}

.acceptance-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.acceptance-list li {
  display: flex;
  align-items: flex-start;
  gap: 7px;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text);
  overflow-wrap: anywhere;
}

.check-box {
  flex: 0 0 auto;
  margin-top: 2px;
  color: #62d6a0;
}

.contract-side {
  min-width: 0;
}

.pre-line {
  margin: 0;
  white-space: pre-line;
  font-size: 11.5px;
  line-height: 1.75;
  color: var(--text-2);
  overflow-wrap: anywhere;
}

.muted-block {
  padding: 9px 10px;
  border-radius: 9px;
  background: var(--panel-2);
}

.hint {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--text-3);
}

.starter-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
  margin-bottom: 10px;
}

.starter-label {
  font-size: 10px;
  color: var(--text-3);
}

.starter-chip {
  padding: 4px 9px;
  border: 1px solid var(--border);
  border-radius: 999px;
  font-size: 10px;
  color: var(--text-2);
  background: var(--panel-2);
  transition: border-color 0.15s ease, color 0.15s ease;
}

.starter-chip:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--text);
}

.starter-chip:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.field-label {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text-2);
}

.run-panel :deep(.n-input) {
  width: 100%;
}

.run-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 10px;
}

.run-info {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-3);
}

.run-info svg {
  flex: 0 0 auto;
}

.run-error {
  margin-top: 10px;
}

.run-error-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.text-btn {
  flex: 0 0 auto;
  padding: 0;
  font-size: 11.5px;
  color: var(--accent);
  text-decoration: underline;
}

.text-btn:disabled {
  opacity: 0.5;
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

.empty-inline {
  display: flex;
  align-items: flex-start;
  gap: 11px;
  padding: 18px 16px;
  border: 1px dashed var(--border-strong);
  border-radius: 12px;
}

.empty-icon {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 40px;
  height: 40px;
  border-radius: 11px;
  color: var(--accent);
  background: var(--accent-soft);
}

.empty-inline strong {
  display: block;
  font-size: 12px;
  font-weight: 620;
}

.empty-inline p {
  margin: 4px 0 0;
  font-size: 10.5px;
  line-height: 1.7;
  color: var(--text-3);
}

.run-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.run-card {
  padding: 14px 15px;
  border: 1px solid var(--border);
  border-radius: 13px;
  background: var(--panel-2);
  scroll-margin-top: 12px;
}

.run-card.is-new {
  border-color: rgba(124, 92, 255, 0.5);
  box-shadow: 0 0 0 2px var(--accent-soft);
}

.run-card.is-failed {
  border-color: rgba(240, 97, 109, 0.3);
}

.run-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.run-head-main {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 7px;
  min-width: 0;
}

.run-pill {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px 8px;
  border-radius: 999px;
  font-size: 10px;
  font-weight: 600;
}

.run-pill.ok {
  color: #62d6a0;
  background: rgba(65, 196, 140, 0.12);
}

.run-pill.bad {
  color: #ff9a9a;
  background: rgba(240, 97, 109, 0.12);
}

.new-pill {
  padding: 2px 7px;
  border-radius: 999px;
  font-size: 9.5px;
  color: var(--accent);
  background: var(--accent-soft);
}

.run-time {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 10px;
  color: var(--text-3);
}

.run-elapsed {
  flex: 0 0 auto;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
  color: var(--text-2);
}

.run-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  margin-top: 6px;
  font-size: 10px;
  color: var(--text-3);
}

.run-block {
  margin-top: 11px;
}

.run-block h4 {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 0 0 5px;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--text-2);
}

.reply-text {
  font-size: 12px;
  line-height: 1.75;
  color: var(--text);
}

.instruction-text {
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-2);
}

.run-block :deep(.file-cards) {
  margin-top: 4px;
}

.run-block :deep(.file-card) {
  max-width: 100%;
}

.steps {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.step-chip {
  padding: 3px 8px;
  border-radius: 7px;
  font-size: 10px;
  color: var(--text-2);
  background: var(--panel);
}

.sources {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin: 0;
  padding-left: 17px;
  font-size: 10.5px;
  line-height: 1.65;
}

.sources a {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: var(--accent);
  overflow-wrap: anywhere;
}

.checks-block {
  padding: 11px 12px;
  border: 1px solid var(--border);
  border-radius: 10px;
  background: var(--panel-solid);
}

.checks-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px;
}

.checks-head h4 {
  margin: 0;
  font-size: 11px;
  font-weight: 620;
  color: var(--text);
}

.check-summary {
  display: flex;
  gap: 5px;
  flex-wrap: wrap;
}

.check-pill {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  min-width: 42px;
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 9px;
  font-weight: 650;
  letter-spacing: 0.02em;
}

.check-pill.pass {
  color: #62d6a0;
  background: rgba(65, 196, 140, 0.12);
}

.check-pill.warn {
  color: #f1bd69;
  background: rgba(241, 189, 105, 0.12);
}

.check-pill.fail {
  color: #ff9a9a;
  background: rgba(240, 97, 109, 0.12);
}

.check-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin: 10px 0 0;
  padding: 0;
  list-style: none;
}

.check-item {
  display: flex;
  align-items: flex-start;
  gap: 8px;
}

.check-copy {
  min-width: 0;
}

.check-copy strong {
  display: block;
  font-size: 10.5px;
  font-weight: 600;
  color: var(--text);
}

.check-copy p {
  margin: 2px 0 0;
  font-size: 10px;
  line-height: 1.65;
  color: var(--text-3);
  overflow-wrap: anywhere;
}

.not-checked-block {
  margin-top: 10px;
  padding-top: 9px;
  border-top: 1px dashed var(--border);
}

.not-checked-block h5 {
  display: flex;
  align-items: center;
  gap: 5px;
  margin: 0 0 4px;
  font-size: 10px;
  font-weight: 600;
  color: #f1bd69;
}

.not-checked {
  margin: 0;
  padding-left: 17px;
  font-size: 10px;
  line-height: 1.7;
  color: var(--text-3);
}

.checks-note {
  margin: 8px 0 0;
  font-size: 9.5px;
  line-height: 1.6;
  color: var(--text-3);
}

.run-failure {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-top: 11px;
  padding: 10px 11px;
  border-radius: 9px;
  color: #ff9a9a;
  background: rgba(240, 97, 109, 0.10);
}

.run-failure strong {
  display: block;
  font-size: 11px;
  font-weight: 600;
}

.run-failure p {
  margin: 3px 0 0;
  font-size: 10.5px;
  line-height: 1.65;
  color: var(--text-2);
  overflow-wrap: anywhere;
}

.run-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  margin-top: 12px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
}

.export-blocked {
  color: #ffb4b4;
}

html[data-theme="light"] .export-blocked {
  color: #b4232f;
}

.export-hint {
  flex: 1;
  min-width: 180px;
  font-size: 9.5px;
  line-height: 1.6;
  color: var(--text-3);
}

.export-btn,
.back-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 11px;
  border: 1px solid var(--border-strong);
  border-radius: 9px;
  font-size: 11px;
  font-weight: 600;
  color: var(--text);
  background: var(--panel-2);
  text-decoration: none;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}

.export-btn:hover,
.back-btn:hover {
  border-color: var(--accent);
  background: var(--accent-soft);
}

.side-panel .panel-head {
  margin-bottom: 10px;
}

.skill-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}

.skill-title strong {
  font-size: 13px;
  font-weight: 650;
}

.version-badge {
  padding: 2px 6px;
  border-radius: 6px;
  font-size: 9.5px;
  color: var(--accent);
  background: var(--accent-soft);
}

.side-desc {
  margin: 6px 0 0;
  font-size: 11px;
  line-height: 1.7;
  color: var(--text-2);
}

.side-block {
  margin-top: 12px;
}

.side-block h4 {
  margin: 0 0 5px;
  font-size: 10px;
  font-weight: 600;
  color: var(--text-3);
}

.tool-list {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}

.tool-chip {
  padding: 3px 7px;
  border: 1px solid var(--border);
  border-radius: 7px;
  font-size: 9.5px;
  color: var(--text-2);
  background: var(--panel-2);
}

.agent-note {
  display: flex;
  align-items: flex-start;
  gap: 5px;
  margin: 12px 0 0;
  font-size: 10px;
  line-height: 1.65;
  color: var(--text-2);
}

.agent-note svg {
  flex: 0 0 auto;
  margin-top: 2px;
  color: var(--accent);
}

.side-note {
  margin: 10px 0 0;
  font-size: 9.5px;
  line-height: 1.65;
  color: var(--text-3);
}

.side-panel .file-cards {
  margin-top: 4px;
}

.side-panel :deep(.file-card) {
  max-width: 100%;
}

.shared-note {
  padding: 2px 2px 0;
  font-size: 9.5px;
  line-height: 1.7;
  color: var(--text-3);
}

.state-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  margin-top: 34px;
  padding: 42px 22px;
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
  width: 52px;
  height: 52px;
  border-radius: 15px;
  color: var(--accent);
  background: var(--accent-soft);
}

.state-icon.bad {
  color: #ff9a9a;
  background: rgba(240, 97, 109, 0.12);
}

@media (max-width: 960px) {
  .project-page {
    padding: 20px 18px 40px;
  }

  .hero {
    flex-direction: column;
  }

  .hero-skill {
    flex: 0 0 auto;
    min-height: 0;
  }

  .layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .side-col {
    order: 2;
  }
}

@media (max-width: 640px) {
  .project-page {
    padding: 14px 12px 32px;
  }

  .hero-main {
    padding: 16px 14px;
  }

  .panel {
    padding: 15px 14px;
  }

  .contract-grid {
    grid-template-columns: 1fr;
    gap: 13px;
  }

  .run-bar {
    align-items: stretch;
    flex-direction: column;
  }

  .run-bar :deep(.n-button) {
    width: 100%;
  }

  .run-foot {
    align-items: flex-start;
    flex-direction: column;
  }

  .export-btn {
    width: 100%;
    justify-content: center;
  }

  .state-card {
    margin-top: 20px;
    padding: 30px 16px;
  }
}

html[data-theme="light"] .status-pill,
html[data-theme="light"] .run-pill.ok,
html[data-theme="light"] .check-pill.pass,
html[data-theme="light"] .check-box {
  color: #168a57;
}

html[data-theme="light"] .run-pill.bad,
html[data-theme="light"] .check-pill.fail,
html[data-theme="light"] .run-failure {
  color: #b4232f;
}

html[data-theme="light"] .check-pill.warn,
html[data-theme="light"] .not-checked-block h5 {
  color: #a56a0a;
}
</style>

<script setup>
import { computed, ref, watch } from "vue"
import { NAlert, NButton, NInput, NModal, NSelect } from "naive-ui"
import { ChevronDown, ChevronUp, FileText, FolderPlus, Upload, X } from "lucide-vue-next"

import { api } from "@/api/client"
import {
  DEFENSE_DECK_ACCEPTANCE,
  DEFENSE_DECK_ID,
  formatBytes,
  parseAcceptanceLines,
} from "@/utils/projects"

const props = defineProps({
  show: { type: Boolean, default: false },
})
const emit = defineEmits(["update:show", "created"])

const ALLOWED_EXTENSIONS = [".txt", ".md", ".docx"]
const MAX_FILES = 3
const MAX_FILE_BYTES = 10 * 1024 * 1024

const name = ref("")
const goal = ref("")
const acceptanceText = ref("")
const outOfScope = ref("")
const instructions = ref("")
const instructionsOpen = ref(false)
const skillId = ref("")
const providerId = ref("")
const files = ref([])

const skills = ref([])
const providers = ref([])
const optionsLoading = ref(false)
const optionsError = ref("")
const providerWarning = ref("")

const error = ref("")
const busy = ref(false)
const progress = ref("")
const fileInputRef = ref(null)

const selectedSkill = computed(
  () => skills.value.find((item) => item.id === skillId.value) || null,
)
const acceptanceCount = computed(() => parseAcceptanceLines(acceptanceText.value).length)
const canSubmit = computed(
  () => !busy.value && !optionsLoading.value && skills.value.length > 0,
)
const skillOptions = computed(() =>
  skills.value.map((item) => ({
    label: `${item.name} · v${item.version}${item.requires_agent ? " · 需 Agent" : ""}`,
    value: item.id,
  })),
)
const providerOptions = computed(() => [
  { label: "跟随服务端默认模型", value: "" },
  ...providers.value.map((item) => ({
    label: item.available ? `${item.label} · ${item.model}` : `${item.label} · 未配置`,
    value: item.id,
    disabled: !item.available,
  })),
])

function errorText(reason, fallback) {
  return (reason && reason.message) || fallback
}

function resetForm() {
  name.value = ""
  goal.value = ""
  acceptanceText.value = ""
  outOfScope.value = ""
  instructions.value = ""
  instructionsOpen.value = false
  skillId.value = ""
  providerId.value = ""
  files.value = []
  error.value = ""
  progress.value = ""
  busy.value = false
  optionsError.value = ""
  providerWarning.value = ""
}

function applySkillDefaults() {
  if (skillId.value === DEFENSE_DECK_ID && !acceptanceText.value.trim()) {
    acceptanceText.value = DEFENSE_DECK_ACCEPTANCE.join("\n")
  }
}

async function loadOptions() {
  optionsLoading.value = true
  optionsError.value = ""
  providerWarning.value = ""
  const [skillResult, providerResult] = await Promise.allSettled([
    api.listSkills(),
    api.listProviders(),
  ])
  if (skillResult.status === "fulfilled") {
    skills.value = Array.isArray(skillResult.value?.skills) ? skillResult.value.skills : []
    if (!skillId.value || !skills.value.some((item) => item.id === skillId.value)) {
      const preferred = skills.value.find((item) => item.id === DEFENSE_DECK_ID) || skills.value[0]
      skillId.value = preferred ? preferred.id : ""
    }
    applySkillDefaults()
  } else {
    skills.value = []
    skillId.value = ""
    optionsError.value = errorText(skillResult.reason, "技能列表加载失败，请稍后重试")
  }
  if (providerResult.status === "fulfilled") {
    providers.value = Array.isArray(providerResult.value?.providers)
      ? providerResult.value.providers
      : []
  } else {
    providers.value = []
    providerWarning.value = "模型列表加载失败，将使用服务端默认模型。你仍可创建项目。"
  }
  optionsLoading.value = false
}

watch(
  () => props.show,
  async (visible) => {
    if (!visible) return
    resetForm()
    skills.value = []
    providers.value = []
    await loadOptions()
  },
)

function onVisibleChange(value) {
  if (busy.value) return
  emit("update:show", value)
}

function onSkillChange(value) {
  skillId.value = value
  error.value = ""
  applySkillDefaults()
}

function onAcceptanceInput(value) {
  acceptanceText.value = value
  error.value = ""
}

function pickFiles() {
  if (busy.value || files.value.length >= MAX_FILES) return
  fileInputRef.value?.click()
}

function onPickFiles(event) {
  const picked = Array.from(event.target.files || [])
  event.target.value = ""
  if (!picked.length) return
  error.value = ""
  const next = [...files.value]
  for (const file of picked) {
    const lowerName = file.name.toLowerCase()
    if (!ALLOWED_EXTENSIONS.some((extension) => lowerName.endsWith(extension))) {
      error.value = `只支持 .txt / .md / .docx：${file.name}`
      continue
    }
    if (file.size > MAX_FILE_BYTES) {
      error.value = `单个资料不能超过 10MB：${file.name}`
      continue
    }
    if (next.length >= MAX_FILES) {
      error.value = `最多选择 ${MAX_FILES} 个资料`
      break
    }
    if (
      next.some(
        (item) =>
          item.file.name === file.name &&
          item.file.size === file.size &&
          item.file.lastModified === file.lastModified,
      )
    ) {
      continue
    }
    next.push({
      key: `${file.name}-${file.size}-${file.lastModified}-${next.length}`,
      file,
    })
  }
  files.value = next
}

function removeFile(key) {
  files.value = files.value.filter((item) => item.key !== key)
  error.value = ""
}

function validate() {
  const cleanName = name.value.trim()
  const cleanGoal = goal.value.trim()
  const acceptance = parseAcceptanceLines(acceptanceText.value)
  if (!cleanName) return "请填写项目名称"
  if (cleanName.length > 60) return "项目名称不能超过 60 个字"
  if (!cleanGoal) return "请用一句话写清这个项目要解决的具体问题"
  if (cleanGoal.length > 200) return "一句话问题不能超过 200 个字"
  if (!acceptance.length) return "请至少填写 1 条验收标准（每行一条）"
  if (acceptance.length > 5) return "验收标准最多 5 条"
  if (acceptance.some((item) => item.length > 120)) return "每条验收标准不能超过 120 个字"
  if (outOfScope.value.trim().length > 500) return "排除项不能超过 500 个字"
  if (instructions.value.trim().length > 1000) return "项目指令不能超过 1000 个字"
  if (!selectedSkill.value) return "请选择一个 Skill"
  return ""
}

async function submit() {
  if (busy.value || optionsLoading.value) return
  error.value = validate()
  if (error.value) return
  const skill = selectedSkill.value
  if (!skill) return
  busy.value = true
  progress.value = ""
  try {
    const materialIds = []
    for (let index = 0; index < files.value.length; index += 1) {
      progress.value = `正在上传资料 ${index + 1}/${files.value.length}…`
      const meta = await api.uploadFile(files.value[index].file)
      materialIds.push(meta.id)
    }
    progress.value = "正在创建项目…"
    const created = await api.createProject({
      name: name.value.trim(),
      goal: goal.value.trim(),
      acceptance: parseAcceptanceLines(acceptanceText.value),
      out_of_scope: outOfScope.value.trim(),
      instructions: instructions.value.trim(),
      skill_id: skill.id,
      skill_version: skill.version || null,
      material_ids: materialIds,
      default_provider: providerId.value || null,
    })
    emit("created", created)
    emit("update:show", false)
  } catch (reason) {
    error.value = errorText(reason, "创建项目失败，请稍后重试")
  } finally {
    busy.value = false
    progress.value = ""
  }
}
</script>

<template>
  <n-modal
    :show="show"
    preset="card"
    title="新建项目"
    :style="{ width: 'min(840px, 95vw)' }"
    :closable="!busy"
    :mask-closable="!busy"
    @update:show="onVisibleChange"
  >
    <div class="project-form">
      <p class="lead">
        一个项目只解决一个具体问题：写清问题、验收标准与不做什么，再绑定一个 Skill 和少量资料。
      </p>

      <n-alert v-if="optionsError" type="error" :bordered="false" class="options-alert">
        <div class="alert-line">
          <span>{{ optionsError }}</span>
          <button type="button" class="text-btn" :disabled="optionsLoading" @click="loadOptions">重试</button>
        </div>
      </n-alert>
      <n-alert v-else-if="providerWarning" type="warning" :bordered="false" class="options-alert">
        {{ providerWarning }}
      </n-alert>
      <n-alert v-if="error" type="error" :bordered="false" class="form-error">
        {{ error }}
      </n-alert>

      <div class="form-scroll">
        <div class="field-row two">
          <div class="field">
            <label for="project-name">项目名称 <span class="required">*</span></label>
            <n-input
              id="project-name"
              v-model:value="name"
              :maxlength="60"
              show-count
              :disabled="busy"
              placeholder="例如：MachineFX 答辩准备"
            />
          </div>
          <div class="field">
            <label for="project-skill">绑定 Skill <span class="required">*</span></label>
            <n-select
              id="project-skill"
              :value="skillId"
              :options="skillOptions"
              :loading="optionsLoading"
              :disabled="busy || optionsLoading || !skills.length"
              placeholder="选择任务配方"
              @update:value="onSkillChange"
            />
            <p v-if="selectedSkill" class="hint">
              {{ selectedSkill.description }}
              <template v-if="selectedSkill.requires_agent"> · 需要 Agent 模式（本项目运行时会自动使用 Agent）</template>
            </p>
            <p v-else-if="!optionsLoading && !optionsError" class="hint">当前没有可用 Skill。</p>
          </div>
        </div>

        <div class="field">
          <label for="project-goal">一句话问题 goal <span class="required">*</span></label>
          <n-input
            id="project-goal"
            v-model:value="goal"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 4 }"
            :maxlength="200"
            show-count
            :disabled="busy"
            placeholder="例如：把 MachineFX 答辩材料整理成 10 页 PPT、逐页讲稿与预判问答"
          />
          <p class="hint">这个项目只解决这一件事；改问题请新建项目。</p>
        </div>

        <div class="field">
          <label for="project-acceptance">验收标准 <span class="required">*</span></label>
          <n-input
            id="project-acceptance"
            :value="acceptanceText"
            type="textarea"
            :autosize="{ minRows: 4, maxRows: 8 }"
            :disabled="busy"
            placeholder="每行一条可检查的完成标准（1–5 条）"
            @update:value="onAcceptanceInput"
          />
          <p class="hint">
            {{ acceptanceCount }} 条 · 每行一条，1–5 条，每条不超过 120 字
            <template v-if="selectedSkill?.id === DEFENSE_DECK_ID"> · 已按 defense-deck 预填建议，可直接修改</template>
          </p>
        </div>

        <div class="field-row two">
          <div class="field">
            <label for="project-out-of-scope">不做什么（排除项）</label>
            <n-input
              id="project-out-of-scope"
              v-model:value="outOfScope"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 4 }"
              :maxlength="500"
              show-count
              :disabled="busy"
              placeholder="可选。例如：不编造测试数据、不写与答辩无关的内容"
            />
          </div>
          <div class="field">
            <label for="project-provider">默认模型</label>
            <n-select
              id="project-provider"
              v-model:value="providerId"
              :options="providerOptions"
              :disabled="busy"
              placeholder="跟随服务端默认模型"
            />
            <p class="hint">未配置 Key 的云端供应商不可选；本地 Ollama 无需 Key；只是默认值，不会强绑定。</p>
          </div>
        </div>

        <div class="field">
          <button type="button" class="collapse-btn" :disabled="busy" @click="instructionsOpen = !instructionsOpen">
            <component :is="instructionsOpen ? ChevronUp : ChevronDown" :size="14" />
            项目指令（可选）
          </button>
          <div v-if="instructionsOpen" class="collapse-body">
            <n-input
              v-model:value="instructions"
              type="textarea"
              :autosize="{ minRows: 2, maxRows: 4 }"
              :maxlength="1000"
              show-count
              :disabled="busy"
              placeholder="给模型的固定项目指令：角色、格式、禁忌等（可选）"
            />
          </div>
        </div>

        <div class="field">
          <label>项目资料 <span class="hint-inline">可选 · 最多 3 个 .txt / .md / .docx · 单个 ≤10MB</span></label>
          <input
            ref="fileInputRef"
            class="file-input"
            type="file"
            accept=".txt,.md,.docx"
            multiple
            @change="onPickFiles"
          />
          <div class="upload-row">
            <button
              type="button"
              class="upload-btn"
              :disabled="busy || files.length >= MAX_FILES"
              @click="pickFiles"
            >
              <Upload :size="14" />
              选择资料
            </button>
            <span class="count-hint">{{ files.length }}/{{ MAX_FILES }}</span>
          </div>
          <ul v-if="files.length" class="file-list">
            <li v-for="item in files" :key="item.key">
              <FileText :size="14" class="file-type-icon" />
              <span class="file-name">{{ item.file.name }}</span>
              <span class="file-size">{{ formatBytes(item.file.size) }}</span>
              <button
                type="button"
                class="file-remove"
                :disabled="busy"
                aria-label="移除资料"
                @click="removeFile(item.key)"
              >
                <X :size="13" />
              </button>
            </li>
          </ul>
          <p class="hint">资料只在本项目运行时作为参考上下文注入，不写入聊天历史；本轮创建后不能追加或删除资料。</p>
        </div>
      </div>
    </div>

    <template #footer>
      <div class="footer">
        <span class="footer-hint">{{ progress || "先上传资料，再创建项目" }}</span>
        <div class="footer-actions">
          <n-button :disabled="busy" @click="onVisibleChange(false)">取消</n-button>
          <n-button type="primary" :loading="busy" :disabled="!canSubmit" @click="submit">
            <template #icon><FolderPlus :size="15" /></template>
            创建项目
          </n-button>
        </div>
      </div>
    </template>
  </n-modal>
</template>

<style scoped>
.project-form {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-height: 0;
}

.lead {
  margin: 0;
  font-size: 12px;
  line-height: 1.7;
  color: var(--text-2);
}

.options-alert,
.form-error {
  margin: 0;
}

.alert-line {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.text-btn {
  padding: 0;
  flex: 0 0 auto;
  font-size: 12px;
  color: var(--accent);
  text-decoration: underline;
}

.text-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.form-scroll {
  display: flex;
  flex-direction: column;
  gap: 12px;
  max-height: min(68vh, 680px);
  overflow-y: auto;
  padding: 2px 4px 4px 2px;
}

.field-row {
  display: grid;
  gap: 14px;
}

.field-row.two {
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
}

.field {
  display: flex;
  flex-direction: column;
  gap: 5px;
  min-width: 0;
}

.field > label {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 6px;
  font-size: 12px;
  font-weight: 620;
  color: var(--text);
}

.required {
  color: #ff8a8a;
}

.hint-inline {
  font-size: 10.5px;
  font-weight: 400;
  color: var(--text-3);
}

.hint {
  margin: 0;
  font-size: 10.5px;
  line-height: 1.6;
  color: var(--text-3);
}

.field :deep(.n-input),
.field :deep(.n-select) {
  width: 100%;
}

.collapse-btn {
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  gap: 5px;
  padding: 2px 0;
  font-size: 12px;
  font-weight: 600;
  color: var(--text-2);
}

.collapse-btn:hover {
  color: var(--text);
}

.collapse-body {
  margin-top: 4px;
}

.file-input {
  display: none;
}

.upload-row {
  display: flex;
  align-items: center;
  gap: 8px;
}

.upload-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  height: 32px;
  padding: 0 12px;
  border: 1px dashed var(--border-strong);
  border-radius: 9px;
  font-size: 11.5px;
  color: var(--text-2);
  background: var(--panel-2);
  transition: border-color 0.15s ease, color 0.15s ease;
}

.upload-btn:hover:not(:disabled) {
  border-color: var(--accent);
  color: var(--text);
}

.upload-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.count-hint {
  font-size: 10.5px;
  color: var(--text-3);
}

.file-list {
  display: flex;
  flex-direction: column;
  gap: 5px;
  margin: 0;
  padding: 0;
  list-style: none;
}

.file-list li {
  display: flex;
  align-items: center;
  gap: 7px;
  min-height: 30px;
  padding: 4px 8px;
  border: 1px solid var(--border);
  border-radius: 8px;
  background: var(--panel-2);
  font-size: 11px;
}

.file-type-icon {
  flex: 0 0 auto;
  color: var(--accent);
}

.file-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.file-size {
  flex: 0 0 auto;
  font-size: 10px;
  color: var(--text-3);
}

.file-remove {
  display: grid;
  place-items: center;
  flex: 0 0 auto;
  width: 22px;
  height: 22px;
  border-radius: 6px;
  color: var(--text-3);
}

.file-remove:hover:not(:disabled) {
  color: var(--text);
  background: rgba(255, 255, 255, 0.06);
}

.footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}

.footer-hint {
  font-size: 10.5px;
  color: var(--text-3);
}

.footer-actions {
  display: flex;
  gap: 8px;
  margin-left: auto;
}

@media (max-width: 640px) {
  .field-row.two {
    grid-template-columns: 1fr;
  }

  .form-scroll {
    max-height: 60vh;
  }
}
</style>

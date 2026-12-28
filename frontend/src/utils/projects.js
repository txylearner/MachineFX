/** 项目页面共用的展示辅助：时间/耗时/字节、Skill 默认验收、工具名与安全链接。 */

export const DEFENSE_DECK_ID = 'defense-deck'

export const DEFAULT_RUN_INSTRUCTION = '请按当前 Skill 与项目资料完成本次交付。'

export const DEFENSE_DECK_ACCEPTANCE = [
  '8–12 页答辩 PPT，覆盖问题与目标、方案与架构、验证证据、已知限制、下一步',
  '逐页讲稿与 5 个评委可能追问的问题',
  '不编造数据；缺数据时标注“待补充”',
  'PPT 与讲稿均可下载、可打开，结构符合 Skill 约定',
]

export const TOOL_LABELS = {
  search_web: '联网搜索',
  create_docx: 'Word 文档',
  create_pptx: 'PPT 演示文稿',
  create_pdf: 'PDF 文档',
  create_xlsx: 'Excel 表格',
}

function pad(value) {
  return String(value).padStart(2, '0')
}

/** 本地时区的绝对时间；无法解析时返回空串。 */
export function formatDateTime(value) {
  if (!value) return ''
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return ''
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`
}

export function formatElapsed(ms) {
  const value = Number(ms)
  if (!Number.isFinite(value) || value <= 0) return '—'
  if (value < 1000) return `${Math.round(value)} ms`
  return `${(value / 1000).toFixed(1)} s`
}

export function formatBytes(size) {
  const bytes = Number(size) || 0
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function parseAcceptanceLines(text) {
  return String(text || '')
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
}

export function toolLabel(name) {
  return TOOL_LABELS[name] || name
}

/** 只允许 http(s) 来源链接，避免把异常协议渲染成可点击链接。 */
export function safeHttpUrl(value) {
  try {
    const url = new URL(String(value || ''))
    if (url.protocol === 'http:' || url.protocol === 'https:') return url.href
  } catch {
    /* 非法 URL 不渲染链接 */
  }
  return ''
}

export function checkTone(status) {
  if (status === 'PASS') return 'pass'
  if (status === 'WARN') return 'warn'
  if (status === 'FAIL') return 'fail'
  return 'neutral'
}

export function runStatusLabel(status) {
  if (status === 'succeeded') return '运行成功'
  if (status === 'failed') return '运行失败'
  return status || '未知'
}

export function checkReportSummary(checks) {
  if (!checks) return { pass: 0, warn: 0, fail: 0 }
  if (checks.summary) {
    return {
      pass: Number(checks.summary.pass) || 0,
      warn: Number(checks.summary.warn) || 0,
      fail: Number(checks.summary.fail) || 0,
    }
  }
  const items = Array.isArray(checks.items) ? checks.items : []
  return {
    pass: items.filter((item) => item.status === 'PASS').length,
    warn: items.filter((item) => item.status === 'WARN').length,
    fail: items.filter((item) => item.status === 'FAIL').length,
  }
}

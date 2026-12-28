/**
 * 后端接口封装：统一 base、统一错误、统一 JSON。
 *
 * 开发期由 Vite 把 /api 代理到 http://127.0.0.1:8000（见 vite.config.js）；
 * 生产期由 FastAPI 同一端口托管前端与 /api 接口，两边地址完全一致。
 * 地址来自 VITE_API_BASE，默认 /api；用 ?? 而不是 ||，空字符串同样是合法值。
 */

export const BASE = import.meta.env.VITE_API_BASE ?? '/api'

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function readError(response) {
  try {
    const data = await response.json()
    if (data && typeof data.detail === 'string' && data.detail) return data.detail
    if (data && typeof data.msg === 'string' && data.msg) return data.msg
  } catch {
    /* 不是 JSON，继续读文本 */
  }
  try {
    const text = await response.text()
    if (text) return text.slice(0, 200)
  } catch {
    /* 忽略读取失败 */
  }
  return `HTTP ${response.status}`
}

export async function request(path, options = {}) {
  const response = await fetch(`${BASE}${path}`, {
    ...options,
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
  })
  if (!response.ok) throw new ApiError(await readError(response), response.status)
  if (response.status === 204) return null
  return response.json()
}

const encode = (value) => encodeURIComponent(value)

/** GET /api/projects/{id}/export?run_id=...：给 <a href> 直接下载 zip 交付包。 */
export function projectExportUrl(projectId, runId) {
  const query = runId ? `?run_id=${encodeURIComponent(runId)}` : ''
  return `${BASE}/projects/${encodeURIComponent(projectId)}/export${query}`
}

export const api = {
  health: () => request('/health'),

  /** GET /api/sessions -> { sessions: [id, ...] } */
  listSessions: () => request('/sessions'),

  /** GET /api/sessions/overview -> { sessions: [{ id, title, message_count, updated_at }] } */
  overview: () => request('/sessions/overview'),

  /** GET /api/sessions/{id}/messages(?keyword=) */
  listMessages: (sessionId, keyword) => {
    const query = keyword ? `?keyword=${encode(keyword)}` : ''
    return request(`/sessions/${encode(sessionId)}/messages${query}`)
  },

  /** GET /api/providers -> 可选模型供应商、默认供应商与可用状态（不含任何密钥） */
  listProviders: () => request('/providers'),

  /** 项目工作台：Skill 目录、项目列表/创建/详情、运行与导出。 */
  listSkills: () => request('/skills'),
  listProjects: () => request('/projects'),
  createProject: (payload) =>
    request('/projects', { method: 'POST', body: JSON.stringify(payload) }),
  getProject: (projectId) => request(`/projects/${encode(projectId)}`),
  runProject: (projectId, message) =>
    request(`/projects/${encode(projectId)}/run`, {
      method: 'POST',
      body: JSON.stringify({ message: message || null }),
    }),

  /** POST /api/files：multipart 上传附件（txt / md / docx） */
  uploadFile: async (file) => {
    const form = new FormData()
    form.append('file', file)
    const response = await fetch(`${BASE}/files`, { method: 'POST', body: form })
    if (!response.ok) throw new ApiError(await readError(response), response.status)
    return response.json()
  },

  /** PUT /api/providers/{id}/key：写入服务端；响应与页面都不会回显 Key */
  saveProviderKey: (providerId, apiKey, adminToken) =>
    request(`/providers/${encode(providerId)}/key`, {
      method: 'PUT',
      headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
      body: JSON.stringify({ api_key: apiKey }),
    }),

  /** DELETE /api/providers/{id}/key：清除界面保存的 Key，回退到环境变量 */
  clearProviderKey: (providerId, adminToken) =>
    request(`/providers/${encode(providerId)}/key`, {
      method: 'DELETE',
      headers: adminToken ? { 'X-Admin-Token': adminToken } : {},
    }),

  /** DELETE /api/sessions/{id}：不存在也当成功 */
  async deleteSession(sessionId) {
    const response = await fetch(`${BASE}/sessions/${encode(sessionId)}`, { method: 'DELETE' })
    if (!response.ok && response.status !== 404) {
      throw new ApiError(await readError(response), response.status)
    }
  },

  chat: ({ sessionId, message, provider, attachmentIds, signal } = {}) =>
    request('/chat', {
      method: 'POST',
      body: JSON.stringify({
        session_id: sessionId,
        message,
        ...(provider ? { provider } : {}),
        ...(attachmentIds?.length ? { attachment_ids: attachmentIds } : {}),
      }),
      signal,
    }),

  /** Agent：返回 { reply, steps, sources }；provider 选模型，signal 用于「停止」 */
  agent: ({ sessionId, message, provider, attachmentIds, signal } = {}) =>
    request('/agent', {
      method: 'POST',
      body: JSON.stringify({
        session_id: sessionId,
        message,
        ...(provider ? { provider } : {}),
        ...(attachmentIds?.length ? { attachment_ids: attachmentIds } : {}),
      }),
      signal,
    }),
}

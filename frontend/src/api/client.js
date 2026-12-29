/**
 * 后端接口封装：统一 base、统一错误、统一 JSON 与登录态处理。
 *
 * - 登录态保存在 HttpOnly Cookie（JS 读不到会话令牌）；
 * - 写请求自动附带登录响应 / /auth/me 返回的 X-CSRF-Token；
 * - 401 时（登录/me/status 除外）通知上层清理登录态并回到登录页；
 * - 开发期由 Vite 把 /api 代理到 127.0.0.1:8000；生产期前后端同源。
 */

export const BASE = import.meta.env.VITE_API_BASE ?? '/api'

const SAFE_METHODS = new Set(['GET', 'HEAD', 'OPTIONS'])
const AUTH_SILENT_PATHS = ['/auth/login', '/auth/me', '/auth/status']

export class ApiError extends Error {
  constructor(message, status = 0) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

let csrfToken = ''
let unauthorizedHandler = null

/** 由登录成功或 /auth/me 写入；只保存在内存里，不写 localStorage/sessionStorage。 */
export function setCsrfToken(token) {
  csrfToken = token || ''
}

/** 注册 401 的统一处理（由 main.js 绑定到 auth store 与 router）。 */
export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = typeof handler === 'function' ? handler : null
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

function hasHeader(headers, name) {
  return Object.keys(headers).some((key) => key.toLowerCase() === name.toLowerCase())
}

/**
 * 带鉴权与 CSRF 的 fetch：供 JSON、multipart 上传、流式响应共用。
 * 返回原始 Response，由调用方决定解析方式；401 统一交给上层跳转登录页。
 */
export async function rawRequest(path, options = {}) {
  const method = (options.method || 'GET').toUpperCase()
  const headers = { ...(options.headers || {}) }
  const isForm = typeof FormData !== 'undefined' && options.body instanceof FormData
  if (options.body && !isForm && !hasHeader(headers, 'Content-Type')) {
    headers['Content-Type'] = 'application/json'
  }
  if (!SAFE_METHODS.has(method) && csrfToken) {
    headers['X-CSRF-Token'] = csrfToken
  }
  const response = await fetch(`${BASE}${path}`, {
    ...options,
    method,
    headers,
    credentials: 'same-origin',
  })
  if (
    response.status === 401 &&
    unauthorizedHandler &&
    !AUTH_SILENT_PATHS.some((prefix) => path.startsWith(prefix))
  ) {
    unauthorizedHandler()
  }
  return response
}

export async function request(path, options = {}) {
  const response = await rawRequest(path, options)
  if (!response.ok) throw new ApiError(await readError(response), response.status)
  if (response.status === 204) return null
  return response.json()
}

const encode = (value) => encodeURIComponent(value)

/** GET /api/projects/{id}/export?run_id=...：给 <a href> 直接下载 zip 交付包。 */
export function projectExportUrl(projectId, runId) {
  const query = runId ? `?run_id=${encode(runId)}` : ''
  return `${BASE}/projects/${encode(projectId)}/export${query}`
}

export const api = {
  health: () => request('/health'),

  // ---- 单账号登录门禁 ----
  authStatus: () => request('/auth/status'),
  login: (username, password) =>
    request('/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  me: () => request('/auth/me'),
  logout: () => request('/auth/logout', { method: 'POST' }),
  changePassword: (currentPassword, newPassword) =>
    request('/auth/change-password', {
      method: 'POST',
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    }),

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
    const response = await rawRequest('/files', { method: 'POST', body: form })
    if (!response.ok) throw new ApiError(await readError(response), response.status)
    return response.json()
  },

  /** PUT /api/providers/{id}/key：需登录 + CSRF；响应与页面都不会回显 Key */
  saveProviderKey: (providerId, apiKey) =>
    request(`/providers/${encode(providerId)}/key`, {
      method: 'PUT',
      body: JSON.stringify({ api_key: apiKey }),
    }),

  /** DELETE /api/providers/{id}/key：需登录 + CSRF；回退到环境变量 */
  clearProviderKey: (providerId) =>
    request(`/providers/${encode(providerId)}/key`, { method: 'DELETE' }),

  /** DELETE /api/sessions/{id}：不存在也当成功 */
  async deleteSession(sessionId) {
    const response = await rawRequest(`/sessions/${encode(sessionId)}`, { method: 'DELETE' })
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

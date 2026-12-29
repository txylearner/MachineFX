/**
 * 单账号登录态：只保存当前用户名与 CSRF 令牌，不保存密码或会话令牌。
 *
 * 会话令牌在 HttpOnly Cookie 中，前端刷新后通过 GET /auth/me 恢复；
 * CSRF 令牌保存在内存中，退出、401 或改密后立即清空。
 */

import { computed, ref } from 'vue'
import { defineStore } from 'pinia'

import { api, setCsrfToken } from '@/api/client'

export const useAuthStore = defineStore('auth', () => {
  const username = ref('')
  const csrfToken = ref('')
  const checked = ref(false)
  const initialized = ref(null)
  const statusError = ref('')

  const isAuthenticated = computed(() => Boolean(username.value))
  const checking = computed(() => !checked.value)

  function applySession(data) {
    username.value = data?.username || ''
    csrfToken.value = data?.csrf_token || ''
    setCsrfToken(csrfToken.value)
    checked.value = true
  }

  /** 清空本地登录态；checked=true 避免路由守卫再次自动探测 /auth/me。 */
  function clear() {
    username.value = ''
    csrfToken.value = ''
    setCsrfToken('')
    checked.value = true
  }

  /**
   * 首次进入或刷新后恢复登录态；网络错误不抛给路由，交由登录页展示。
   * @returns {Promise<boolean>} 是否已登录
   */
  async function ensureSession() {
    if (username.value) return true
    if (checked.value) return false
    try {
      const data = await api.me()
      applySession(data)
      return true
    } catch {
      clear()
      return false
    }
  }

  async function fetchStatus() {
    try {
      const data = await api.authStatus()
      initialized.value = Boolean(data.initialized)
      statusError.value = ''
      return initialized.value
    } catch (reason) {
      statusError.value = reason?.message || '无法连接服务，请检查网络或稍后重试'
      return null
    }
  }

  async function login(name, password) {
    const data = await api.login(name, password)
    applySession(data)
    return data
  }

  async function logout() {
    try {
      await api.logout()
    } catch {
      // 会话已过期或服务不可达时，本地仍应退出并回到登录页。
    } finally {
      clear()
    }
  }

  /**
   * 修改成功后服务端已撤销全部会话并清 Cookie；调用方随后清空本地状态、
   * 跳转登录页并用新密码重新登录（不在请求返回前清空，避免弹窗提前卸载）。
   */
  async function changePassword(currentPassword, newPassword) {
    await api.changePassword(currentPassword, newPassword)
  }

  return {
    username,
    csrfToken,
    checked,
    initialized,
    statusError,
    isAuthenticated,
    checking,
    ensureSession,
    fetchStatus,
    login,
    logout,
    changePassword,
    clear,
  }
})

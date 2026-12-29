import './assets/main.css'

import { createApp } from 'vue'
import { createPinia } from 'pinia'

import App from './App.vue'
import router from './router'
import { setUnauthorizedHandler } from './api/client'
import { useAuthStore } from './stores/auth'
import { safeInternalPath } from './utils/url'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia).use(router)

const auth = useAuthStore(pinia)

// 任何受保护接口返回 401（会话过期/被撤销）时：清空本地登录态并回登录页。
// /auth/login、/auth/me、/auth/status 在 client.js 中已排除，避免登录失败时误跳转。
setUnauthorizedHandler(() => {
  auth.clear()
  const current = router.currentRoute.value
  if (current.name === 'login') return
  const redirect = safeInternalPath(current.fullPath)
  router.replace({
    name: 'login',
    query: redirect && redirect !== '/' && redirect !== '/login' ? { redirect } : {},
  })
})

app.mount('#app')

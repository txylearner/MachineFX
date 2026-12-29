/** 路由表：URL 到组件的映射；视图全部懒加载，首屏只下载当前页。 */

import { createRouter, createWebHistory } from 'vue-router'

import { useAuthStore } from '@/stores/auth'
import { safeInternalPath } from '@/utils/url'

/** 登录后的跳转目标：只接受站内路径，且不能回到登录页本身。 */
function loginRedirect(value) {
  const target = safeInternalPath(typeof value === 'string' ? value : '')
  return target && target !== '/login' ? target : ''
}

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    { path: '/', redirect: '/chat' },
    {
      path: '/login',
      name: 'login',
      component: () => import('@/views/LoginView.vue'),
      meta: { title: '登录' },
    },
    {
      path: '/chat/:sessionId?',
      name: 'chat',
      component: () => import('@/views/ChatView.vue'),
      meta: { title: '聊天' },
    },
    {
      // 作业允许 /sessions 或 /about：/sessions 同时是后端接口路径，
      // 生产环境由同一个 8000 端口托管前端，直接访问会被 API 抢走，所以用 /about。
      path: '/about',
      name: 'about',
      component: () => import('@/views/SessionsView.vue'),
      meta: { title: '会话' },
    },
    {
      path: '/projects',
      name: 'projects',
      component: () => import('@/views/ProjectsView.vue'),
      meta: { title: '项目' },
    },
    {
      path: '/projects/:id',
      name: 'project-detail',
      component: () => import('@/views/ProjectDetailView.vue'),
      meta: { title: '项目详情' },
    },
    {
      path: '/:pathMatch(.*)*',
      name: 'not-found',
      component: () => import('@/views/NotFoundView.vue'),
    },
  ],
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()

  if (to.name === 'login') {
    // 已登录用户访问 /login 时直接回到站内目标（默认聊天页）。
    if (!auth.checked) {
      if (await auth.ensureSession()) return loginRedirect(to.query.redirect) || '/chat'
    } else if (auth.isAuthenticated) {
      return loginRedirect(to.query.redirect) || '/chat'
    }
    return true
  }

  if (await auth.ensureSession()) return true
  const target = loginRedirect(to.fullPath)
  return target && target !== '/' ? { name: 'login', query: { redirect: target } } : { name: 'login' }
})

router.afterEach((to) => {
  document.title = to.meta.title ? `${to.meta.title} · MachineFX` : 'MachineFX · 多模型 Agent'
})

export default router

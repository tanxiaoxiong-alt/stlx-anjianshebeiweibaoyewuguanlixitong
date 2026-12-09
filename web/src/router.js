import { createRouter, createWebHistory } from 'vue-router'
import http from './api'
import MainLayout from './layout/MainLayout.vue'

const routes = [
  { path: '/login', component: () => import('./views/Login.vue') },
  {
    path: '/',
    component: MainLayout,
    children: [
      { path: '', redirect: '/module/todo' },
      { path: 'module/:key', component: () => import('./views/NavPage.vue') },
      { path: 'settings', component: () => import('./views/SettingsPage.vue') },
      { path: 'logs', component: () => import('./views/LogsPage.vue') }
    ]
  }
]

const router = createRouter({ history: createWebHistory(), routes })

router.beforeEach(async (to) => {
  if (to.path === '/login') return true
  try {
    const me = await http.get('/auth/me')
    if (!me.authed) return '/login'
    // 访客只读：系统设置属于写操作入口，直接拦回首页
    if (me.readonly && to.path === '/settings') return '/module/todo'
  } catch {
    return '/login'
  }
  return true
})

export default router

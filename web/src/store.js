import { reactive } from 'vue'
import http from './api'

export const store = reactive({
  nav: [],
  modules: {},
  config: {},
  dark: false,
  loaded: false,
  configLoaded: false
})

export async function loadNav() {
  if (store.loaded) return
  const data = await http.get('/nav')
  store.nav = data.nav
  store.modules = data.modules
  store.loaded = true
}

export async function loadConfig(force = false) {
  if (store.configLoaded && !force) return store.config
  try {
    store.config = await http.get('/config')
    store.configLoaded = true
  } catch { /* 未登录时忽略 */ }
  return store.config
}

/** 主题：light / dark / system，改完立刻作用到 <html> 上 */
export function applyTheme(theme) {
  const dark = theme === 'dark' || (theme === 'system'
    && window.matchMedia('(prefers-color-scheme: dark)').matches)
  store.dark = dark
  document.documentElement.classList.toggle('dark', dark)
}

export function navPath(key) {
  if (key === 'logs') return '/logs'
  if (key === 'settings') return '/settings'
  return `/module/${key}`
}

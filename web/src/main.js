import { createApp } from 'vue'
import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import 'ag-grid-community/styles/ag-grid.css'
import 'ag-grid-community/styles/ag-theme-quartz.css'
import './styles.css'

import App from './App.vue'
import router from './router'

// 右键菜单：输入框/文本域保留浏览器原生菜单（复制/粘贴/全选），
// 其余区域（列表、表格等）阻止原生菜单，避免与自定义右键菜单同时弹出。
document.addEventListener('contextmenu', (e) => {
  const el = e.target
  const tag = el && el.tagName ? el.tagName.toLowerCase() : ''
  const editable = tag === 'input' || tag === 'textarea' ||
    (el && el.isContentEditable)
  if (!editable) e.preventDefault()
}, true)

const app = createApp(App)
for (const [key, comp] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, comp)
}
app.use(ElementPlus, { locale: zhCn })
app.use(router)
app.mount('#app')

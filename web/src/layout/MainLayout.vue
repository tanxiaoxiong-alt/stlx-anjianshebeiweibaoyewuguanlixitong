<template>
  <el-container class="shell">
    <el-aside width="216px" class="aside">
      <div class="brand">
        <img class="brand-logo" src="/logo.png" alt="Logo" />
        <div class="brand-text">
          <div class="brand-name">安检维保</div>
          <div class="brand-sub">业务管理系统</div>
        </div>
      </div>

      <el-scrollbar class="nav-scroll">
        <el-menu :default-active="active" router class="menu">
          <el-menu-item v-for="item in store.nav" :key="item.key" :index="navPath(item.key)">
            <el-icon><component :is="item.icon || 'Menu'" /></el-icon>
            <span>{{ item.title }}</span>
          </el-menu-item>
        </el-menu>
      </el-scrollbar>

      <div class="aside-foot">
        <el-dropdown trigger="click" placement="top-start" @command="onCommand">
          <div class="user-chip">
            <div class="avatar"><el-icon :size="15"><UserFilled /></el-icon></div>
            <div class="user-meta">
              <div class="user-name">{{ readonly ? '访客' : '本机使用人' }}</div>
              <div class="user-sub">{{ readonly ? '只读权限' : '已登录' }}</div>
            </div>
            <el-icon class="chev" :size="12"><ArrowUp /></el-icon>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item v-if="!readonly" command="settings">系统设置</el-dropdown-item>
              <el-dropdown-item command="logout" divided>退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </div>
    </el-aside>

    <el-container class="body">
      <el-header height="58px" class="topbar">
        <el-input v-model="searchText" class="search"
                  placeholder="搜索合同 / 客户 / 设备 / 人员 / 异常 / 任务 / 报销 / 物流"
                  clearable @keyup.enter="doSearch">
          <template #prefix><el-icon><Search /></el-icon></template>
        </el-input>
        <div class="grow" />
        <div class="clock"><el-icon><Clock /></el-icon><span>{{ clock }}</span></div>
      </el-header>

      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>

  <el-dialog v-model="searchVisible" title="全局搜索结果" width="720px">
    <el-empty v-if="!Object.keys(searchResult).length" description="无匹配结果" />
    <div v-for="(items, group) in searchResult" :key="group" class="search-group">
      <div class="search-title">{{ group }}</div>
      <div v-for="(line, i) in items.slice(0, 20)" :key="i" class="search-line">{{ line }}</div>
    </div>
  </el-dialog>
</template>

<script setup>
import { onMounted, onBeforeUnmount, ref, computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox, ElNotification } from 'element-plus'
import { Search, UserFilled, ArrowUp, Clock } from '@element-plus/icons-vue'
import http from '../api'
import { applyTheme, loadConfig, loadNav, store, navPath } from '../store'

const route = useRoute()
const router = useRouter()
const searchText = ref('')
const searchVisible = ref(false)
const searchResult = ref({})
const clock = ref('')
let timer = null

const active = computed(() => route.path)
const readonly = computed(() => store.config.readonly === true)

const reminded = new Set(JSON.parse(localStorage.getItem('vms_reminded') || '[]'))
let remindTimer = null

function escapeHtml(s) {
  return String(s).replace(/[&<>"]/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]))
}

function beep() {
  try {
    const Ctx = window.AudioContext || window.webkitAudioContext
    const ctx = new Ctx()
    const osc = ctx.createOscillator()
    const gain = ctx.createGain()
    osc.connect(gain)
    gain.connect(ctx.destination)
    osc.frequency.value = 880
    gain.gain.value = 0.05
    osc.start()
    setTimeout(() => { osc.stop(); ctx.close() }, 200)
  } catch { /* 浏览器限制时静默 */ }
}

async function pollReminders() {
  if (store.config.alarm === false) return
  let list = []
  try { list = await http.get('/reminders') } catch { return }
  const today = new Date().toISOString().slice(0, 10)
  const fresh = (list || []).filter(r => !reminded.has(`${today}|${r.key}`))
  if (!fresh.length) return
  fresh.slice(0, 8).forEach((r) => {
    reminded.add(`${today}|${r.key}`)
    ElNotification({
      title: r.title,
      dangerouslyUseHTMLString: true,
      message: `<div style="white-space:pre-line;font-size:12px;line-height:19px">`
        + `${escapeHtml(r.content)}</div>`,
      type: 'warning',
      duration: 0,
      position: 'bottom-right'
    })
  })
  localStorage.setItem('vms_reminded', JSON.stringify([...reminded].slice(-400)))
  beep()
}

onMounted(async () => {
  await loadNav()
  try {
    const me = await http.get('/auth/me')
    if (!me.authed) { router.replace('/login'); return }
  } catch { router.replace('/login'); return }
  const conf = await loadConfig()
  applyTheme(conf.theme)
  const tick = () => {
    const d = new Date()
    clock.value = d.toLocaleString('zh-CN', { hour12: false })
  }
  tick()
  timer = setInterval(tick, 1000)
  pollReminders()
  remindTimer = setInterval(pollReminders, 60000)
})

onBeforeUnmount(() => {
  clearInterval(timer)
  if (remindTimer) clearInterval(remindTimer)
})

async function doSearch() {
  if (!searchText.value.trim()) return
  searchResult.value = await http.get('/search', { params: { q: searchText.value.trim() } })
  searchVisible.value = true
}

async function onCommand(cmd) {
  if (cmd === 'settings') {
    if (!readonly.value) router.push('/settings')
    return
  }
  if (cmd !== 'logout') return
  await ElMessageBox.confirm('确定退出登录？', '提示', { type: 'warning' })
  await http.post('/auth/logout')
  ElMessage.success('已退出')
  router.replace('/login')
}
</script>

<style scoped>
.shell { height: 100%; }
.aside {
  background: var(--app-aside);
  display: flex; flex-direction: column;
  border-right: 1px solid var(--app-border);
  transition: background .2s;
}
.brand {
  height: 66px; display: flex; align-items: center; gap: 11px;
  padding: 0 18px; flex: none;
}
.brand-logo {
  width: 34px; height: 34px; object-fit: contain;
  flex: none; display: block;
}
.brand-name { color: var(--app-text); font-size: 15px; font-weight: 600; letter-spacing: .4px; line-height: 1.25; }
.brand-sub { color: var(--app-aside-text); font-size: 11px; letter-spacing: 1.4px; opacity: .8; }

.nav-scroll { flex: 1; min-height: 0; }
.menu {
  border-right: none; background: transparent; padding: 6px 10px 12px;
}
.menu :deep(.el-menu-item) {
  height: 42px; line-height: 42px; margin: 3px 0; border-radius: 9px;
  color: var(--app-aside-text); font-size: 13.5px;
  transition: background .15s, color .15s;
}
.menu :deep(.el-menu-item .el-icon) { margin-right: 9px; font-size: 17px; }
.menu :deep(.el-menu-item:hover) { background: var(--app-aside-hover); color: var(--app-text); }
.menu :deep(.el-menu-item.is-active) {
  color: #fff; font-weight: 500;
  background: linear-gradient(90deg, rgba(47, 111, 235, .95), rgba(86, 163, 255, .72));
  box-shadow: 0 6px 14px rgba(47, 111, 235, .28);
}

.aside-foot { flex: none; padding: 10px; border-top: 1px solid var(--app-border); }
.user-chip {
  display: flex; align-items: center; gap: 9px; cursor: pointer;
  padding: 8px 10px; border-radius: 10px; transition: background .15s;
}
.user-chip:hover { background: var(--app-aside-hover); }
.avatar {
  width: 28px; height: 28px; border-radius: 50%; flex: none;
  display: grid; place-items: center; color: #fff;
  background: linear-gradient(135deg, #3d4d63, #2f6feb);
}
.user-meta { flex: 1; min-width: 0; }
.user-name { color: var(--app-text); font-size: 13px; line-height: 1.3; }
.user-sub { color: var(--app-aside-text); font-size: 11px; opacity: .75; }
.chev { color: var(--app-aside-text); opacity: .7; }

.body { min-width: 0; }
.topbar {
  display: flex; align-items: center; gap: 12px;
  background: var(--app-panel);
  border-bottom: 1px solid var(--app-border);
  padding: 0 18px;
  transition: background .2s, border-color .2s;
}
.search { width: 430px; max-width: 46vw; }
.search :deep(.el-input__wrapper) { border-radius: 9px; }
.grow { flex: 1; }
.clock {
  display: flex; align-items: center; gap: 6px;
  color: var(--app-text-sub); font-size: 12.5px; font-variant-numeric: tabular-nums;
}
.main { padding: 0; background: var(--app-bg); overflow: hidden; transition: background .2s; }

.search-group { margin-bottom: 14px; }
.search-title { font-weight: 600; color: var(--app-brand); margin-bottom: 6px; }
.search-line { font-size: 13px; color: var(--app-text-sub); padding: 2px 0; }
</style>

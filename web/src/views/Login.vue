<template>
  <div class="login-page">
    <div class="login-bg">
      <span class="orb orb-1" />
      <span class="orb orb-2" />
      <span class="grid-mask" />
    </div>

    <div class="login-shell">
      <section class="intro">
        <h1>安检维保业务管理</h1>
        <p class="intro-sub">合同 · 设备 · 人员 · 异常 · 报销，一处管好</p>
        <ul class="feats">
          <li><el-icon><CircleCheck /></el-icon><span>合同与履约节点到期自动提醒</span></li>
          <li><el-icon><CircleCheck /></el-icon><span>设备台账与故障异常闭环跟踪</span></li>
          <li><el-icon><CircleCheck /></el-icon><span>附件集中归档，随时调阅与备份</span></li>
        </ul>
        <div class="intro-foot">内部系统 · 仅限授权人员使用</div>
        <div class="intro-foot">访客密码：654321</div>
      </section>

      <section class="login-card">
        <h2>登录</h2>
        <p class="sub">{{ bound ? '请输入 6 位动态验证码' : '请输入初始密码 123456' }}</p>

        <div class="otp-box">
          <el-input v-for="(c, i) in codes" :key="i" :ref="el => setRef(el, i)"
                    v-model="codes[i]" maxlength="1" inputmode="numeric"
                    @input="onInput(i)" @keydown.backspace="onBackspace(i, $event)"
                    @paste="onPaste" />
        </div>

        <div class="remember">
          <el-switch v-model="remember" />
          <span>自动登录（{{ days }} 天内免验证）</span>
        </div>
        <div class="hint">未勾选则每次打开都需验证</div>

        <el-alert v-if="error" :title="error" type="error" show-icon :closable="false"
                  style="margin-bottom:14px" />
        <el-button type="primary" size="large" style="width:100%;border-radius:10px"
                   :loading="loading" @click="submit">登 录</el-button>
      </section>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, nextTick } from 'vue'
import { useRouter } from 'vue-router'
import { CircleCheck } from '@element-plus/icons-vue'
import http from '../api'
import { applyTheme } from '../store'

const router = useRouter()
const codes = ref(['', '', '', '', '', ''])
const refs = []
const remember = ref(true)
const days = ref(1)
const loading = ref(false)
const error = ref('')
const bound = ref(true)

function setRef(el, i) { refs[i] = el }
function onInput(i) {
  error.value = ''
  codes.value[i] = (codes.value[i] || '').replace(/\D/g, '').slice(0, 1)
  if (codes.value[i] && i < 5) refs[i + 1]?.focus?.()
  if (codes.value.join('').length === 6) submit()
}
function onBackspace(i) {
  if (!codes.value[i] && i > 0) refs[i - 1]?.focus?.()
}
function onPaste(e) {
  const text = (e.clipboardData || window.clipboardData).getData('text') || ''
  const digits = text.replace(/\D/g, '').slice(0, 6)
  if (!digits) return
  e.preventDefault()
  codes.value = digits.split('').concat(Array(6 - digits.length).fill(''))
  if (digits.length === 6) submit()
  else refs[Math.min(digits.length, 5)]?.focus?.()
}

async function submit() {
  if (loading.value) return
  const code = codes.value.join('')
  if (code.length !== 6) { error.value = '请输入完整的 6 位动态验证码'; return }
  loading.value = true
  try {
    await http.post('/auth/login', { code, remember: remember.value, days: days.value })
    router.replace('/')
  } catch (e) {
    error.value = bound.value ? '动态验证码错误，请重试' : '密码错误，请重试'
    codes.value = ['', '', '', '', '', '']
    nextTick(() => refs[0]?.focus?.())
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  nextTick(() => refs[0]?.focus?.())
  // 登录页未登录，用公开接口取主题（/api/config 需要鉴权）
  try {
    const conf = await http.get('/auth/theme')
    applyTheme(conf.theme)
    bound.value = !!conf.bound
    if (conf.auto_login_days) days.value = conf.auto_login_days
  } catch { /* 忽略 */ }
  try {
    const me = await http.get('/auth/me')
    if (me.authed) router.replace('/')
  } catch { /* 未登录 */ }
})
</script>

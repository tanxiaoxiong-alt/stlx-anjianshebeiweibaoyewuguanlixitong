<template>
  <div class="page" style="overflow:auto">
    <el-tabs v-model="active" class="settings-tabs">
      <!-- 1. 通用设置 -->
      <el-tab-pane label="通用设置" name="general">
        <el-card shadow="never" class="card">
          <el-form label-width="180px" style="max-width:660px">
            <el-form-item label="开机自动启动">
              <el-switch v-model="general.autostart" active-value="1" inactive-value="0" />
              <span class="hint">桌面版写入系统启动项；网页版仅保存配置</span>
            </el-form-item>
            <el-form-item label="关闭窗口时最小化到托盘">
              <el-switch v-model="general.tray" active-value="1" inactive-value="0" />
            </el-form-item>
            <el-form-item label="界面主题">
              <el-radio-group v-model="general.theme" @change="previewTheme">
                <el-radio-button value="light">浅色</el-radio-button>
                <el-radio-button value="dark">深色</el-radio-button>
                <el-radio-button value="system">跟随系统</el-radio-button>
              </el-radio-group>
              <span class="hint">选择后立即预览，保存后长期生效</span>
            </el-form-item>
            <el-form-item label="自动登录有效期">
              <el-input v-model="general.auto_login_days" style="width:120px" type="number" />
              <span class="hint">天（1-7），保存后下次登录生效</span>
            </el-form-item>
            <el-form-item label="每本印刷数量">
              <el-input v-model="general.print_pages_per_book" style="width:120px" type="number" />
              <span class="hint">用于印刷厂费用结尾编号自动计算</span>
            </el-form-item>
            <el-form-item label="列表默认每页条数">
              <el-input v-model="general.page_size" style="width:120px" type="number" />
              <span class="hint">20-200，重新打开列表生效</span>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving.general" @click="saveGeneral">
                保存通用设置
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card shadow="never" class="card">
          <template #header><b>操作日志清理</b></template>
          <div style="display:flex;align-items:center;gap:12px">
            <span>当前共 {{ general.log_count }} 条日志，清理</span>
            <el-input v-model="logDays" style="width:120px" type="number" />
            <span>天前的日志</span>
            <el-button type="danger" plain :loading="saving.logs" @click="cleanLogs">
              立即清理
            </el-button>
            <el-button link @click="cleanLogsAll">清空全部日志</el-button>
          </div>
          <div class="hint" style="margin-top:8px">不填写则需确认后清空全部日志</div>
        </el-card>
      </el-tab-pane>

      <!-- 2. 登录密码 -->
      <el-tab-pane label="登录密码" name="security">
        <el-card shadow="never" class="card">
          <template #header><b>Authenticator 动态验证码</b></template>
          <el-alert v-if="security.bound" type="success" :closable="false" show-icon
                    title="已绑定动态验证码（加密存储）"
                    description="如需更换手机或重新绑定，请先生成新密钥，再在 Authenticator 中添加。" />
          <el-alert v-else type="warning" :closable="false" show-icon
                    title="当前使用初始密码 123456"
                    description="设置动态密钥后，登录将改用 Authenticator 动态验证码" />

          <el-form label-width="180px" style="max-width:660px;margin-top:16px">
            <el-form-item v-if="security.bound" label="当前动态验证码">
              <el-input v-model="curCode" maxlength="6" placeholder="6 位数字"
                        style="width:160px" />
              <el-button style="margin-left:10px" :loading="saving.verify"
                         @click="verifyCode">验证</el-button>
            </el-form-item>
            <el-form-item v-if="verified" label="新密钥">
              <div style="display:flex;gap:16px;align-items:flex-start">
                <div>
                  <el-button type="primary" plain :loading="saving.gen" @click="genSecret">
                    生成新密钥
                  </el-button>
                  <div v-if="newSecret" class="secret-box">{{ newSecret }}</div>
                </div>
                <img v-if="qr" :src="qr" alt="二维码" style="width:170px;height:170px" />
              </div>
            </el-form-item>
            <template v-if="verified && newSecret">
              <el-form-item label="新密钥动态验证码">
                <el-input v-model="newCode" maxlength="6" placeholder="输入新密钥产生的 6 位码"
                          style="width:260px" />
              </el-form-item>
              <el-form-item>
                <el-button type="primary" :loading="saving.bind" @click="saveSecret">
                  保存并启用新密钥
                </el-button>
                <span class="hint" style="margin-left:12px">
                  保存后旧密钥立即失效，请确认新密钥已添加到 App
                </span>
              </el-form-item>
            </template>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 3. 待办与提醒 -->
      <el-tab-pane label="待办与提醒" name="todo">
        <el-card shadow="never" class="card">
          <el-form label-width="200px" style="max-width:660px">
            <el-form-item label="合同节点待办阈值">
              <el-input v-model="todo.threshold_days" style="width:120px" type="number" />
              <span class="hint">天（到期前 N 天纳入待办，默认 3）</span>
            </el-form-item>
            <el-form-item label="节点默认提前提醒天数">
              <el-input v-model="todo.advance_days" style="width:120px" type="number" />
              <span class="hint">新建节点时默认值</span>
            </el-form-item>
            <el-form-item label="闹铃提醒总开关">
              <el-switch v-model="todo.alarm" active-value="1" inactive-value="0" />
              <span class="hint">关闭后不再弹出到期/逾期提醒</span>
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving.todo" @click="saveTodo">
                保存设置
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>
      </el-tab-pane>

      <!-- 4. WebDAV -->
      <el-tab-pane label="WebDAV 自动备份" name="webdav">
        <el-card shadow="never" class="card">
          <el-form label-width="150px" style="max-width:700px">
            <el-form-item label="服务器地址">
              <el-input v-model="webdav.addr" placeholder="https://dav.example.com/dav/" />
            </el-form-item>
            <el-form-item label="帐号">
              <el-input v-model="webdav.user" style="width:240px" />
            </el-form-item>
            <el-form-item label="密码">
              <el-input v-model="webdav.pwd" type="password" show-password style="width:240px" />
            </el-form-item>
            <el-form-item label="远程备份文件夹">
              <el-input v-model="webdav.folder" style="width:240px" placeholder="/备份" />
            </el-form-item>
            <el-form-item label="自动备份周期">
              <el-select v-model="webdav.cycle" style="width:160px">
                <el-option label="每天一次" value="daily" />
                <el-option label="每周一次" value="weekly" />
                <el-option label="每月一次" value="monthly" />
              </el-select>
            </el-form-item>
            <el-form-item label="启用自动上传">
              <el-switch v-model="webdav.enabled" active-value="1" inactive-value="0" />
              <span v-if="webdav.last_upload" class="hint">
                上次上传：{{ webdav.last_upload }}
              </span>
            </el-form-item>
            <el-form-item label="备份加密密码">
              <el-input v-model="webdav.db_password" type="password" show-password
                        style="width:240px" placeholder="留空则不加密备份包" />
            </el-form-item>
            <el-form-item>
              <el-button type="primary" :loading="saving.webdav" @click="saveWebdav">保存</el-button>
              <el-button :loading="saving.test" @click="testWebdav">测试连接</el-button>
              <el-button type="success" :loading="saving.upload" @click="uploadNow">
                立即备份并上传
              </el-button>
            </el-form-item>
          </el-form>
        </el-card>

        <el-card shadow="never" class="card">
          <template #header>
            <div style="display:flex;align-items:center">
              <b>远程备份列表</b>
              <div class="grow" />
              <el-button size="small" :icon="Refresh" @click="loadRemote">刷新</el-button>
            </div>
          </template>
          <el-alert v-if="remoteError" :title="'读取远程列表失败：' + remoteError"
                    type="error" :closable="false" show-icon style="margin-bottom:10px" />
          <el-table :data="remoteFiles" size="small" empty-text="暂无远程备份">
            <el-table-column prop="name" label="文件名" min-width="320" />
            <el-table-column label="操作" width="140">
              <template #default="{ row }">
                <el-button link type="danger" @click="restoreRemote(row.name)">
                  下载并恢复
                </el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-card>
      </el-tab-pane>

      <!-- 5. 自定义字段 -->
      <el-tab-pane label="自定义字段" name="custom">
        <CrudPage v-if="active === 'custom'" module-key="custom_field_def" />
      </el-tab-pane>

      <!-- 6. 关于 -->
      <el-tab-pane label="关于软件" name="about">
        <el-card shadow="never" class="card" style="max-width:760px">
          <div class="about-title">安检维保业务管理系统</div>
          <div class="about-ver">版本 {{ about.version }}</div>
          <div class="about-line">构建时间：{{ about.time }}</div>
          <div class="about-line">技术栈：{{ about.stack }}</div>
          <div class="about-line">开发者：{{ about.developer }}</div>
          <div class="about-tip">
            本系统采用前后端分离架构：FastAPI + Vue3 + Element Plus + AG Grid，
            同一套前端同时支持桌面窗口与局域网网页访问。
          </div>
        </el-card>

        <el-card shadow="never" class="card">
          <template #header>
            <div style="display:flex;align-items:center">
              <b>本地数据备份</b>
              <div class="grow" />
              <el-button type="primary" size="small" :loading="saving.backup"
                         @click="createBackup">立即备份</el-button>
            </div>
          </template>
          <el-table :data="backups" size="small" empty-text="暂无本地备份">
            <el-table-column prop="name" label="备份文件" min-width="320" />
            <el-table-column label="操作" width="150">
              <template #default="{ row }">
                <el-button link type="danger" @click="restoreLocal(row.name)">恢复此备份</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="hint" style="margin-top:8px">
            恢复备份会覆盖当前数据，请谨慎操作；建议恢复后重新登录。
          </div>
        </el-card>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh } from '@element-plus/icons-vue'
import http from '../api'
import { applyTheme as applyThemeGlobal, loadConfig } from '../store'
import CrudPage from './CrudPage.vue'

const active = ref('general')
const general = reactive({
  autostart: '0', tray: '1', theme: 'system', auto_login_days: '1',
  print_pages_per_book: '30', page_size: '50',
  log_count: 0
})
const todo = reactive({ threshold_days: '3', advance_days: '3', alarm: '1' })
const security = reactive({ bound: false })
const webdav = reactive({
  addr: '', user: '', pwd: '', folder: '/备份', cycle: 'daily',
  enabled: '0', db_password: '', last_upload: ''
})
const about = reactive({ version: '', time: '', stack: '', developer: '' })
const saving = reactive({
  general: false, todo: false, logs: false, verify: false, gen: false,
  bind: false, webdav: false, test: false, upload: false, backup: false
})
const logDays = ref(30)
const curCode = ref('')
const verified = ref(false)
const newSecret = ref('')
const newCode = ref('')
const qr = ref('')
const remoteFiles = ref([])
const remoteError = ref('')
const backups = ref([])

/** 选择主题后立即预览，不必等保存 */
function previewTheme(theme) {
  applyThemeGlobal(theme)
}

async function load() {
  const data = await http.get('/settings/all')
  Object.assign(general, data.general)
  Object.assign(todo, data.todo)
  Object.assign(security, data.security)
  if (!security.bound) verified.value = true
  Object.assign(webdav, data.webdav)
  Object.assign(about, data.about)
  applyThemeGlobal(general.theme)
}

async function saveGeneral() {
  saving.general = true
  try {
    const res = await http.post('/settings/general', { ...general })
    applyThemeGlobal(general.theme)
    await loadConfig(true)
    ElMessage.success(res.note || '通用设置已保存')
  } finally { saving.general = false }
}

async function cleanLogs() {
  const days = Number(logDays.value || 0)
  if (!days) { cleanLogsAll(); return }
  await ElMessageBox.confirm(`确定清理 ${days} 天前的操作日志？`, '清理日志',
    { type: 'warning' })
  saving.logs = true
  try {
    const res = await http.post('/settings/logs/clean', { days })
    ElMessage.success(res.message)
    await load()
  } finally { saving.logs = false }
}

async function cleanLogsAll() {
  await ElMessageBox.confirm('确定清空全部操作日志？此操作不可恢复。', '清空日志',
    { type: 'warning' })
  const res = await http.post('/settings/logs/clean', { days: 0 })
  ElMessage.success(res.message)
  await load()
}

async function verifyCode() {
  saving.verify = true
  try {
    await http.post('/settings/security/verify', { code: curCode.value })
    verified.value = true
    ElMessage.success('验证通过，可以生成新密钥')
  } finally { saving.verify = false }
}

async function genSecret() {
  saving.gen = true
  try {
    const res = await http.post('/settings/security/generate')
    newSecret.value = res.secret
    qr.value = res.qr
    ElMessage.success('已生成新密钥，请用 Authenticator 扫描二维码')
  } finally { saving.gen = false }
}

async function saveSecret() {
  if (!newCode.value) { ElMessage.warning('请输入新密钥的 6 位动态码'); return }
  saving.bind = true
  try {
    await http.post('/settings/security/save', {
      secret: newSecret.value, code: newCode.value
    })
    ElMessage.success('新密钥已启用')
    verified.value = false
    newSecret.value = ''
    newCode.value = ''
    qr.value = ''
    curCode.value = ''
    await load()
  } finally { saving.bind = false }
}

async function saveTodo() {
  saving.todo = true
  try {
    await http.post('/settings/todo', { ...todo })
    await loadConfig(true)
    ElMessage.success('待办与提醒设置已保存')
  } finally { saving.todo = false }
}

async function saveWebdav() {
  saving.webdav = true
  try {
    await http.post('/settings/webdav', { ...webdav })
    ElMessage.success('WebDAV 设置已保存')
  } finally { saving.webdav = false }
}

async function testWebdav() {
  saving.test = true
  try {
    const res = await http.post('/settings/webdav/test', { ...webdav })
    ElMessage.success(res.message || '连接成功')
  } finally { saving.test = false }
}

async function uploadNow() {
  saving.upload = true
  try {
    const res = await http.post('/settings/webdav/backup', { ...webdav })
    ElMessage.success(res.message)
    webdav.last_upload = new Date().toLocaleString('zh-CN', { hour12: false })
    await loadRemote()
  } finally { saving.upload = false }
}

async function loadRemote() {
  remoteError.value = ''
  try {
    const data = await http.get('/settings/webdav')
    Object.assign(webdav, data.config)
    remoteFiles.value = (data.files || []).map(n => ({ name: n }))
    remoteError.value = data.error || ''
  } catch (e) {
    remoteError.value = e?.message || '读取失败'
  }
}

async function restoreRemote(name) {
  await ElMessageBox.confirm(`确定从远程备份「${name}」恢复？当前数据将被覆盖。`,
    '远程恢复', { type: 'warning' })
  const res = await http.post('/settings/webdav/restore', { ...webdav, name })
  ElMessage.success(res.message)
}

async function loadBackups() {
  const data = await http.get('/backup/list')
  backups.value = data.items || []
}

async function createBackup() {
  saving.backup = true
  try {
    await http.post('/backup/create')
    ElMessage.success('备份完成')
    await loadBackups()
  } finally { saving.backup = false }
}

async function restoreLocal(name) {
  await ElMessageBox.confirm(`确定用「${name}」覆盖当前数据？`, '恢复备份',
    { type: 'warning' })
  await http.post('/backup/restore', { filename: name })
  ElMessage.success('恢复完成，请重新登录')
}

onMounted(async () => {
  await load()
  await loadRemote()
  await loadBackups()
})
</script>

<style scoped>
.settings-tabs { height: 100%; }
.card { border-radius: 10px; margin-bottom: 12px; }
.hint { color: #909399; font-size: 12px; margin-left: 10px; }
.grow { flex: 1; }
.secret-box {
  font-family: Consolas, monospace; font-size: 13px; letter-spacing: 1px;
  background: var(--app-bg); border-radius: 6px; padding: 8px 10px; margin-top: 8px;
  word-break: break-all; max-width: 380px;
}
.about-title { font-size: 20px; font-weight: 700; color: var(--app-text); }
.about-ver { color: #409eff; margin: 6px 0 12px; }
.about-line { color: var(--app-text-sub); font-size: 13px; line-height: 24px; }
.about-tip { margin-top: 14px; color: #909399; font-size: 12px; line-height: 20px; }
</style>

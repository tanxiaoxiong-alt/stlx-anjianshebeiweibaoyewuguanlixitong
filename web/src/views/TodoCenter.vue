<template>
  <div class="page">
    <div class="card-row">
      <div class="stat-card" :class="{ clickable: true, dim: level && level !== '' }"
           @click="setLevel('')">
        <div class="label">待办总数</div>
        <div class="num" style="color:#409eff">{{ stats.todo_total || 0 }}</div>
        <div class="sub">当前需要处理的事项</div>
      </div>
      <div class="stat-card clickable" @click="setLevel('red')">
        <div class="label">逾期 / 超期</div>
        <div class="num" style="color:#f56c6c">{{ stats.level_red || 0 }}</div>
        <div class="sub">红色 · 需立即处理</div>
      </div>
      <div class="stat-card clickable" @click="setLevel('yellow')">
        <div class="label">临期提醒</div>
        <div class="num" style="color:#e6a23c">{{ stats.level_yellow || 0 }}</div>
        <div class="sub">黄色 · 阈值内到期</div>
      </div>
      <div class="stat-card clickable" @click="setLevel('green')">
        <div class="label">正常关注</div>
        <div class="num" style="color:#67c23a">{{ stats.level_green || 0 }}</div>
        <div class="sub">绿色 · 期限尚远</div>
      </div>
      <div class="stat-card">
        <div class="label">本月新增异常</div>
        <div class="num" style="color:#909399">{{ stats.month_anomalies || 0 }}</div>
        <div class="sub">仅统计本月报修</div>
      </div>
    </div>

    <div class="toolbar" style="margin-top:4px">
      <el-select v-model="source" clearable placeholder="全部来源" style="width:130px">
        <el-option label="合同到期" value="contract_expire" />
        <el-option label="履约节点" value="contract" />
        <el-option label="异常管理" value="anomaly" />
        <el-option label="任务管理" value="task" />
      </el-select>
      <el-select v-model="level" clearable placeholder="全部分级" style="width:130px">
        <el-option label="红色 · 逾期超期" value="red" />
        <el-option label="黄色 · 临期" value="yellow" />
        <el-option label="绿色 · 正常" value="green" />
      </el-select>
      <el-input v-model="q" placeholder="搜索标题/负责人/组织" clearable
                style="width:260px">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <span style="color:var(--app-text-sub);font-size:13px">
        待办提前 {{ threshold }} 天纳入 · 异常超期 {{ overdueDays }} 天（系统设置可调）
      </span>
      <div class="grow" />
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </div>

    <div class="table-wrap">
      <el-table :data="filtered" height="100%" stripe highlight-current-row
                :cell-style="cellStyle" @row-dblclick="openItem"
                @row-contextmenu="onRowContext">
        <el-table-column label="分级" width="92" align="center">
          <template #default="{ row }">
            <el-tag size="small" :type="levelType(row.level)" effect="dark">
              {{ levelLabel(row.level) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="来源" width="100">
          <template #default="{ row }">
            <el-tag size="small" :type="tagType(row.source_key)">
              {{ sourceLabel(row.source_key) }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="title" label="待办名称" min-width="240" show-overflow-tooltip />
        <el-table-column prop="type" label="类型" width="100" />
        <el-table-column prop="owner" label="责任人" width="100" />
        <el-table-column prop="org" label="组织/客户" width="150" show-overflow-tooltip />
        <el-table-column prop="time" label="时间" width="150" />
        <el-table-column label="剩余/超期" width="110">
          <template #default="{ row }">
            <span :style="{ color: levelColor(row.level) }">
              {{ dayText(row) }}
            </span>
          </template>
        </el-table-column>
        <el-table-column label="闹铃" width="70" align="center">
          <template #default="{ row }">{{ row.remind ? '🔔' : '—' }}</template>
        </el-table-column>
        <el-table-column label="状态" width="100">
          <template #default="{ row }">{{ statusLabel(row.source_key, row.status) }}</template>
        </el-table-column>
        <el-table-column label="操作" width="140" fixed="right">
          <template #default="{ row }">
            <el-button link type="primary" @click="openItem(row)">处理</el-button>
            <el-button link type="success" @click="completeItem(row)">标记完成</el-button>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <div style="font-size:12px;color:#909399">
      双击行可直接编辑 · 右键可设置颜色标记
    </div>
  </div>

  <div v-if="ctx.visible" class="ctx-menu"
       :style="{ left: ctx.x + 'px', top: ctx.y + 'px' }">
    <div class="ctx-title">标记颜色</div>
    <div v-for="c in COLORS" :key="c.key" class="ctx-item" @click="setMark(c.key)">
      <span class="dot" :style="{ background: c.dot }" />{{ c.label }}
    </div>
    <div class="ctx-item" @click="setMark('')">清除标记</div>
  </div>

  <CrudEditor v-model:visible="editorVisible" :module-key="editorModule"
              :record="editing" @saved="load" />
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'
import http from '../api'
import CrudEditor from './CrudEditor.vue'

const items = ref([])
const stats = ref({})
const threshold = ref(3)
const overdueDays = ref(3)
const source = ref('')
const level = ref('')
const q = ref('')
const editorVisible = ref(false)
const editorModule = ref('')
const editing = ref(null)
const marks = reactive({})

const COLORS = [
  { key: 'red', label: '红色', dot: '#f56c6c', bg: '#fde2e2' },
  { key: 'orange', label: '橙色', dot: '#e6a23c', bg: '#fdf0dd' },
  { key: 'yellow', label: '黄色', dot: '#f7d51d', bg: '#fdf8d8' },
  { key: 'green', label: '绿色', dot: '#67c23a', bg: '#e3f6e8' },
  { key: 'blue', label: '蓝色', dot: '#409eff', bg: '#e3effd' },
  { key: 'purple', label: '紫色', dot: '#9b59b6', bg: '#f0e6fb' }
]
const ctx = reactive({ visible: false, x: 0, y: 0, row: null })

const SOURCE_LABELS = {
  contract_expire: '合同到期', contract: '履约节点',
  anomaly: '异常管理', task: '任务管理'
}
const SOURCE_MODULES = {
  contract_expire: 'contract', contract: 'contract_node',
  anomaly: 'anomaly', task: 'task'
}
const STATUS = {
  contract_expire: { normal: '正常', expired: '已到期', terminated: '已终止' },
  contract: { not_due: '未到期', pending: '待完成', completed: '已完成' },
  anomaly: { open: '未处理', processing: '处理中', done: '已完成' },
  task: { open: '未处理', processing: '处理中', done: '已完成' }
}
const TAG_TYPES = {
  contract_expire: 'success', contract: 'primary',
  anomaly: 'danger', task: 'warning'
}
const LEVEL_TYPES = { red: 'danger', yellow: 'warning', green: 'success' }
const LEVEL_LABELS = { red: '红·逾期', yellow: '黄·临期', green: '绿·正常' }
const LEVEL_COLORS = { red: '#f56c6c', yellow: '#e6a23c', green: '#67c23a' }

const sourceLabel = k => SOURCE_LABELS[k] || k
const tagType = k => TAG_TYPES[k] || 'info'
const statusLabel = (k, s) => (STATUS[k] || {})[s] || s
const levelType = l => LEVEL_TYPES[l] || 'info'
const levelLabel = l => LEVEL_LABELS[l] || l
const levelColor = l => LEVEL_COLORS[l] || '#909399'

function dayText(row) {
  const d = row.days
  if (d === null || d === undefined) return '-'
  if (row.level === 'red') return `逾期 ${-d} 天`
  if (row.level === 'yellow') return d === 0 ? '今天到期' : `剩 ${d} 天`
  return `剩 ${d} 天`
}

const filtered = computed(() => items.value.filter((it) => {
  if (source.value && it.source_key !== source.value) return false
  if (level.value && it.level !== level.value) return false
  const kw = q.value.trim()
  if (!kw) return true
  return [it.title, it.owner, it.org, it.type]
    .some(v => String(v || '').includes(kw))
}))

function cellStyle({ row }) {
  const key = row._mark || marks[row.key]
  const c = COLORS.find(x => x.key === key)
  return c ? { background: c.bg } : {}
}

function setLevel(key) {
  level.value = key || ''
}

async function load() {
  const data = await http.get('/todo')
  items.value = data.items
  stats.value = data.stats
  threshold.value = data.threshold
  overdueDays.value = data.overdue_days || 3
}

async function openItem(row) {
  const moduleKey = SOURCE_MODULES[row.source_key]
  if (!moduleKey) return
  const rec = await http.get(`/data/${moduleKey}/${row.id}`)
  editorModule.value = moduleKey
  editing.value = rec
  editorVisible.value = true
}

async function completeItem(row) {
  await ElMessageBox.confirm(
    `确认将「${row.title}」标记为完成？`, '标记完成', { type: 'warning' })
  const res = await http.post('/todo/complete', {
    source_key: row.source_key, id: row.id
  })
  ElMessage.success(res.message || '已标记完成')
  load()
}

function onRowContext(row, column, event) {
  event?.preventDefault?.()
  ctx.row = row
  ctx.x = event?.clientX || 0
  ctx.y = event?.clientY || 0
  ctx.visible = true
}

async function setMark(color) {
  ctx.visible = false
  const row = ctx.row
  if (!row) return
  const moduleKey = SOURCE_MODULES[row.source_key]
  await http.post(`/data/${moduleKey}/${row.id}/mark`, { color })
  row._mark = color
  marks[row.key] = color
}

function closeCtx() { ctx.visible = false }

onMounted(() => {
  load()
  window.addEventListener('click', closeCtx)
})
onBeforeUnmount(() => window.removeEventListener('click', closeCtx))
</script>

<style scoped>
.card-row .stat-card.clickable { cursor: pointer; transition: box-shadow .15s, transform .15s; }
.card-row .stat-card.clickable:hover { box-shadow: 0 4px 14px rgba(0,0,0,.1); transform: translateY(-1px); }
.stat-card .sub { color: #909399; font-size: 12px; margin-top: 4px; }
.table-wrap { flex: 1; min-height: 320px; background: var(--app-panel); border-radius: 10px; overflow: hidden; }
.ctx-menu {
  position: fixed; z-index: 3000; background: var(--app-panel); border-radius: 8px;
  box-shadow: 0 6px 24px rgba(0,0,0,.16); padding: 6px; min-width: 140px;
}
.ctx-title { font-size: 12px; color: #909399; padding: 4px 10px; }
.ctx-item {
  display: flex; align-items: center; gap: 8px; padding: 7px 10px;
  border-radius: 6px; cursor: pointer; font-size: 13px; color: var(--app-text);
}
.ctx-item:hover { background: var(--app-panel-2); }
.dot { width: 12px; height: 12px; border-radius: 50%; display: inline-block; }
</style>

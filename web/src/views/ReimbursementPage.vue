<template>
  <div class="page">
    <el-tabs v-model="active" class="tabs">
      <el-tab-pane v-for="t in TABS" :key="t.key" :label="t.label" :name="t.key" lazy>
        <div v-if="visited.has(t.key)" class="expense-pane">
          <div class="stat-panel">
            <div class="stat-head">
              <span class="stat-title">📊 {{ t.label }}统计</span>
              <span v-if="applied[t.key]" class="filter-badge">
                筛选中：{{ applied[t.key] }}
                <span class="badge-x" title="清除筛选" @click="clearFilter(t.key)">✕</span>
              </span>
              <div class="grow" />
              <el-radio-group v-model="dimension[t.key]" size="small" @change="loadStats(t.key)">
                <el-radio-button value="all">全部</el-radio-button>
                <el-radio-button value="project">项目名称</el-radio-button>
              </el-radio-group>
              <el-button :icon="Refresh" size="small" circle @click="loadStats(t.key)" />
            </div>

            <div class="card-row" v-if="stats[t.key]">
              <div class="stat-card">
                <div class="label">记录笔数</div>
                <div class="num">{{ stats[t.key].summary.cnt }}</div>
                <div class="sub">全部费用记录</div>
              </div>
              <div class="stat-card">
                <div class="label">已报销</div>
                <div class="num" style="color:#67c23a">{{ stats[t.key].summary.reimbursed_cnt }}</div>
                <div class="sub">¥{{ money(stats[t.key].summary.reimbursed_amount) }}</div>
              </div>
              <div class="stat-card">
                <div class="label">未报销</div>
                <div class="num" style="color:#e6a23c">{{ stats[t.key].summary.unreimbursed_cnt }}</div>
                <div class="sub">¥{{ money(stats[t.key].summary.unreimbursed_amount) }}</div>
              </div>
              <div class="stat-card">
                <div class="label">合计金额</div>
                <div class="num" style="color:#409eff">¥{{ money(stats[t.key].summary.total) }}</div>
                <div class="sub">
                  已报销 {{ money(stats[t.key].summary.reimbursed_amount) }}
                  + 未报销 {{ money(stats[t.key].summary.unreimbursed_amount) }}
                </div>
              </div>
            </div>

            <div v-if="dimension[t.key] === 'project'" class="project-wrap">
              <el-table :data="stats[t.key]?.projects || []" size="small" height="168"
                        highlight-current-row @row-click="row => pickProject(t.key, row)">
                <el-table-column prop="project_name" label="项目名称" min-width="200" show-overflow-tooltip />
                <el-table-column prop="cnt" label="笔数" width="80" />
                <el-table-column label="已报销金额" width="130">
                  <template #default="{ row }">¥{{ money(row.r_amt) }}</template>
                </el-table-column>
                <el-table-column label="未报销金额" width="130">
                  <template #default="{ row }">¥{{ money(row.u_amt) }}</template>
                </el-table-column>
                <el-table-column label="合计金额" width="130">
                  <template #default="{ row }">¥{{ money(row.total) }}</template>
                </el-table-column>
              </el-table>
            </div>
            <div v-if="dimension[t.key] === 'project'" class="proj-sum">
              共 {{ (stats[t.key]?.projects || []).length }} 个项目（点击任意行筛选下方列表，再点取消）
              · 合计：已报销 ¥{{ money(stats[t.key]?.summary.reimbursed_amount) }}，
              未报销 ¥{{ money(stats[t.key]?.summary.unreimbursed_amount) }}，
              总计 ¥{{ money(stats[t.key]?.summary.total) }}
            </div>
          </div>

          <CrudPage :ref="el => setListRef(el, t.key)" :module-key="t.key"
                    @changed="loadStats(t.key)" />
        </div>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { onMounted, ref, watch } from 'vue'
import { Refresh } from '@element-plus/icons-vue'
import http from '../api'
import CrudPage from './CrudPage.vue'

const TABS = [
  { key: 'printing_expense', label: '打印费用' },
  { key: 'print_factory_expense', label: '印刷厂费用' },
  { key: 'other_expense', label: '其他费用' }
]
const active = ref('printing_expense')
const visited = ref(new Set(['printing_expense']))
const dimension = ref({ printing_expense: 'all', print_factory_expense: 'all', other_expense: 'all' })
const stats = ref({})
const applied = ref({})
const listRefs = {}

function setListRef(el, key) { if (el) listRefs[key] = el }

function money(v) {
  return Number(v || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

async function loadStats(key) {
  stats.value = {
    ...stats.value,
    [key]: await http.get(`/expenses/stats/${key}`)
  }
}

function pickProject(key, row) {
  const name = row.project_name === '(未填写)' ? '' : row.project_name
  if (applied.value[key] === name) {
    clearFilter(key)
    return
  }
  applied.value = { ...applied.value, [key]: name }
  listRefs[key]?.setQuery(name)
}

function clearFilter(key) {
  applied.value = { ...applied.value, [key]: '' }
  listRefs[key]?.setQuery('')
}

watch(active, (v) => {
  visited.value.add(v)
  if (!stats.value[v]) loadStats(v)
})

onMounted(() => { loadStats('printing_expense') })
</script>

<style scoped>
.tabs { flex: 1; display: flex; flex-direction: column; }
.tabs :deep(.el-tabs__content) { flex: 1; overflow: hidden; }
.tabs :deep(.el-tab-pane) { height: 100%; }
.expense-pane { height: 100%; display: flex; flex-direction: column; gap: 8px; }
.stat-panel { background: var(--app-panel); border-radius: 10px; padding: 12px 14px; }
.stat-head { display: flex; align-items: center; gap: 12px; margin-bottom: 10px; }
.stat-title { font-weight: 600; color: var(--app-text); font-size: 14px; }
.grow { flex: 1; }
.stat-card .sub { color: #909399; font-size: 12px; margin-top: 4px; }
.filter-badge {
  background: #ecf5ff; color: #409eff; border-radius: 14px;
  padding: 3px 10px; font-size: 12px; display: flex; align-items: center; gap: 6px;
}
.badge-x { cursor: pointer; font-weight: 700; }
.project-wrap { margin-top: 6px; }
.proj-sum { font-size: 12px; color: #909399; margin-top: 6px; }
</style>

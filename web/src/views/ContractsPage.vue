<template>
  <div class="page">
    <el-tabs v-model="active" class="tabs">
      <el-tab-pane label="合同台账" name="contract" lazy>
        <CrudPage v-if="visited.has('contract')" module-key="contract" />
      </el-tab-pane>
      <el-tab-pane label="履约节点" name="contract_node" lazy>
        <CrudPage v-if="visited.has('contract_node')" module-key="contract_node" />
      </el-tab-pane>
      <el-tab-pane label="日历视图" name="calendar" lazy>
        <div v-if="visited.has('calendar')" class="calendar-pane">
          <div class="toolbar">
            <el-button :icon="ArrowLeft" circle @click="shiftMonth(-1)" />
            <span class="month-title">{{ cal.year }} 年 {{ cal.month }} 月</span>
            <el-button :icon="ArrowRight" circle @click="shiftMonth(1)" />
            <el-button @click="goToday">今天</el-button>
            <div class="grow" />
            <span style="color:#909399;font-size:12px">到期节点按日历展示，红色为逾期</span>
          </div>

          <div class="cal-head">
            <div v-for="w in WEEKDAYS" :key="w" class="cal-head-cell">{{ w }}</div>
          </div>
          <div class="cal-grid">
            <div v-for="n in blanks" :key="'b' + n" class="cal-cell empty" />
            <div v-for="d in cal.days_in_month" :key="d" class="cal-cell"
                 :class="{ today: isToday(d) }">
              <div class="cal-day">{{ d }}</div>
              <div v-for="item in (cal.days[String(d)] || []).slice(0, 4)" :key="item.id"
                   class="chip" :class="{ overdue: item.overdue }"
                   :title="`${item.contract} · ${item.label}`"
                   @click="openNode(item)">
                {{ item.label }}
              </div>
              <div v-if="(cal.days[String(d)] || []).length > 4" class="more">
                共 {{ cal.days[String(d)].length }} 项
              </div>
            </div>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>

    <CrudEditor v-model:visible="editorVisible" module-key="contract_node"
                :record="editing" @saved="loadCalendar" />
  </div>
</template>

<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight } from '@element-plus/icons-vue'
import http from '../api'
import { store } from '../store'
import CrudPage from './CrudPage.vue'
import CrudEditor from './CrudEditor.vue'

const WEEKDAYS = ['一', '二', '三', '四', '五', '六', '日']
const active = ref('contract')
const visited = ref(new Set(['contract']))
const cal = ref({ year: 0, month: 0, first_weekday: 0, days_in_month: 30, days: {} })
const blanks = ref(0)
const editorVisible = ref(false)
const editing = ref(null)
const readonly = computed(() => store.config.readonly === true)

watch(active, (v) => {
  visited.value.add(v)
  if (v === 'calendar') loadCalendar()
})

async function loadCalendar() {
  const data = await http.get('/nodes/calendar', {
    params: { year: cal.value.year || 0, month: cal.value.month || 0 }
  })
  cal.value = data
  blanks.value = data.first_weekday
}

function shiftMonth(delta) {
  let y = cal.value.year
  let m = cal.value.month + delta
  if (m < 1) { m = 12; y -= 1 }
  if (m > 12) { m = 1; y += 1 }
  cal.value = { ...cal.value, year: y, month: m }
  loadCalendar()
}

function goToday() {
  const d = new Date()
  cal.value = { ...cal.value, year: d.getFullYear(), month: d.getMonth() + 1 }
  loadCalendar()
}

function isToday(d) {
  const t = new Date()
  return cal.value.year === t.getFullYear() && cal.value.month === t.getMonth() + 1
    && d === t.getDate()
}

async function openNode(item) {
  if (readonly.value) return
  const rec = await http.get(`/data/contract_node/${item.id}`)
  editing.value = rec
  editorVisible.value = true
}

onMounted(() => { loadCalendar() })
</script>

<style scoped>
.tabs { flex: 1; display: flex; flex-direction: column; }
.tabs :deep(.el-tabs__content) { flex: 1; overflow: hidden; }
.tabs :deep(.el-tab-pane) { height: 100%; }
.calendar-pane { height: 100%; display: flex; flex-direction: column; gap: 8px; padding: 4px 2px; }
.month-title { font-size: 16px; font-weight: 600; color: #303133; min-width: 130px; text-align: center; }
.cal-head { display: grid; grid-template-columns: repeat(7, 1fr); gap: 6px; }
.cal-head-cell { text-align: center; font-size: 12px; color: #909399; padding: 4px 0; }
.cal-grid {
  flex: 1; display: grid; grid-template-columns: repeat(7, 1fr);
  grid-auto-rows: minmax(96px, 1fr); gap: 6px; overflow: auto;
}
.cal-cell {
  border: 1px solid #e4e7ed; border-radius: 6px; padding: 5px 6px;
  background: #fff; overflow: hidden;
}
.cal-cell.empty { background: transparent; border: none; }
.cal-cell.today { border-color: #409eff; background: #ecf5ff; }
.cal-day { font-size: 12px; color: #606266; margin-bottom: 4px; }
.cal-cell.today .cal-day { font-weight: 700; color: #409eff; }
.chip {
  font-size: 11px; color: #fff; background: #409eff; border-radius: 3px;
  padding: 2px 4px; margin-bottom: 3px; cursor: pointer;
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.chip.overdue { background: #f56c6c; }
.chip:hover { opacity: .85; }
.more { font-size: 11px; color: #909399; }
</style>

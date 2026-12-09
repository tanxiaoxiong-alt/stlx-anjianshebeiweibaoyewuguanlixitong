<template>
  <div class="page">
    <div class="toolbar">
      <el-button v-if="meta?.add" type="primary" :icon="Plus" @click="openCreate">新增</el-button>
      <el-button v-if="meta?.import" :icon="Upload" @click="pickImport">导入Excel</el-button>
      <el-button :icon="Download" @click="exportXlsx">导出Excel</el-button>
      <el-button v-if="meta?.print" :icon="Printer" @click="printPage">打印/PDF</el-button>
      <el-button v-if="isExpense" type="success" plain :icon="Money" @click="bulkReimburse">
        批量报销
      </el-button>
      <el-button :icon="Refresh" @click="load">刷新</el-button>

      <el-select v-if="isNode" v-model="nodeType" clearable placeholder="类型"
                 style="width:110px" @change="reload">
        <el-option v-for="(lbl, val) in NODE_TYPES" :key="val" :label="lbl" :value="val" />
      </el-select>
      <el-select v-if="statusOptions.length" v-model="status" clearable
                 placeholder="状态" style="width:120px" @change="reload">
        <el-option v-for="o in statusOptions" :key="o[0]" :label="o[1]" :value="o[0]" />
      </el-select>

      <div class="grow" />
      <el-input v-model="q" placeholder="搜索全部字段（含中文标签）" clearable
                style="width:260px" @input="onSearch">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
    </div>

    <div ref="gridWrap" class="grid-wrap">
      <ag-grid-vue :class="store.dark ? 'ag-theme-quartz-dark' : 'ag-theme-quartz'"
                   style="width:100%;height:100%"
                   :column-defs="columnDefs" :row-data="rows"
                   :default-col-def="defaultColDef" :row-selection="rowSelection"
                   :get-row-style="getRowStyle" :loading="loading"
                   :locale-text="GRID_LOCALE" :suppress-cell-focus="true"
                   @grid-ready="onGridReady"
                   @row-double-clicked="e => openEdit(e.data)"
                   @selection-changed="onSelectionChanged"
                   @cell-context-menu="onCtxMenu"
                   @cell-clicked="onCellClicked"
                   @sort-changed="onSortChanged" />
    </div>

    <div style="display:flex;justify-content:flex-end;align-items:center">
      <span style="color:#909399;font-size:12px;margin-right:12px">
        双击行编辑 · 右键设置颜色标记
      </span>
      <el-pagination v-model:current-page="page" v-model:page-size="size"
                     :total="total" :page-sizes="[20, 50, 100, 200]"
                     layout="total, sizes, prev, pager, next, jumper"
                     @size-change="reload" @current-change="load" />
    </div>
  </div>

  <div v-if="ctx.visible" class="ctx-menu"
       :style="{ left: ctx.x + 'px', top: ctx.y + 'px' }">
    <div class="ctx-title">操作</div>
    <div class="ctx-item" @click="ctxAction('edit')">编辑</div>
    <div v-if="meta?.attachments" class="ctx-item" @click="ctxAction('att')">附件</div>
    <div v-if="meta?.delete" class="ctx-item" @click="ctxAction('del')">删除</div>
    <div class="ctx-title" style="border-top:1px solid #f0f0f0;margin-top:4px">标记颜色</div>
    <div v-for="c in COLORS" :key="c.key" class="ctx-item" @click="setMark(c.key)">
      <span class="dot" :style="{ background: c.dot }" />{{ c.label }}
    </div>
    <div class="ctx-item" @click="setMark('')">清除标记</div>
  </div>

  <CrudEditor v-model:visible="editorVisible" :module-key="moduleKey"
              :record="editing" @saved="onSaved" />
  <AttachmentDialog v-model:visible="attVisible" :biz-type="moduleKey"
                    :biz-id="attId" @changed="load" />
  <input ref="importInput" type="file" accept=".xlsx" style="display:none"
         @change="doImport" />
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { AgGridVue } from 'ag-grid-vue3'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Plus, Download, Upload, Printer, Refresh, Search, Money }
  from '@element-plus/icons-vue'
import http from '../api'
import { store, loadConfig } from '../store'
import { downloadFromUrl, timeStamp } from '../utils/file'
import CrudEditor from './CrudEditor.vue'
import AttachmentDialog from './AttachmentDialog.vue'

const props = defineProps({ moduleKey: { type: String, required: true } })
const emit = defineEmits(['changed'])

const meta = ref(null)
const rows = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(store.config.page_size || 50)
const q = ref('')
const status = ref('')
const nodeType = ref('')
const loading = ref(false)
const selected = ref(null)
const editorVisible = ref(false)
const editing = ref(null)
const attVisible = ref(false)
const attId = ref(0)
const importInput = ref(null)
const gridWrap = ref(null)
const sortField = ref('')
const sortDir = ref('asc')
const threshold = computed(() => store.config.threshold_days || 3)

// AG Grid 中文语言包（列筛选面板、排序、分页等）
const GRID_LOCALE = {
  // 通用
  loadingOoo: '加载中…',
  noRowsToShow: '暂无数据',
  noMatches: '无匹配项',
  // 筛选面板
  filterOoo: '输入筛选内容…',
  applyFilter: '应用',
  resetFilter: '重置',
  clearFilter: '清除',
  cancelFilter: '取消',
  searchOoo: '搜索…',
  selectAll: '全选',
  selectAllSearchResults: '全选搜索结果',
  // 文本筛选
  contains: '包含',
  notContains: '不包含',
  equals: '等于',
  notEqual: '不等于',
  startsWith: '开头是',
  endsWith: '结尾是',
  blank: '为空',
  notBlank: '不为空',
  // 数字筛选
  lessThan: '小于',
  greaterThan: '大于',
  lessThanOrEqual: '小于或等于',
  greaterThanOrEqual: '大于或等于',
  inRange: '在范围内',
  inRangeStart: '从',
  inRangeEnd: '到',
  // 日期筛选
  before: '早于',
  after: '晚于',
  dateFormatOoo: 'yyyy-mm-dd',
  // 排序与列
  sortAscending: '升序',
  sortDescending: '降序',
  sortUnSort: '取消排序',
  pinColumn: '固定列',
  pinLeft: '固定到左侧',
  pinRight: '固定到右侧',
  noPin: '取消固定',
  autosizeThisColumn: '自动调整本列宽度',
  autosizeAllColumns: '自动调整所有列',
  resetColumns: '重置列',
  // 分页
  page: '页',
  to: '至',
  of: '共',
  more: '更多'
}

const NODE_TYPES = { payment: '付款', inspection: '巡检', maintenance: '保养', training: '培训' }
const COLORS = [
  { key: 'red', label: '红色', dot: '#f56c6c', bg: '#fde2e2' },
  { key: 'orange', label: '橙色', dot: '#e6a23c', bg: '#fdf0dd' },
  { key: 'yellow', label: '黄色', dot: '#f7d51d', bg: '#fdf8d8' },
  { key: 'green', label: '绿色', dot: '#67c23a', bg: '#e3f6e8' },
  { key: 'blue', label: '蓝色', dot: '#409eff', bg: '#e3effd' },
  { key: 'purple', label: '紫色', dot: '#9b59b6', bg: '#f0e6fb' }
]
const ctx = reactive({ visible: false, x: 0, y: 0, row: null })

const isNode = computed(() => props.moduleKey === 'contract_node')
const isExpense = computed(() => ['printing_expense', 'print_factory_expense',
  'other_expense'].includes(props.moduleKey))
const statusOptions = computed(() => (meta.value?.status_options || [])
  .filter(o => o[0] !== ''))
const rowSelection = { mode: 'singleRow', checkboxes: false, enableClickSelection: true }
const defaultColDef = { sortable: true, resizable: true, filter: true, suppressHeaderMenuButton: true }

const columnDefs = computed(() => {
  const cols = []
  // 自定义字段列：紧随前两个业务列，避免被挤到横向滚动区看不见
  const customCols = []
  for (const cf of meta.value?.custom_fields || []) {
    if (!cf.column) continue
    customCols.push({
      colId: 'cf_' + cf.key, headerName: cf.label, width: 130, minWidth: 80,
      headerClass: 'cf-header',
      valueGetter: p => p.data?.custom_data?.[cf.key] ?? '',
      valueFormatter: p => formatCustom(p.value, cf)
    })
  }
  let customPlaced = false
  for (const f of meta.value?.fields || []) {
    if (!f.column) continue
    cols.push({
      field: f.key, headerName: f.label, width: f.width || 130, minWidth: 80,
      valueFormatter: p => formatValue(p.value, f)
    })
    if (!customPlaced && cols.length >= 2) {
      cols.push(...customCols)
      customPlaced = true
    }
  }
  if (!customPlaced && customCols.length) cols.unshift(...customCols)
  if (isNode.value) {
    cols.push({
      colId: 'days_left', headerName: '剩余/逾期', width: 110, sortable: false,
      valueGetter: p => daysLeft(p.data?.due_date),
      cellStyle: p => {
        const n = daysNumber(p.data?.due_date)
        if (n === null) return null
        return { color: n < 0 ? '#f56c6c' : (n <= threshold.value ? '#e6a23c' : '') }
      }
    })
  }
  if (isNode.value) {
    cols.push({
      colId: '_actions', headerName: '操作', width: 160, pinned: 'right',
      sortable: false, filter: false, cellClass: 'action-cell',
      cellRenderer: p => nodeActions(p.data)
    })
  } else if (meta.value?.attachments || meta.value?.edit || meta.value?.delete) {
    cols.push({
      colId: '_actions', headerName: '操作', width: 130, pinned: 'right',
      sortable: false, filter: false, cellClass: 'action-cell',
      cellRenderer: p => rowActions(p.data)
    })
  }
  return cols
})

// 行内操作用内联 SVG（fill=currentColor），避免 emoji 无法着色
const SVG = {
  edit: 'M3 17.25V21h3.75L17.81 9.94l-3.75-3.75L3 17.25zM20.71 7.04a1 1 0 0 0 0-1.41'
    + 'l-2.34-2.34a1 1 0 0 0-1.41 0l-1.83 1.83 3.75 3.75 1.83-1.83z',
  clip: 'M16.5 6v11.5a4 4 0 0 1-4 4 4 4 0 0 1-4-4V5a2.5 2.5 0 0 1 2.5-2.5 2.5 2.5 0 0 1 '
    + '2.5 2.5v10.5a1 1 0 0 1-1 1 1 1 0 0 1-1-1V6H10v9.5a2.5 2.5 0 0 0 2.5 2.5 2.5 2.5 0 0 0 '
    + '2.5-2.5V5a4 4 0 0 0-4-4 4 4 0 0 0-4 4v12.5a5.5 5.5 0 0 0 5.5 5.5 5.5 5.5 0 0 0 '
    + '5.5-5.5V6h-1.5z',
  trash: 'M6 19a2 2 0 0 0 2 2h8a2 2 0 0 0 2-2V7H6v12zM19 4h-3.5l-1-1h-5l-1 1H5v2h14V4z',
  check: 'M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z',
  pause: 'M6 19h4V5H6v14zm8-14v14h4V5h-4z',
  stop: 'M6 6h12v12H6z'
}

function icon(name, size = 15) {
  return `<svg viewBox="0 0 24 24" width="${size}" height="${size}" `
    + `fill="currentColor" aria-hidden="true"><path d="${SVG[name]}"/></svg>`
}

function rowActions(row) {
  if (!row) return ''
  const att = Number(row._att || 0)
  const badge = att ? `<i class="att-count">${att > 99 ? '99+' : att}</i>` : ''
  return `<div class="row-actions">
    <span class="act" data-act="edit" title="编辑">${icon('edit')}</span>
    <span class="act ${att ? 'has' : ''}" data-act="att"
          title="${att ? `附件 ${att} 个` : '暂无附件，点击上传'}">${icon('clip')}${badge}</span>
    <span class="act del" data-act="del" title="删除">${icon('trash')}</span>
  </div>`
}

function nodeActions(row) {
  if (!row) return ''
  const done = row.status === 'completed'
  const flag = row.cycle_flag || 'normal'
  return `<div class="row-actions">
    <span class="act ${done ? 'muted' : 'ok'}" data-act="complete"
          title="${done ? '已完成' : '确认完成'}">${icon('check')}</span>
    <span class="act ${flag === 'paused' ? 'on' : ''}" data-act="pause"
          title="暂停循环">${icon('pause')}</span>
    <span class="act ${flag === 'terminated' ? 'on' : ''}" data-act="terminate"
          title="终止循环">${icon('stop')}</span>
    <span class="act" data-act="edit" title="编辑">${icon('edit')}</span>
  </div>`
}

function formatValue(v, f) {
  if (v === null || v === undefined || v === '') return ''
  if (f.type === 'select' && f.options) {
    const hit = f.options.find(o => o[0] === v)
    return hit ? hit[1] : v
  }
  if (f.type === 'multiselect' && f.options) {
    return String(v).split(',').filter(Boolean)
      .map(x => (f.options.find(o => o[0] === x) || [x, x])[1]).join('、')
  }
  if (f.type === 'switch') return v ? '是' : '否'
  if (f.money) return Number(v).toLocaleString('zh-CN',
    { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  if (f.type === 'datetime') return String(v).replace('T', ' ').slice(0, 16)
  if (f.type === 'date') return String(v).slice(0, 10)
  return v
}

function formatCustom(v, cf) {
  if (v === null || v === undefined || v === '') return ''
  if (cf.type === 'switch') return v ? '是' : '否'
  if (cf.type === 'choice' && Array.isArray(cf.options)) {
    const hit = cf.options.find(o => String(o[0]) === String(v))
    return hit ? hit[1] : v
  }
  return v
}

function daysNumber(due) {
  if (!due) return null
  const today = new Date(); today.setHours(0, 0, 0, 0)
  const d = new Date(String(due).slice(0, 10)); d.setHours(0, 0, 0, 0)
  if (Number.isNaN(d.getTime())) return null
  return Math.round((d - today) / 86400000)
}

function daysLeft(due) {
  const n = daysNumber(due)
  if (n === null) return ''
  return n < 0 ? `逾期${-n}天` : `剩余${n}天`
}

function getRowStyle(params) {
  const c = COLORS.find(x => x.key === params.data?._mark)
  return c ? { background: c.bg } : null
}

const gridApi = ref(null)
let gridObserver = null
function relayoutGrid() {
  nextTick(() => {
    try { gridApi.value?.doLayout?.() } catch { /* 忽略 */ }
  })
}
function onGridReady(params) {
  gridApi.value = params.api
  // 嵌在 el-tabs 里时首次布局可能拿到 0 尺寸，补一次重排
  setTimeout(relayoutGrid, 60)
}

async function load() {
  loading.value = true
  try {
    const data = await http.get(`/data/${props.moduleKey}`, {
      params: {
        page: page.value, size: size.value, q: q.value.trim(),
        sort: sortField.value, direction: sortDir.value,
        status: status.value || '', node_type: nodeType.value || ''
      }
    })
    rows.value = data.items
    total.value = data.total
    page.value = data.page
    selected.value = null
    relayoutGrid()
  } finally {
    loading.value = false
  }
}

async function loadMeta() {
  meta.value = await http.get(`/meta/${props.moduleKey}`)
  if (store.config.page_size) size.value = store.config.page_size
  await load()
}

function reload() { page.value = 1; load() }

let searchTimer = null
function onSearch() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(reload, 300)
}

function onSelectionChanged(e) {
  selected.value = e.api.getSelectedRows()[0] || null
}

function onSortChanged(e) {
  const states = e.api.getColumnState().filter(c => c.sort)
  if (!states.length) { sortField.value = ''; sortDir.value = 'asc' }
  else { sortField.value = states[0].colId; sortDir.value = states[0].sort }
  load()
}

function openCreate() {
  editing.value = null
  editorVisible.value = true
}
function openEdit(row) {
  if (!row) return
  editing.value = { ...row }
  editorVisible.value = true
}

function onSaved() {
  load()
  emit('changed')
}

function setQuery(value) {
  q.value = value || ''
  reload()
}
defineExpose({ setQuery, reload })

async function removeRow(row) {
  if (!row) return
  if (Number(row._att || 0) > 0) {
    await ElMessageBox.alert(
      `该记录带有 ${row._att} 个附件，请先点击附件按钮删除全部附件后再删除记录。`,
      '无法删除', { type: 'warning' })
    return
  }
  await ElMessageBox.confirm('确定删除该记录？（可能会影响已关联数据）', '删除确认',
    { type: 'warning' })
  await http.delete(`/data/${props.moduleKey}/${row.id}`)
  ElMessage.success('已删除')
  load()
  emit('changed')
}

async function bulkReimburse() {
  const ids = rows.value
    .filter(r => r.status === 'unreimbursed')
    .map(r => r.id)
  if (!ids.length) {
    ElMessage.info('当前页没有未报销的记录')
    return
  }
  await ElMessageBox.confirm(
    `将当前页 ${ids.length} 条未报销记录标记为已报销（自动写入报销时间）？`,
    '批量报销', { type: 'warning' })
  const res = await http.post('/expenses/bulk-reimburse', {
    module_key: props.moduleKey, ids
  })
  ElMessage.success(res.message)
  load()
  emit('changed')
}

async function exportXlsx() {
  await downloadFromUrl(
    `/api/export/${props.moduleKey}?q=${encodeURIComponent(q.value.trim())}`,
    `${meta.value?.title || props.moduleKey}_${timeStamp()}.xlsx`,
    {
      description: 'Excel 工作簿',
      mime: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      ext: '.xlsx'
    })
}

function printPage() {
  window.open(`/api/print/${props.moduleKey}?q=${encodeURIComponent(q.value.trim())}`, '_blank')
}

function pickImport() {
  importInput.value?.click()
}

async function doImport(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  const form = new FormData()
  form.append('file', file)
  try {
    const res = await http.post(`/import/${props.moduleKey}`, form,
      { headers: { 'Content-Type': 'multipart/form-data' } })
    const detail = res.errors?.length
      ? `<div style="color:#f56c6c;font-size:12px;max-height:220px;overflow:auto">`
        + res.errors.map(x => `<div>${x}</div>`).join('') + '</div>'
      : ''
    ElMessageBox.alert(
      `<div>成功 ${res.ok} 条，失败 ${res.fail} 条</div>${detail}`,
      '导入结果', { dangerouslyUseHTMLString: true })
    reload()
  } catch { /* 拦截器已提示 */ }
}

function onCellClicked(e) {
  // SVG 图标内部的 path 才是 event.target，需要向上找带 data-act 的按钮
  const el = e.event?.target?.closest?.('[data-act]')
  const act = el?.dataset?.act
  if (!act || !e.data) return
  if (act === 'edit') openEdit(e.data)
  else if (act === 'att') openAttachment(e.data)
  else if (act === 'del') removeRow(e.data)
  else if (act === 'complete') completeNode(e.data)
  else if (act === 'pause') setFlag(e.data, 'paused')
  else if (act === 'terminate') setFlag(e.data, 'terminated')
}

function openAttachment(row) {
  attId.value = row.id
  attVisible.value = true
}

async function completeNode(row) {
  await ElMessageBox.confirm('确认该节点完成？周期节点将自动生成下一期。', '确认操作',
    { type: 'warning' })
  const res = await http.post(`/nodes/${row.id}/complete`)
  ElMessage.success(res.message)
  load()
}

async function setFlag(row, flag) {
  const res = await http.post(`/nodes/${row.id}/flag`, { flag })
  ElMessage.success(res.message)
  load()
}

function onCtxMenu(e) {
  e.event?.preventDefault?.()
  ctx.row = e.data
  ctx.x = e.event?.clientX || 0
  ctx.y = e.event?.clientY || 0
  ctx.visible = true
}

function ctxAction(act) {
  const row = ctx.row
  ctx.visible = false
  if (!row) return
  if (act === 'edit') openEdit(row)
  else if (act === 'att') openAttachment(row)
  else if (act === 'del') removeRow(row)
}

async function setMark(color) {
  ctx.visible = false
  if (!ctx.row) return
  await http.post(`/data/${props.moduleKey}/${ctx.row.id}/mark`, { color })
  const local = rows.value.find(r => r.id === ctx.row.id)
  if (local) local._mark = color
  // ag-grid 不会因为 rowData 字段变化自己重算行样式，必须显式重绘
  try {
    gridApi.value?.redrawRows()
  } catch { /* 忽略 */ }
}

function closeCtx() { ctx.visible = false }

watch(() => props.moduleKey, async () => {
  q.value = ''; status.value = ''; nodeType.value = ''
  await loadConfig()
  await loadMeta()
}, { immediate: true })

onMounted(async () => {
  await loadConfig()
  window.addEventListener('click', closeCtx)
  if (gridWrap.value && typeof ResizeObserver !== 'undefined') {
    gridObserver = new ResizeObserver(() => {
      if (gridWrap.value?.clientWidth && gridWrap.value?.clientHeight) relayoutGrid()
    })
    gridObserver.observe(gridWrap.value)
  }
})
onBeforeUnmount(() => {
  window.removeEventListener('click', closeCtx)
  gridObserver?.disconnect()
  gridObserver = null
})
</script>

<style scoped>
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

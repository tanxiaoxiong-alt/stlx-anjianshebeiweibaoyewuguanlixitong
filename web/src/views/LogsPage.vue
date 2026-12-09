<template>
  <div class="page">
    <div class="toolbar">
      <el-input v-model="q" placeholder="搜索模块 / 动作 / 内容 / 操作人" clearable
                style="width:300px" @input="onSearch">
        <template #prefix><el-icon><Search /></el-icon></template>
      </el-input>
      <div class="grow" />
      <el-button :icon="Download" @click="exportLogs">导出Excel</el-button>
      <el-button v-if="!readonly" :icon="Delete" @click="clean">清理日志</el-button>
      <el-button :icon="Refresh" @click="load">刷新</el-button>
    </div>

    <div style="flex:1;min-height:320px;background:#fff;border-radius:10px;overflow:hidden">
      <el-table :data="items" height="100%" stripe>
        <el-table-column prop="created_at" label="时间" width="170" />
        <el-table-column prop="module_label" label="模块" width="140" />
        <el-table-column prop="action_label" label="动作" width="110" />
        <el-table-column prop="detail" label="内容" min-width="360" show-overflow-tooltip />
        <el-table-column prop="operator" label="操作人" width="130" />
      </el-table>
    </div>

    <div style="display:flex;justify-content:flex-end">
      <el-pagination v-model:current-page="page" v-model:page-size="size" :total="total"
                     :page-sizes="[50, 100, 200]" layout="total, sizes, prev, pager, next"
                     @size-change="load" @current-change="load" />
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Delete, Download, Refresh, Search } from '@element-plus/icons-vue'
import http from '../api'
import { store } from '../store'
import { downloadFromUrl, timeStamp } from '../utils/file'

const readonly = computed(() => store.config.readonly === true)
const items = ref([])
const total = ref(0)
const page = ref(1)
const size = ref(50)
const q = ref('')

async function load() {
  const data = await http.get('/logs', { params: { page: page.value, size: size.value, q: q.value.trim() } })
  items.value = data.items
  total.value = data.total
}

let timer = null
function onSearch() {
  clearTimeout(timer)
  timer = setTimeout(() => { page.value = 1; load() }, 300)
}

async function exportLogs() {
  await downloadFromUrl(
    `/api/logs/export?q=${encodeURIComponent(q.value.trim())}`,
    `操作日志_${timeStamp()}.xlsx`,
    {
      description: 'Excel 工作簿',
      mime: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      ext: '.xlsx'
    })
}

async function clean() {
  await ElMessageBox.confirm('清理 90 天前的操作日志？（更早的日志将被删除）',
    '清理日志', { type: 'warning' })
  const res = await http.post('/settings/logs/clean', { days: 90 })
  ElMessage.success(res.message)
  page.value = 1
  load()
}

onMounted(load)
</script>

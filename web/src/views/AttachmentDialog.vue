<template>
  <el-dialog :model-value="visible" title="附件管理" width="740px" destroy-on-close
             @update:model-value="v => emit('update:visible', v)"
             @open="load">
    <div style="margin-bottom:12px">
      <el-button v-if="!readonly" type="primary" :icon="Upload" :loading="uploading"
                 @click="pick">
        上传附件
      </el-button>
      <span style="margin-left:12px;color:#909399;font-size:12px">
        {{ readonly ? '访客账号：仅可查看与打开附件' : '支持任意格式，可多次上传' }}
      </span>
    </div>

    <el-empty v-if="!items.length" description="暂无附件" :image-size="70" />
    <el-table v-else :data="items" size="small" style="width:100%">
      <el-table-column label="文件名" min-width="200" show-overflow-tooltip>
        <template #default="{ row }">
          <span>{{ row.file_name }}</span>
          <el-tag v-if="row.exists === false" type="danger" size="small" effect="plain"
                  style="margin-left:6px">文件缺失</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="大小" width="90">
        <template #default="{ row }">{{ sizeText(row.file_size) }}</template>
      </el-table-column>
      <el-table-column label="上传时间" width="150">
        <template #default="{ row }">{{ (row.created_at || '').replace('T', ' ').slice(0, 16) }}</template>
      </el-table-column>
      <el-table-column label="操作" width="220">
        <template #default="{ row }">
          <el-button link type="primary" :disabled="row.exists === false"
                     @click="openFile(row)">打开</el-button>
          <el-button link type="primary" :disabled="row.exists === false"
                     @click="reveal(row)">浏览文件夹</el-button>
          <el-button v-if="!readonly" link type="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <input ref="fileInput" type="file" style="display:none" @change="onFile" />
  </el-dialog>
</template>

<script setup>
import { computed, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Upload } from '@element-plus/icons-vue'
import http from '../api'
import { store } from '../store'

const props = defineProps({
  visible: Boolean,
  bizType: String,
  bizId: { type: Number, default: 0 }
})
const emit = defineEmits(['update:visible', 'changed'])

const readonly = computed(() => store.config.readonly === true)

const items = ref([])
const uploading = ref(false)
const fileInput = ref(null)

function sizeText(n) {
  const v = Number(n || 0)
  return v > 1024 * 1024 ? `${(v / 1048576).toFixed(1)} MB` : `${(v / 1024).toFixed(1)} KB`
}

async function load() {
  if (!props.bizId) { items.value = []; return }
  items.value = await http.get(`/attachments/${props.bizType}/${props.bizId}`)
}

function pick() {
  fileInput.value?.click()
}

async function onFile(e) {
  const file = e.target.files?.[0]
  e.target.value = ''
  if (!file) return
  uploading.value = true
  try {
    const form = new FormData()
    form.append('file', file)
    await http.post(`/attachments/${props.bizType}/${props.bizId}`, form,
      { headers: { 'Content-Type': 'multipart/form-data' } })
    ElMessage.success('附件已上传')
    await load()
    emit('changed')
  } finally {
    uploading.value = false
  }
}

async function openFile(row) {
  const res = await http.post(`/attachment/launch/${row.id}`)
  ElMessage.success(res.message || '已用默认程序打开')
}

async function reveal(row) {
  const res = await http.post(`/attachment/reveal/${row.id}`)
  ElMessage.success(res.message || '已在本机打开所在文件夹')
}

async function remove(row) {
  await ElMessageBox.confirm(`确定删除附件「${row.file_name}」？`, '删除确认',
    { type: 'warning' })
  await http.delete(`/attachments/${row.id}`)
  ElMessage.success('附件已删除')
  await load()
  emit('changed')
}
</script>

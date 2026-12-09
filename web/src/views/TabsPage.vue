<template>
  <div class="page">
    <el-tabs v-model="active" class="tabs">
      <el-tab-pane v-for="t in tabs" :key="t[0]" :label="t[1]" :name="t[0]" lazy>
        <CrudPage v-if="visited.has(t[0])" :module-key="t[0]" />
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup>
import { ref, watch } from 'vue'
import CrudPage from './CrudPage.vue'

const props = defineProps({ tabs: { type: Array, required: true } })
const active = ref(props.tabs[0]?.[0] || '')
const visited = ref(new Set([active.value]))

watch(active, (v) => { visited.value.add(v) })
</script>

<style scoped>
.tabs { flex: 1; display: flex; flex-direction: column; }
.tabs :deep(.el-tabs__content) { flex: 1; overflow: hidden; }
.tabs :deep(.el-tab-pane) { height: 100%; }
</style>

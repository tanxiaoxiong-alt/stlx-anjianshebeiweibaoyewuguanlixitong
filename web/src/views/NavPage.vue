<template>
  <TodoCenter v-if="key === 'todo'" />
  <ContractsPage v-else-if="key === 'contracts'" />
  <ReimbursementPage v-else-if="key === 'reimbursement'" />
  <LogsPage v-else-if="key === 'logs'" />
  <TabsPage v-else-if="navItem.tabs" :key="key" :tabs="navItem.tabs" />
  <el-empty v-else description="页面不存在" />
</template>

<script setup>
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { store } from '../store'
import TodoCenter from './TodoCenter.vue'
import TabsPage from './TabsPage.vue'
import LogsPage from './LogsPage.vue'
import ContractsPage from './ContractsPage.vue'
import ReimbursementPage from './ReimbursementPage.vue'

const route = useRoute()
const key = computed(() => String(route.params.key || ''))
const navItem = computed(() => store.nav.find(n => n.key === key.value) || {})
</script>

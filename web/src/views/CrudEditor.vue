<template>
  <el-drawer :model-value="visible" :title="title" size="700px"
             @update:model-value="v => emit('update:visible', v)" destroy-on-close>
    <el-form v-if="meta" ref="formRef" :model="form" label-width="130px"
             label-position="right" style="padding-right:8px">

      <!-- 异常记录：粘贴自动解析 -->
      <div v-if="moduleKey === 'anomaly'" class="parse-card">
        <div class="parse-title">自动解析（粘贴异常描述）</div>
        <el-input v-model="parseText" type="textarea" :rows="7"
                  placeholder="客户名称：洛阳龙门站&#10;设备型号：BEV100100D&#10;客户性质: 大包&#10;报修时间:11月27日&#10;维修人员:单培龙&#10;故障现象: 开机报错&#10;未完成原因:等待厂家远程操控" />
        <div style="text-align:right;margin-top:6px">
          <el-button type="primary" size="small" :loading="parsing" @click="doParse">
            解析填充
          </el-button>
        </div>
      </div>

      <el-form-item v-for="f in formFields" :key="f.key" :label="f.label"
                    :required="f.required">
        <el-input v-if="f.type === 'text'" v-model="form[f.key]" clearable
                  :placeholder="f.key === 'code' ? '留空自动生成' : ''" />
        <el-input v-else-if="f.type === 'textarea'" v-model="form[f.key]"
                  type="textarea" :rows="3" />
        <el-input-number v-else-if="f.type === 'number'" v-model="form[f.key]"
                         :precision="2" :controls="false" style="width:100%" />
        <el-input-number v-else-if="f.type === 'int'" v-model="form[f.key]"
                         :precision="0" :controls="false" style="width:100%" />
        <el-date-picker v-else-if="f.type === 'date'" v-model="form[f.key]"
                        type="date" value-format="YYYY-MM-DD" style="width:100%" />
        <el-date-picker v-else-if="f.type === 'datetime'" v-model="form[f.key]"
                        type="datetime" value-format="YYYY-MM-DDTHH:mm:ss"
                        style="width:100%" />
        <el-select v-else-if="f.type === 'select'" v-model="form[f.key]"
                   clearable style="width:100%">
          <el-option v-for="o in f.options || []" :key="o[0]" :label="o[1]" :value="o[0]" />
        </el-select>
        <el-select v-else-if="f.type === 'multiselect'" v-model="form[f.key]"
                   multiple clearable style="width:100%">
          <el-option v-for="o in f.options || []" :key="o[0]" :label="o[1]" :value="o[0]" />
        </el-select>
        <el-select v-else-if="f.type === 'ref'" v-model="form[f.key]" clearable filterable
                   allow-create default-first-option :reserve-keyword="false"
                   remote :remote-method="kw => loadRef(f.ref, kw)" :loading="refLoading"
                   style="width:100%" @visible-change="v => v && loadRef(f.ref)">
          <el-option v-for="o in refOptions[f.ref] || []" :key="o.id"
                     :label="o.label" :value="o.label" />
        </el-select>
        <el-switch v-else-if="f.type === 'switch'" v-model="form[f.key]" />
        <el-input v-else v-model="form[f.key]" />
      </el-form-item>

      <!-- 合同：履约计划 + 回款期次 -->
      <template v-if="moduleKey === 'contract'">
        <el-divider content-position="left">履约计划</el-divider>
        <div class="parse-title" style="color:#909399;font-weight:400;margin-bottom:8px">
          设置频率后按周期生成首期节点，完成节点后自动滚动下一期；不启用则不会生成该类节点。
        </div>
        <div v-for="pt in PLAN_TYPES" :key="pt.key" class="plan-block">
          <div class="plan-title">{{ pt.label }}计划</div>
          <div class="plan-row">
            <el-select v-model="plans[pt.key].cycle" placeholder="不启用" style="width:140px">
              <el-option v-for="c in CYCLES" :key="c[0]" :label="c[1]" :value="c[0]" />
            </el-select>
            <el-date-picker v-model="plans[pt.key].first_date" type="date"
                            value-format="YYYY-MM-DD" placeholder="首次日期" style="width:160px" />
            <el-input v-model="plans[pt.key].owner" placeholder="负责人" style="width:180px" />
          </div>
        </div>

        <el-divider content-position="left">回款计划</el-divider>
        <div class="parse-title" style="color:#909399;font-weight:400;margin-bottom:8px">
          回款期次由您手动添加，系统不会自动生成。保存后将按此处计划重建未完成节点（已完成节点保留）。
        </div>
        <div v-for="(p, i) in payments" :key="i" class="pay-row">
          <span class="pay-idx">第{{ i + 1 }}期</span>
          <el-input v-model="p.amount" placeholder="金额" style="width:110px" />
          <el-date-picker v-model="p.due_date" type="date" value-format="YYYY-MM-DD"
                          placeholder="回款日期" style="width:150px" />
          <el-input v-model="p.remark" placeholder="备注" style="width:150px" />
          <el-input v-model="p.advance" placeholder="提前" style="width:70px" />
          <span style="color:#909399;font-size:12px">天提醒</span>
          <el-button link type="danger" @click="payments.splice(i, 1)">✕</el-button>
        </div>
        <el-button link type="primary" @click="addPayment">+ 添加回款期次</el-button>
      </template>

      <el-divider v-if="customFields.length" content-position="left">自定义字段</el-divider>
      <el-form-item v-for="cf in customFields" :key="'cf_' + cf.key" :label="cf.label"
                    :required="cf.required">
        <el-input-number v-if="cf.type === 'number'" v-model="customForm[cf.key]"
                         :controls="false" style="width:100%" />
        <el-date-picker v-else-if="cf.type === 'date'" v-model="customForm[cf.key]"
                        type="date" value-format="YYYY-MM-DD" style="width:100%" />
        <el-select v-else-if="cf.type === 'choice'" v-model="customForm[cf.key]"
                   clearable style="width:100%">
          <el-option v-for="o in cf.options || []" :key="o[0]" :label="o[1]" :value="o[0]" />
        </el-select>
        <el-switch v-else-if="cf.type === 'switch'" v-model="customForm[cf.key]" />
        <el-input v-else v-model="customForm[cf.key]" />
      </el-form-item>
    </el-form>

    <template #footer>
      <el-button @click="emit('update:visible', false)">取消</el-button>
      <el-button type="primary" :loading="saving" @click="save">保存</el-button>
    </template>
  </el-drawer>
</template>

<script setup>
import { computed, reactive, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'
import http from '../api'
import { store, loadConfig } from '../store'

const props = defineProps({
  visible: Boolean,
  moduleKey: String,
  record: { type: Object, default: null }
})
const emit = defineEmits(['update:visible', 'saved'])

const PLAN_TYPES = [
  { key: 'inspection', label: '巡检' },
  { key: 'maintenance', label: '保养' },
  { key: 'training', label: '培训' }
]
const CYCLES = [
  ['weekly', '每周'], ['monthly', '每月'], ['quarterly', '每季度'],
  ['half_year', '每半年'], ['yearly', '每年']
]

const meta = ref(null)
const form = reactive({})
const customForm = reactive({})
const customFields = ref([])
const refOptions = reactive({})
const refLoading = ref(false)
const saving = ref(false)
const parsing = ref(false)
const parseText = ref('')
const formRef = ref(null)

const plans = reactive({
  inspection: { cycle: '', first_date: '', owner: '' },
  maintenance: { cycle: '', first_date: '', owner: '' },
  training: { cycle: '', first_date: '', owner: '' }
})
const payments = ref([])
const autoEnd = ref('')

const isNew = computed(() => !props.record?.id)
const title = computed(() => (isNew.value ? '新增' : '编辑') + (meta.value?.title || ''))
const formFields = computed(() => (meta.value?.fields || [])
  .filter(f => f.form && !f.readonly))

function todayStr() {
  const d = new Date()
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
}

watch(() => [props.visible, props.moduleKey], async ([vis]) => {
  if (!vis) return
  await loadConfig()
  const m = await http.get(`/meta/${props.moduleKey}`)
  meta.value = m
  customFields.value = m.custom_fields || []

  Object.keys(form).forEach(k => delete form[k])
  Object.keys(customForm).forEach(k => delete customForm[k])
  const rec = props.record
  for (const f of m.fields) {
    if (!f.form || f.readonly) continue
    let v = rec ? rec[f.key] : f.default
    if (f.type === 'multiselect') v = v ? String(v).split(',').filter(Boolean) : []
    if (f.type === 'switch') v = !!v
    if ((f.type === 'date' || f.type === 'datetime') && !v && !f.no_default && !rec) {
      v = f.type === 'date' ? todayStr() : `${todayStr()}T09:00:00`
    }
    if (v === undefined) v = null
    form[f.key] = v
  }
  for (const cf of customFields.value) {
    customForm[cf.key] = rec?.custom_data?.[cf.key] ?? (cf.type === 'switch' ? false : '')
  }
  parseText.value = ''
  autoEnd.value = String(form.end_no || '')

  if (props.moduleKey === 'contract') {
    PLAN_TYPES.forEach(pt => {
      plans[pt.key] = { cycle: '', first_date: todayStr(), owner: '' }
    })
    payments.value = []
    if (rec?.id) {
      const data = await http.get(`/contracts/${rec.id}/plan`)
      for (const pt of PLAN_TYPES) {
        const cfg = data.plans?.[pt.key]
        if (cfg) plans[pt.key] = { cycle: cfg.cycle || '', first_date: cfg.first_date || todayStr(), owner: cfg.owner || '' }
      }
      payments.value = (data.payments || []).map(p => ({
        amount: p.amount ?? '', due_date: p.due_date || '',
        remark: p.remark || '', advance: p.advance ?? 7
      }))
    }
  }

  if (props.moduleKey === 'print_factory_expense' && isNew.value) {
    try {
      const res = await http.get('/print-factory/next-start')
      if (res.start_no && !form.start_no) {
        form.start_no = res.start_no
        syncEndNo(true)
      }
    } catch { /* 忽略 */ }
  }
}, { immediate: true })

// 印刷厂：结尾编号 = 开始编号 + 定做数量 × 每本数量 - 1
watch(() => [form.start_no, form.quantity], () => {
  if (props.moduleKey === 'print_factory_expense') syncEndNo()
})

function syncEndNo(force = false) {
  const pages = Number(store.config.print_pages_per_book || 30)
  const start = Number(String(form.start_no ?? '').replace(/[^\d-]/g, ''))
  const qty = Number(form.quantity)
  if (!Number.isFinite(start) || !Number.isFinite(qty) || qty <= 0) return
  const cur = String(form.end_no ?? '').trim()
  if (!force && cur && cur !== autoEnd.value) return
  const next = String(start + qty * pages - 1)
  if (next !== cur) {
    autoEnd.value = next
    form.end_no = next
  }
}

async function loadRef(refKey, kw = '') {
  if (!refKey) return
  refLoading.value = true
  try {
    refOptions[refKey] = await http.get(`/options/${refKey}`, { params: { q: kw } })
  } finally {
    refLoading.value = false
  }
}

async function doParse() {
  if (!parseText.value.trim()) {
    ElMessage.warning('请先粘贴异常描述')
    return
  }
  parsing.value = true
  try {
    const data = await http.post('/anomaly/parse', { text: parseText.value })
    let n = 0
    for (const [k, v] of Object.entries(data)) {
      if (k in form) { form[k] = v; n += 1 }
    }
    ElMessage.success(n ? `已解析填充 ${n} 个字段` : '未识别到可填充的字段')
  } finally {
    parsing.value = false
  }
}

function addPayment() {
  payments.value.push({ amount: '', due_date: todayStr(), remark: '', advance: 7 })
}

async function save() {
  // 必填校验
  const missing = formFields.value
    .filter(f => f.required && (form[f.key] === null || form[f.key] === undefined || form[f.key] === ''))
    .map(f => f.label)
  if (props.moduleKey === 'contract') {
    for (const pt of PLAN_TYPES) {
      if (plans[pt.key].cycle && !plans[pt.key].first_date) {
        missing.push(`首次${pt.label}日期`)
      }
    }
  }
  if (missing.length) {
    ElMessage.warning('请填写：' + missing.join('、'))
    return
  }
  if (props.moduleKey === 'contract') {
    const e1 = form.effective_date, e2 = form.expire_date
    if (e1 && e2 && e2 < e1) {
      ElMessage.warning('到期日期不得早于生效日期')
      return
    }
    for (const p of payments.value) {
      if (p.due_date && !p.amount) continue
      if (!p.due_date && p.amount) {
        ElMessage.warning('回款期次请填写回款日期')
        return
      }
    }
  }

  saving.value = true
  try {
    const payload = { ...form, custom_data: { ...customForm } }
    const rec = isNew.value
      ? await http.post(`/data/${props.moduleKey}`, payload)
      : await http.put(`/data/${props.moduleKey}/${props.record.id}`, payload)

    if (props.moduleKey === 'contract') {
      const body = {
        plans: {
          inspection: plans.inspection,
          maintenance: plans.maintenance,
          training: plans.training
        },
        payments: payments.value.filter(p => p.due_date)
      }
      const res = await http.post(`/contracts/${rec.id}/plan`, body)
      ElMessage.success(res.message)
    } else if (isNew.value) {
      ElMessage.success(rec?.code ? `新增成功，编号 ${rec.code}` : '新增成功')
    } else {
      ElMessage.success('保存成功')
    }
    emit('update:visible', false)
    emit('saved')
  } finally {
    saving.value = false
  }
}
</script>

<style scoped>
.parse-card {
  border: 1px solid #dcdfe6; border-radius: 8px; padding: 12px;
  margin-bottom: 16px; background: #fafbfc;
}
.parse-title { font-size: 13px; font-weight: 600; color: #606266; margin-bottom: 8px; }
.plan-block {
  border: 1px solid #ebeef5; border-radius: 8px; padding: 10px 12px;
  margin-bottom: 10px; background: #fafbfc;
}
.plan-title { font-size: 13px; font-weight: 600; color: #606266; margin-bottom: 8px; }
.plan-row { display: flex; gap: 10px; flex-wrap: wrap; }
.pay-row {
  display: flex; align-items: center; gap: 8px; margin-bottom: 8px;
  flex-wrap: wrap;
}
.pay-idx { font-size: 12px; color: #909399; width: 44px; }
</style>

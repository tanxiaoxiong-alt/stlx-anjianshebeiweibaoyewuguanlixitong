"""模块字段配置：后端唯一数据源，前端据此渲染表格与表单。

从原 Flet 版 app/ui/*.py 的 Field 配置移植，业务模型仍复用 app.models。
"""
from dataclasses import dataclass, field
from typing import Any, Optional

from app.models import (
    AnomalyRecord, Contract, ContractNode, ContractTemplate, CustomFieldDef,
    Customer, Equipment, Logistics, Office, OtherExpense, Personnel,
    PrintFactoryExpense, PrintingExpense, Region, Station, Task, TemplateNode,
    TransferRecord,
)

STATUS_ACTIVE = [("active", "启用"), ("disabled", "停用")]
STATUS_WORK = [("active", "在职"), ("resigned", "离职"), ("disabled", "停用")]


@dataclass
class F:
    """字段定义：表格列 + 表单控件 + 校验"""
    key: str
    label: str
    type: str = "text"      # text|textarea|number|int|date|datetime|select|multiselect|switch|ref
    required: bool = False
    options: Optional[list] = None
    form: bool = True
    column: bool = True
    width: int = 130
    default: Any = None
    ref: Optional[str] = None          # ref 字段：引用模块 key（下拉选项来自该模块）
    money: bool = False
    readonly: bool = False
    importable: bool = True            # 是否参与 Excel 导入
    no_default: bool = False           # 新增时不预填（如完成时间）
    exportable: bool = True            # 是否参与 Excel 导出（技术字段可关）


@dataclass
class Module:
    """一个业务模块（对应一套通用 CRUD 接口）"""
    key: str
    title: str
    model: Any
    fields: list[F]
    order_by: str = "-id"
    auto_code: Optional[str] = None
    search: Optional[list] = None      # 搜索覆盖的字段；None 表示全部文本字段
    custom: bool = False               # 启用自定义字段
    add: bool = True
    edit: bool = True
    delete: bool = True
    label_field: str = "name"          # 作为下拉选项显示的字段
    can_import: bool = True            # 是否提供「导入Excel」
    can_print: bool = True             # 是否提供「打印/PDF」
    attachments: bool = True           # 是否提供附件入口
    extra: dict = field(default_factory=dict)


STATUS_REIMBURSE = [(k, v) for k, v in PrintingExpense.STATUS_LABELS.items()]


def _labels(mapping: dict) -> list:
    return [(k, v) for k, v in mapping.items()]


MODULES: dict[str, Module] = {}


def _reg(m: Module):
    MODULES[m.key] = m
    return m


_reg(Module(
    key="customer", title="客户单位", model=Customer, auto_code="customer", custom=True,
    order_by="-id",
    fields=[
        F("code", "客户编号", width=110),
        F("name", "客户单位名称", required=True, width=200),
        F("nature", "客户性质", type="select", width=90,
          options=[("大包", "大包"), ("小包", "小包"), ("其他", "其他")]),
        F("contact", "联系人", width=100),
        F("phone", "联系电话", width=120),
        F("address", "地址", width=200),
        F("status", "状态", type="select", options=STATUS_ACTIVE, width=80,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="station", title="车站档案", model=Station, custom=True,
    fields=[
        F("name", "车站名称", required=True, width=180),
        F("customer_name", "所属客户", type="ref", ref="customer", width=180),
        F("address", "地址", width=200),
        F("contact", "联系人", width=100),
        F("phone", "联系电话", width=120),
        F("status", "状态", type="select", options=STATUS_ACTIVE, width=80,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="equipment", title="设备台账", model=Equipment, custom=True,
    auto_code="equipment",
    fields=[
        F("model", "设备型号", required=True, width=160),
        F("code", "设备编号", width=120),
        F("customer_name", "所属客户", type="ref", ref="customer", width=180),
        F("station_name", "所属车站", width=140),
        F("location", "设备位置", width=140),
        F("install_date", "安装日期", type="date", width=110),
        F("run_status", "运行状态", type="select", width=90,
          options=_labels(Equipment.RUN_LABELS), default="in_use"),
        F("status", "档案状态", type="select", options=STATUS_ACTIVE, width=90,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="contract", title="合同台账", model=Contract, auto_code="contract", custom=True,
    fields=[
        F("code", "合同编号", width=120),
        F("name", "合同名称", required=True, width=220),
        F("customer_name", "客户单位", type="ref", ref="customer", width=180),
        F("party_a", "甲方", column=False),
        F("party_b", "乙方", column=False, default="北京舜天龙兴信息技术有限公司"),
        F("amount", "合同金额", type="number", money=True, width=110),
        F("region_name", "履约区域", width=120),
        F("owner_name", "合同负责人", type="ref", ref="personnel", width=110),
        F("effective_date", "生效日期", type="date", width=110),
        F("expire_date", "到期日期", type="date", width=110),
        F("status", "合同状态", type="select", width=90, default="normal",
          options=_labels(Contract.STATUS_LABELS)),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="contract_node", title="履约节点", model=ContractNode, custom=True,
    order_by="due_date", add=False, delete=False, attachments=False,
    search=["node_no", "node_name", "owner_name", "region_name", "due_date"],
    fields=[
        F("node_no", "节点编号", width=120, readonly=True),
        F("contract_id", "合同ID", type="int", column=False, form=False,
          exportable=False, readonly=True),
        F("contract_name", "合同", readonly=True, width=180),
        F("node_name", "节点名称", required=True, width=180),
        F("node_type", "类型", type="select", width=90, required=True,
          options=_labels(ContractNode.NODE_TYPE_LABELS)),
        F("cycle", "循环", type="select", width=90,
          options=_labels(ContractNode.CYCLE_LABELS), default="once"),
        F("due_date", "到期日期", type="date", required=True, width=110),
        F("advance_remind_days", "提前提醒天数", type="int", width=110,
          column=False, default=3),
        F("owner_name", "负责人", type="ref", ref="personnel", width=100),
        F("region_name", "履约区域", width=110),
        F("office_name", "办事处", width=110, column=False),
        F("equipment_name", "关联设备", width=130, column=False),
        F("pay_amount", "当期应付金额", type="number", money=True, width=120,
          column=False),
        F("pay_status", "付款状态", type="select", width=90, column=False,
          options=_labels({"unpaid": "未付", "paid": "已付"}),
          default="unpaid"),
        F("status", "状态", type="select", width=90, default="pending",
          options=_labels(ContractNode.STATUS_LABELS)),
        F("cycle_flag", "标记", type="select", width=80, column=False,
          options=_labels(ContractNode.CYCLE_FLAG_LABELS), default="normal"),
        F("completed_at", "履约完成时间", type="datetime", width=140,
          no_default=True),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="personnel", title="人员档案", model=Personnel, custom=True,
    fields=[
        F("name", "姓名", required=True, width=90),
        F("emp_no", "工号", width=100),
        F("role", "岗位角色", type="multiselect", width=150,
          options=_labels(Personnel.ROLE_LABELS)),
        F("region_name", "所属区域", width=110),
        F("office_name", "所属办事处", width=110),
        F("phone", "手机号码", width=120),
        F("email", "邮箱", width=160, column=False),
        F("work_status", "在职状态", type="select", options=STATUS_WORK,
          width=90, default="active"),
        F("hire_date", "入职日期", type="date", width=110),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="office", title="办事处", model=Office, custom=True,
    fields=[
        F("name", "办事处名称", required=True, width=160),
        F("leader_name", "负责人", type="ref", ref="personnel", width=110),
        F("city", "城市", width=100),
        F("address", "地址", width=200),
        F("phone", "联系电话", width=130),
        F("status", "状态", type="select", options=STATUS_ACTIVE, width=90,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="region", title="区域", model=Region, custom=True,
    fields=[
        F("name", "区域名称", required=True, width=140),
        F("leader_name", "区域负责人", type="ref", ref="personnel", width=110),
        F("status", "状态", type="select", options=STATUS_ACTIVE, width=90,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="transfer", title="调派记录", model=TransferRecord, custom=True,
    add=False, edit=False, delete=False,
    fields=[
        F("personnel_name", "人员", readonly=True, width=100),
        F("old_region_name", "原区域", width=110),
        F("new_region_name", "新区域", width=110),
        F("old_office_name", "原办事处", width=110),
        F("new_office_name", "新办事处", width=110),
        F("old_role", "原岗位", column=False, width=120),
        F("new_role", "新岗位", column=False, width=120),
        F("reason", "调派原因", type="textarea", width=220),
        F("operator", "登记人", form=False, width=100),
        F("created_at", "调派时间", type="datetime", form=False, width=140),
    ]))

_reg(Module(
    key="anomaly", title="异常记录", model=AnomalyRecord, auto_code="anomaly",
    custom=True, order_by="-report_time",
    fields=[
        F("code", "记录编号", width=120),
        F("anomaly_type", "异常类型", type="select", width=100,
          options=_labels(AnomalyRecord.TYPE_LABELS), default="abnormal_repair"),
        F("station", "车站", width=140),
        F("office", "办事处", width=110),
        F("customer_nature", "客户性质", type="select", width=90, column=False,
          options=[("大包", "大包"), ("小包", "小包"), ("其他", "其他")]),
        F("equipment_model", "设备型号", width=130),
        F("equipment_code", "设备编号", width=110, column=False),
        F("fault_desc", "故障现象/描述", type="textarea", width=220),
        F("report_time", "报修时间", type="datetime", width=140),
        F("arrive_time", "到达时间", type="datetime", width=140, column=False),
        F("engineer", "处理工程师", type="ref", ref="personnel", width=110),
        F("unfinished_reason", "未完成原因/异常原因", type="textarea", width=200),
        F("result_remark", "处理结果/备注", type="textarea", column=False),
        F("completed_time", "完成修复时间", type="datetime", width=140,
          no_default=True),
        F("remind_enabled", "是否提醒", type="switch", width=80, column=False),
        F("remind_time", "提醒时间", type="datetime", width=140, column=False),
        F("status", "状态", type="select", width=90, default="open",
          options=_labels(AnomalyRecord.STATUS_LABELS)),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="task", title="任务", model=Task, auto_code="task", custom=True,
    order_by="-task_time",
    fields=[
        F("code", "任务编号", width=120),
        F("title", "任务标题", required=True, width=220),
        F("content", "任务内容", type="textarea", width=240),
        F("task_time", "任务时间", type="datetime", width=140),
        F("owner_name", "负责人", type="ref", ref="personnel", width=100),
        F("customer_name", "关联客户", type="ref", ref="customer", width=160,
          column=False),
        F("equipment_name", "关联设备", width=150, column=False),
        F("remind_enabled", "是否提醒", type="switch", width=80, column=False),
        F("remind_time", "提醒时间", type="datetime", width=140, column=False),
        F("status", "状态", type="select", width=90, default="open",
          options=_labels(Task.STATUS_LABELS)),
        F("completed_time", "完成任务时间", type="datetime", width=140,
          no_default=True),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="printing_expense", title="打印费用", model=PrintingExpense,
    custom=True, order_by="-expense_date",
    fields=[
        F("expense_date", "日期", type="date", width=110),
        F("project_name", "项目名称", required=True, width=180),
        F("content", "内容", width=200),
        F("quantity", "数量", type="int", width=80),
        F("unit_price", "单价", type="number", money=True, width=90),
        F("total", "合计", type="number", money=True, width=100),
        F("person", "负责人", width=90, default="谭枭雄"),
        F("status", "状态", type="select", width=90, default="unreimbursed",
          options=STATUS_REIMBURSE),
        F("reimburse_time", "报销时间", type="datetime", width=140,
          no_default=True),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="print_factory_expense", title="印刷厂费用", model=PrintFactoryExpense,
    custom=True, order_by="-expense_date",
    fields=[
        F("expense_date", "日期", type="date", width=110),
        F("project_name", "项目名称", required=True, width=180),
        F("print_content", "印刷内容", type="textarea", width=200),
        F("quantity", "定做数量", type="int", width=90),
        F("start_no", "开始编号", width=100),
        F("end_no", "结尾编号", width=100),
        F("requirement", "要求", type="textarea", column=False, width=220,
          default="包装外面需贴名称及编号开始结束号"),
        F("amount", "金额", type="number", money=True, width=100),
        F("status", "状态", type="select", width=90, default="unreimbursed",
          options=STATUS_REIMBURSE),
        F("reimburse_time", "报销时间", type="datetime", width=140,
          no_default=True),
        F("remark", "备注", type="textarea", column=False,
          default="三联  需要编号  位置 表左上"),
    ]))

_reg(Module(
    key="other_expense", title="其他费用", model=OtherExpense,
    custom=True, order_by="-expense_date",
    fields=[
        F("expense_date", "日期", type="date", width=110),
        F("project_name", "项目名称", required=True, width=180),
        F("content", "报销内容", type="textarea", width=220),
        F("amount", "金额", type="number", money=True, width=100),
        F("status", "状态", type="select", width=90, default="unreimbursed",
          options=STATUS_REIMBURSE),
        F("reimburse_time", "报销时间", type="datetime", width=140,
          no_default=True),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="logistics", title="快运管理", model=Logistics, custom=True,
    order_by="-expense_date",
    fields=[
        F("expense_date", "日期", type="date", width=110),
        F("project_name", "项目名称", required=True, width=180),
        F("item_content", "物品内容", width=180),
        F("express_address", "收货地址", width=200),
        F("tracking_no", "快递单号", width=150),
        F("pay_type", "付款方式", type="select", width=90, default="self",
          options=_labels(Logistics.PAY_TYPE_LABELS)),
        F("status", "状态", type="select", width=90, default="pending",
          options=_labels(Logistics.STATUS_LABELS)),
        F("remark", "备注", type="textarea", column=False),
    ]))

_reg(Module(
    key="contract_template", title="合同模板", model=ContractTemplate,
    custom=True,
    fields=[
        F("name", "模板名称", required=True, width=200),
        F("years", "年限", type="int", width=80, default=1),
        F("status", "状态", type="select", options=STATUS_ACTIVE, width=90,
          default="active"),
        F("remark", "备注", type="textarea", column=False),
    ]))

# 支持自定义扩展字段的模块（与旧版设置页下拉一致）
CUSTOM_FIELD_MODULES = [
    ("equipment", "设备台账"), ("customer", "客户单位"), ("station", "车站"),
    ("contract", "合同管理"), ("anomaly", "异常记录"), ("task", "任务管理"),
    ("personnel", "人员档案"), ("region", "区域"), ("office", "办事处"),
    ("printing_expense", "打印费用"), ("print_factory_expense", "印刷厂费用"),
    ("other_expense", "其他费用"), ("logistics", "物流快递"),
    ("transfer", "调派记录"), ("contract_node", "履约节点"),
]

_reg(Module(
    key="custom_field_def", title="自定义字段", model=CustomFieldDef,
    can_import=False, can_print=False, attachments=False,
    fields=[
        F("module", "所属模块", type="select", required=True, width=150,
          no_default=True, options=CUSTOM_FIELD_MODULES),
        F("field_key", "字段键名", required=True, width=120),
        F("field_label", "字段标签", required=True, width=140),
        F("field_type", "字段类型", type="select", width=110, default="text",
          options=[("text", "单行文本"), ("number", "数字"), ("date", "日期"),
                   ("choice", "下拉选择"), ("switch", "开关")]),
        F("options", "选项(JSON)", width=200, column=False,
          default='[["值1","标签1"]]'),
        F("required", "必填", type="switch", width=70, default=False),
        F("show_in_list", "列表显示", type="switch", width=90, default=True),
        F("sort_order", "排序", type="int", width=70, default=0),
        F("remark", "备注", type="textarea", column=False),
    ]))

# 导航结构：分组 → 模块（tab 可为多个模块）
NAV = [
    {"key": "todo", "title": "待办中心", "icon": "List"},
    {"key": "contracts", "title": "合同管理", "icon": "Document",
     "tabs": [("contract", "合同台账"), ("contract_node", "履约节点")]},
    {"key": "customers", "title": "客户管理", "icon": "OfficeBuilding",
     "tabs": [("customer", "客户单位"), ("station", "车站档案")]},
    {"key": "equipment", "title": "设备台账", "icon": "Cpu",
     "tabs": [("equipment", "设备台账")]},
    {"key": "org", "title": "组织与人员", "icon": "User",
     "tabs": [("office", "办事处"), ("personnel", "人员档案"),
              ("region", "区域"), ("transfer", "调派记录")]},
    {"key": "anomalies", "title": "异常管理", "icon": "Warning",
     "tabs": [("anomaly", "异常记录")]},
    {"key": "tasks", "title": "任务管理", "icon": "Tickets",
     "tabs": [("task", "任务")]},
    {"key": "reimbursement", "title": "报销管理", "icon": "Money",
     "tabs": [("printing_expense", "打印费用"),
              ("print_factory_expense", "印刷厂费用"),
              ("other_expense", "其他费用")]},
    {"key": "logistics", "title": "快运管理", "icon": "Van",
     "tabs": [("logistics", "快运管理")]},
    {"key": "logs", "title": "操作日志", "icon": "Clock"},
    {"key": "settings", "title": "系统设置", "icon": "Setting"},
]

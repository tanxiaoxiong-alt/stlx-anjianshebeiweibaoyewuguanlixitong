"""Peewee 数据模型（与 database/schema.sql 保持一致）"""
import datetime
from peewee import (
    SqliteDatabase, Model, AutoField, CharField, TextField, IntegerField,
    FloatField, BooleanField, DateTimeField, DateField, ForeignKeyField,
    DeferredForeignKey,
)
from app.paths import DB_PATH

# WAL + busy_timeout：Win 桌面版与网页版同时运行时共用同一数据库文件，
# 一写多读互不阻塞；写冲突时最多等待 5 秒而非直接 "database is locked"
db = SqliteDatabase(DB_PATH, pragmas={
    "foreign_keys": 1, "journal_mode": "wal", "busy_timeout": 5000})


class BaseModel(Model):
    class Meta:
        database = db

    created_at = DateTimeField(default=datetime.datetime.now)
    updated_at = DateTimeField(default=datetime.datetime.now)

    def save(self, *args, **kwargs):
        self.updated_at = datetime.datetime.now()
        return super().save(*args, **kwargs)

    @classmethod
    def active(cls):
        """启用/有效的记录（供下拉选择）"""
        return cls.select()


# ---------- 组织架构 ----------
class Region(BaseModel):
    name = CharField(unique=True)
    leader_name = CharField(default="")      # 区域负责人
    status = CharField(default="active")  # active / disabled
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name


class Personnel(BaseModel):
    ROLE_REGION_MANAGER = "region_manager"
    ROLE_OFFICE_LEADER = "office_leader"
    ROLE_ENGINEER = "engineer"
    ROLE_SENIOR_ENGINEER = "senior_engineer"
    ROLE_OTHER = "other"
    ROLE_LABELS = {
        "region_manager": "区域经理",
        "office_leader": "办事处负责人",
        "engineer": "维修工程师",
        "senior_engineer": "专岗工程师",
        "other": "其他（小匠）",
    }

    name = CharField()
    emp_no = CharField(unique=True)
    role = CharField(default="engineer")
    region_name = CharField(default="")   # 所属区域（独立文本，不关联 Region 表）
    office_name = CharField(default="")   # 所属办事处（独立文本，不关联 Office 表）
    phone = CharField()
    email = CharField(default="")
    work_status = CharField(default="active")  # active / resigned / disabled
    hire_date = DateField(null=True)
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name

    def role_label(self):
        if not self.role:
            return "-"
        parts = [self.ROLE_LABELS.get(x, x) for x in str(self.role).split(",") if x]
        return "、".join(parts) or self.role


class Office(BaseModel):
    name = CharField(unique=True)
    leader_name = CharField(default="")      # 办事处负责人
    city = CharField(default="")
    address = CharField(default="")
    phone = CharField(default="")
    status = CharField(default="active")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name


# ---------- 客户与设备 ----------
class Customer(BaseModel):
    code = CharField(unique=True)
    name = CharField()
    nature = CharField(default="")  # 大包 / 小包
    contact = CharField(default="")
    phone = CharField(default="")
    address = CharField(default="")
    status = CharField(default="active")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name


class Station(BaseModel):
    """车站档案：独立表，不再关联客户"""
    name = CharField()
    customer_name = CharField(default="")   # 客户名称（独立文本，不关联 Customer 表）
    address = CharField(default="")
    contact = CharField(default="")
    phone = CharField(default="")
    status = CharField(default="active")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name


class Equipment(BaseModel):
    RUN_LABELS = {"in_use": "在用", "repairing": "维修中", "stopped": "停用"}

    code = CharField(unique=True)  # 设备自身标号，手工录入
    model = CharField()
    customer_name = CharField(default="")   # 所属客户（独立文本，不关联 Customer 表）
    station_name = CharField(default="")    # 所属车站（独立文本，不关联 Station 表）
    location = CharField(default="")        # 设备位置
    install_date = DateField(null=True)
    run_status = CharField(default="in_use")
    status = CharField(default="active")  # 档案启用/停用
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return f"{self.model}({self.code})"


# ---------- 合同与履约节点 ----------
class ContractTemplate(BaseModel):
    name = CharField(unique=True)
    years = IntegerField(default=1)
    status = CharField(default="active")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return self.name


class TemplateNode(BaseModel):
    NODE_TYPES = ["payment", "inspection", "maintenance", "training"]
    CYCLES = ["once", "weekly", "monthly", "quarterly", "half_year", "yearly"]

    template = ForeignKeyField(ContractTemplate, backref="nodes")
    node_name = CharField()
    node_type = CharField()
    cycle = CharField(default="once")
    first_due_offset = IntegerField(default=0)
    advance_remind_days = IntegerField(default=3)
    sort_no = IntegerField(default=0)
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


class Contract(BaseModel):
    STATUS_LABELS = {"normal": "正常", "expired": "已到期", "terminated": "已终止"}

    code = CharField(unique=True)
    name = CharField()
    customer_name = CharField(default="")   # 客户单位（独立文本，不关联 Customer 表）
    template = ForeignKeyField(ContractTemplate, null=True)
    party_a = CharField(default="")
    party_b = CharField(default="北京舜天龙兴信息技术有限公司")
    amount = FloatField(default=0)
    effective_date = DateField()
    expire_date = DateField()
    region_name = CharField(default="")     # 履约区域（独立文本，不关联 Region 表）
    owner_name = CharField(default="")      # 合同负责人（独立文本，不关联 Personnel 表）
    status = CharField(default="normal")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）

    def __str__(self):
        return f"{self.name}({self.code})"


class ContractNode(BaseModel):
    NODE_TYPE_LABELS = {
        "payment": "付款", "inspection": "巡检",
        "maintenance": "保养", "training": "培训",
    }
    CYCLE_LABELS = {
        "once": "一次性", "weekly": "每周", "monthly": "每月",
        "quarterly": "每季度", "half_year": "每半年", "yearly": "每年",
    }
    STATUS_LABELS = {"not_due": "未到期", "pending": "待完成", "completed": "已完成"}
    CYCLE_FLAG_LABELS = {"normal": "正常", "paused": "暂停", "terminated": "终止"}

    node_no = CharField(unique=True)
    contract = ForeignKeyField(Contract, backref="nodes", on_delete='CASCADE')
    template_node = ForeignKeyField(TemplateNode, null=True)
    parent = ForeignKeyField("self", null=True)
    node_name = CharField()
    node_type = CharField()
    cycle = CharField(default="once")
    equipment_name = CharField(default="")   # 关联设备（独立文本，不关联 Equipment 表）
    due_date = DateField()
    advance_remind_days = IntegerField(default=3)
    owner_name = CharField(default="")       # 责任人（独立文本，不关联 Personnel 表）
    office_name = CharField(default="")      # 办事处（独立文本，不关联 Office 表）
    region_name = CharField(default="")      # 履约区域（独立文本，不关联 Region 表）
    pay_amount = FloatField(null=True)
    pay_status = CharField(default="unpaid")
    status = CharField(default="pending")
    cycle_flag = CharField(default="normal")
    completed_at = DateTimeField(null=True)
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


# ---------- 异常与任务 ----------
class AnomalyRecord(BaseModel):
    TYPE_LABELS = {"timeout": "超时", "abnormal_repair": "异常维修"}
    STATUS_LABELS = {"open": "未处理", "processing": "处理中", "done": "已完成"}

    code = CharField(unique=True)
    anomaly_type = CharField(default="timeout")
    station = CharField(default="")    # 车站（独立文本字段，不再关联 Station 表）
    office = CharField(default="")     # 办事处（独立文本字段，不再关联 Office 表）
    customer_nature = CharField(default="")
    equipment_model = CharField(default="")
    equipment_code = CharField(default="")
    fault_desc = TextField(default="")
    report_time = DateTimeField()
    arrive_time = DateTimeField(null=True)
    engineer = CharField(default="")   # 处理工程师（独立文本字段，不再关联 Personnel 表）
    unfinished_reason = TextField(default="")
    result_remark = TextField(default="")
    completed_time = DateTimeField(null=True)   # 完成修复时间
    remind_enabled = BooleanField(default=False)
    remind_time = DateTimeField(null=True)
    status = CharField(default="open")
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


class Task(BaseModel):
    STATUS_LABELS = {"open": "未处理", "processing": "处理中", "done": "已完成"}

    code = CharField(unique=True)
    title = CharField()
    content = TextField(default="")
    task_time = DateTimeField()
    owner_name = CharField(default="")   # 负责人（独立文本，不关联 Personnel 表）
    customer_name = CharField(default="") # 关联客户（独立文本，不关联 Customer 表）
    equipment_name = CharField(default="") # 关联设备（独立文本，不关联 Equipment 表）
    remind_enabled = BooleanField(default=False)
    remind_time = DateTimeField(null=True)
    status = CharField(default="open")
    completed_time = DateTimeField(null=True)  # 完成任务时间（状态变已完成时自动记录）
    remark = TextField(default="")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


# ---------- 报销与物流 ----------
class PrintingExpense(BaseModel):
    """打印费用报销（合计 = 数量 × 单价，保存时自动计算）"""

    STATUS_LABELS = {"unreimbursed": "未报销", "reimbursed": "已报销"}

    expense_date = DateField()
    project_name = CharField(default="")   # 项目名称
    content = TextField(default="")        # 内容
    quantity = IntegerField(default=0)     # 数量
    unit_price = FloatField(default=0)     # 单价
    total = FloatField(default=0)           # 合计
    person = CharField(default="谭枭雄")    # 负责人
    remark = TextField(default="")
    status = CharField(default="unreimbursed")
    reimburse_time = DateTimeField(null=True)  # 标记为已报销时自动记录
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


class PrintFactoryExpense(BaseModel):
    """印刷厂费用报销"""

    STATUS_LABELS = {"unreimbursed": "未报销", "reimbursed": "已报销"}

    expense_date = DateField()
    project_name = CharField(default="")   # 项目名称
    print_content = TextField(default="")  # 印刷内容
    quantity = IntegerField(default=0)     # 定做数量
    start_no = CharField(default="")        # 开始编号
    end_no = CharField(default="")          # 结尾编号
    requirement = TextField(default="")    # 要求
    amount = FloatField(default=0)         # 金额
    remark = TextField(default="")
    status = CharField(default="unreimbursed")
    reimburse_time = DateTimeField(null=True)  # 标记为已报销时自动记录
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


class OtherExpense(BaseModel):
    """其他费用报销"""

    STATUS_LABELS = {"unreimbursed": "未报销", "reimbursed": "已报销"}

    expense_date = DateField()
    project_name = CharField(default="")   # 项目名称
    content = TextField(default="")        # 报销内容
    amount = FloatField(default=0)         # 金额
    remark = TextField(default="")
    status = CharField(default="unreimbursed")
    reimburse_time = DateTimeField(null=True)  # 标记为已报销时自动记录
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


class Logistics(BaseModel):
    """快运管理"""

    STATUS_LABELS = {"pending": "待处理", "processed": "已处理"}
    PAY_TYPE_LABELS = {"self": "自费", "monthly": "月结"}

    expense_date = DateField()
    project_name = CharField(default="")       # 项目名称
    item_content = CharField(default="")       # 物品内容
    tracking_no = CharField(default="")        # 快递单号
    express_address = CharField(default="")    # 收货地址
    pay_type = CharField(default="self")       # 付款方式：自费 / 月结
    remark = TextField(default="")
    status = CharField(default="pending")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON）


# ---------- 系统支撑 ----------
class Attachment(BaseModel):
    BIZ_TYPES = ["contract", "contract_node", "equipment", "personnel", "anomaly",
                 "task", "printing_expense", "print_factory_expense",
                 "other_expense", "logistics"]

    biz_type = CharField()
    biz_id = IntegerField()
    file_name = CharField()
    file_path = CharField()
    file_size = IntegerField(default=0)


class NumberRule(BaseModel):
    biz_type = CharField(unique=True)
    prefix = CharField()
    date_format = CharField(default="YYYYMMDD")
    seq_start = IntegerField(default=1)
    current_seq = IntegerField(default=0)


class SysConfig(BaseModel):
    key = CharField(primary_key=True)
    value = TextField(default="")
    remark = TextField(default="")

    @classmethod
    def get_value(cls, key, default=""):
        row = cls.get_or_none(cls.key == key)
        return row.value if row else default

    @classmethod
    def set_value(cls, key, value, remark=""):
        row = cls.get_or_none(cls.key == key)
        if row:
            row.value = value
            row.save()
        else:
            cls.create(key=key, value=value, remark=remark)


class OperationLog(BaseModel):
    module = CharField()
    biz_type = CharField(default="")
    biz_id = IntegerField(null=True)
    action = CharField()
    detail = TextField(default="")
    operator = CharField(default="本机使用人")


class TransferRecord(BaseModel):
    personnel_id = IntegerField(null=True)   # 仅记录人员 ID，不关联 Personnel 表
    old_office_name = CharField(default="")   # 变更前办事处（文本，不关联 Office 表）
    new_office_name = CharField(default="")   # 变更后办事处（文本，不关联 Office 表）
    old_region_name = CharField(default="")   # 变更前区域（文本，不关联 Region 表）
    new_region_name = CharField(default="")   # 变更后区域（文本，不关联 Region 表）
    old_role = CharField(default="")
    new_role = CharField(default="")
    reason = TextField(default="")
    operator = CharField(default="本机使用人")
    custom_data = TextField(default="{}")    # 自定义字段值（JSON')


# ---------- 自定义字段定义 ----------
class CustomFieldDef(BaseModel):
    """自定义字段定义：每个业务模块可扩展任意字段"""
    module = CharField()            # 所属模块：equipment/contracts/customers/...
    field_key = CharField()         # 字段键名，如 custom_1
    field_label = CharField()       # 字段标签，如 "设备责任人"
    field_type = CharField(default="text")  # text/number/date/choice/switch
    options = TextField(default="")   # choice 类型的选项 JSON：[["v1","标签1"],...]
    required = BooleanField(default=False)  # 是否必填
    show_in_list = BooleanField(default=True)  # 是否在表格列表中显示
    sort_order = IntegerField(default=0)      # 排序
    remark = TextField(default="")

    class Meta:
        indexes = ((("module", "field_key"), True),)  # 唯一索引

    def __str__(self):
        return f"{self.module}.{self.field_key} ({self.field_label})"


class RowMark(BaseModel):
    """记录行颜色标记（右键菜单设置）：module 为 CRUD 模块名或 todo:{来源}"""
    module = CharField()
    biz_id = IntegerField()
    color = CharField()      # ROW_MARK_COLORS 中的 key

    class Meta:
        indexes = ((("module", "biz_id"), True),)


ALL_TABLES = [
    Region, Personnel, Office, Customer, Station, Equipment,
    ContractTemplate, TemplateNode, Contract, ContractNode,
    AnomalyRecord, Task, Attachment, NumberRule, SysConfig, OperationLog,
    TransferRecord, PrintingExpense, PrintFactoryExpense, OtherExpense,
    Logistics, CustomFieldDef, RowMark,
]


def init_db():
    db.connect(reuse_if_open=True)
    db.create_tables(ALL_TABLES)
    _migrate()
    _seed()
    if not db.is_closed():
        db.close()


def _migrate():
    """为旧库补充新增列（SQLite 增量迁移，按模型实际表名）"""
    plan = [(Equipment, "location", "VARCHAR(255) NOT NULL DEFAULT ''"),
                 (Equipment, "station_id", "INTEGER"), (Contract, "station_id", "INTEGER"),
                 (Contract, "region_id", "INTEGER"), (ContractNode, "region_id", "INTEGER"),
                 (Region, "leader_id", "INTEGER"),
                 (Region, "leader_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
                 (Office, "leader_name", "VARCHAR(255) NOT NULL DEFAULT ''"),
                 (Logistics, "sender_address", "VARCHAR(255) NOT NULL DEFAULT ''"),
                 (Task, "completed_time", "DATETIME"),
                 (PrintingExpense, "content", "TEXT NOT NULL DEFAULT ''")]
    # 为所有业务表添加 custom_data 列（自定义字段值存储）
    custom_data_models = [
        Region, Personnel, Office, Customer, Station, Equipment,
        ContractTemplate, TemplateNode, Contract, ContractNode,
        AnomalyRecord, Task, TransferRecord, PrintingExpense,
        PrintFactoryExpense, OtherExpense, Logistics,
    ]
    for model in custom_data_models:
        table = model._meta.table_name
        cols = {r[1] for r in db.execute_sql(f"PRAGMA table_info({table})").fetchall()}
        if cols and "custom_data" not in cols:
            db.execute_sql(f"ALTER TABLE {table} ADD COLUMN custom_data TEXT DEFAULT '{{}}'")
    for model, col, coltype in plan:
        table = model._meta.table_name
        cols = {r[1] for r in db.execute_sql(f"PRAGMA table_info({table})").fetchall()}
        if cols and col not in cols:
            db.execute_sql(f"ALTER TABLE {table} ADD COLUMN {col} {coltype}")
    # 物流：发货地址 → 快递单号（重命名列，保留历史数据）
    logistics_table = Logistics._meta.table_name
    logistics_cols = {r[1] for r in
                      db.execute_sql(f"PRAGMA table_info({logistics_table})").fetchall()}
    if "sender_address" in logistics_cols and "tracking_no" not in logistics_cols:
        try:
            db.execute_sql(
                f"ALTER TABLE {logistics_table} "
                "RENAME COLUMN sender_address TO tracking_no")
        except Exception:
            db.execute_sql(
                f"ALTER TABLE {logistics_table} ADD COLUMN tracking_no "
                "VARCHAR(255) NOT NULL DEFAULT ''")


def _seed():
    if NumberRule.select().count() == 0:
        for biz, prefix in [("contract", "HT"), ("customer", "KH"), ("node", "JD"),
                            ("anomaly", "YC"), ("task", "RW")]:
            NumberRule.create(biz_type=biz, prefix=prefix)

    from app.services.helpers import hash_password
    defaults = [
        ("todo.threshold_days", "3", "合同节点提前N天纳入待办中心"),
        ("alarm.enabled", "1", "闹铃提醒总开关"),
        ("node.default_advance", "3", "新增节点默认提前提醒天数"),
        ("app.autostart", "0", "开机启动"),
        ("app.tray", "1", "托盘常驻"),
        ("app.theme", "system", "主题风格 light/dark/system"),
        ("app.db_password", "Nas1584131421", "数据库/备份加密密码"),
        ("app.login_secret", "", "Authenticator 动态验证密钥（TOTP，加密存储）；为空时使用初始密码"),
        ("app.login_password", hash_password("123456"), "初始登录密码 123456（绑定动态密钥后不再使用）"),
        ("backup.dir", "", "备份目录"),
        ("backup.auto_enabled", "0", "自动备份开关"),
        ("backup.auto_cycle", "daily", "自动备份周期 daily/weekly"),
        ("backup.keep_count", "10", "备份保留份数"),
        ("backup.last_time", "", "上次备份时间"),
    ]
    for k, v, r in defaults:
        SysConfig.get_or_create(key=k, defaults={"value": v, "remark": r})

    # 旧库迁移：原先内置的演示密钥视为「未绑定」，允许用初始密码登录
    from app.services.helpers import decrypt_secret
    stored_secret = SysConfig.get_value("app.login_secret", "")
    if stored_secret and decrypt_secret(stored_secret) == "JBSWY3DPEHPK3PXP":
        SysConfig.set_value("app.login_secret", "")

    if ContractTemplate.select().count() == 0:
        t1 = ContractTemplate.create(name="一年期维保模板", years=1)
        t3 = ContractTemplate.create(name="三年期维保模板", years=3)
        for tpl in (t1, t3):
            TemplateNode.create(template=tpl, node_name="首次付款", node_type="payment",
                                cycle="quarterly" if tpl.years == 3 else "once",
                                first_due_offset=15, advance_remind_days=7, sort_no=1)
            TemplateNode.create(template=tpl, node_name="月度巡检", node_type="inspection",
                                cycle="monthly", first_due_offset=30, advance_remind_days=3, sort_no=2)
            TemplateNode.create(template=tpl, node_name="半年度保养", node_type="maintenance",
                                cycle="half_year", first_due_offset=180, advance_remind_days=5, sort_no=3)
            TemplateNode.create(template=tpl, node_name="年度复训", node_type="training",
                                cycle="yearly", first_due_offset=365, advance_remind_days=15, sort_no=4)
-- =============================================================
-- 安检维保业务管理系统 数据库表结构
-- 数据库：SQLite（单文件，零部署）
-- 设计依据：《安检维保业务管理系统需求说明书》V1.0
-- 约定：
--   * 所有表主键为自增 id；created_at / updated_at 为记录创建与更新时间
--   * 枚举字段使用 TEXT + CHECK 约束，避免魔法数字
--   * 停用类操作通过 status 字段软停用，不做物理删除为主
--   * 附件统一存业务附件表，数据库仅保存相对路径
-- =============================================================

PRAGMA foreign_keys = ON;

-- -------------------------------------------------------------
-- 1. 区域（公司 → 区域 → 办事处 三级组织架构的第一层）
-- -------------------------------------------------------------
CREATE TABLE region (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,                -- 区域名称
    leader_id   INTEGER REFERENCES personnel(id),      -- 区域负责人（区域经理）
    status      TEXT    NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','disabled')),  -- 启用/停用
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 2. 办事处（第三级组织，负责人关联人员表）
-- -------------------------------------------------------------
CREATE TABLE office (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,                -- 办事处全称
    region_id   INTEGER NOT NULL REFERENCES region(id), -- 所属区域
    city        TEXT,                                   -- 所在城市
    leader_id   INTEGER REFERENCES personnel(id),       -- 办事处负责人（人员档案选取，后置外键）
    address     TEXT,                                   -- 办公地址
    phone       TEXT,                                   -- 联系电话
    status      TEXT    NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','disabled')),
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 3. 客户档案（客户单位 / 车站）
-- -------------------------------------------------------------
CREATE TABLE customer (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT    NOT NULL UNIQUE,                -- 客户编号（按编号规则自动生成）
    name        TEXT    NOT NULL,                       -- 客户名称 / 车站名称
    nature      TEXT,                                   -- 客户性质：大包 / 小包 等
    contact     TEXT,                                   -- 客户方联系人
    phone       TEXT,                                   -- 客户方联系电话
    address     TEXT,                                   -- 详细地址
    status      TEXT    NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','disabled')),
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 4. 人员档案（区域经理 / 办事处负责人 / 维修工程师）
--    责任人、负责人均从此表选取
-- -------------------------------------------------------------
CREATE TABLE personnel (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,                       -- 姓名
    emp_no      TEXT    NOT NULL UNIQUE,                -- 工号（系统内唯一）
    role        TEXT    NOT NULL DEFAULT 'engineer',
                -- 岗位角色，支持多选逗号分隔：region_manager / office_leader / engineer
    region_id   INTEGER REFERENCES region(id),          -- 所属区域
    office_id   INTEGER REFERENCES office(id),          -- 所属办事处
    phone       TEXT    NOT NULL,                       -- 手机号码（必填，支持检索）
    email       TEXT,                                   -- 工作邮箱
    work_status TEXT    NOT NULL DEFAULT 'active'
                        CHECK (work_status IN ('active','resigned','disabled')),
                        -- 在职状态：在职 / 离职 / 停用
    hire_date   TEXT,                                   -- 入职日期（YYYY-MM-DD）
    remark      TEXT,                                   -- 专长、资质等补充信息
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- 办事处负责人外键依赖 personnel，需在建表后补加
CREATE INDEX idx_office_region   ON office(region_id);
CREATE INDEX idx_office_leader   ON office(leader_id);
CREATE INDEX idx_personnel_role  ON personnel(role, work_status);
CREATE INDEX idx_personnel_phone ON personnel(phone);

-- -------------------------------------------------------------
-- 5. 人员调派记录（跨办事处调动 / 岗位调整，调派留痕可追溯）
-- -------------------------------------------------------------
CREATE TABLE transfer_record (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    personnel_id    INTEGER NOT NULL REFERENCES personnel(id),
    old_office_id   INTEGER REFERENCES office(id),      -- 原办事处
    old_role        TEXT,                               -- 原岗位角色
    new_office_id   INTEGER REFERENCES office(id),      -- 新办事处
    new_role        TEXT,                               -- 新岗位角色
    reason          TEXT,                               -- 调派原因
    operator        TEXT,                               -- 操作人
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_transfer_person ON transfer_record(personnel_id, created_at);

-- -------------------------------------------------------------
-- 6. 合同模板（按合同年限区分，预设节点类型与周期）
-- -------------------------------------------------------------
CREATE TABLE contract_template (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE,                -- 模板名称，如“一年期维保模板”
    years       INTEGER NOT NULL,                       -- 合同年限（1 / 3 ...）
    status      TEXT    NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','disabled')),
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 7. 模板节点配置（模板内预设的履约节点生成规则）
--    node_type：payment 付款 / inspection 巡检 / maintenance 保养 / training 培训
--    cycle   ：once 一次性 / weekly 每周 / monthly 每月 / quarterly 每季度
--              / half_year 每半年 / yearly 每年
--    first_due_offset：合同生效日后第 N 天生成首期节点
-- -------------------------------------------------------------
CREATE TABLE template_node (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    template_id         INTEGER NOT NULL REFERENCES contract_template(id),
    node_name           TEXT    NOT NULL,               -- 节点名称，如“季度巡检”
    node_type           TEXT    NOT NULL
                        CHECK (node_type IN ('payment','inspection','maintenance','training')),
    cycle               TEXT    NOT NULL DEFAULT 'once'
                        CHECK (cycle IN ('once','weekly','monthly','quarterly','half_year','yearly')),
    first_due_offset    INTEGER NOT NULL DEFAULT 0,     -- 首期节点距合同生效日的天数
    advance_remind_days INTEGER NOT NULL DEFAULT 3,     -- 默认提前提醒天数
    sort_no             INTEGER NOT NULL DEFAULT 0,     -- 展示顺序
    remark              TEXT
);

CREATE INDEX idx_template_node_tpl ON template_node(template_id);

-- -------------------------------------------------------------
-- 8. 合同档案
-- -------------------------------------------------------------
CREATE TABLE contract (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT    NOT NULL UNIQUE,            -- 合同编号（自动生成，唯一）
    name            TEXT    NOT NULL,                   -- 合同名称
    customer_id     INTEGER NOT NULL REFERENCES customer(id),   -- 客户单位
    station_id      INTEGER REFERENCES station(id),     -- 车站（选客户后联动选择）
    template_id     INTEGER REFERENCES contract_template(id),   -- 使用的模板
    party_a         TEXT,                               -- 甲方（客户单位）
    party_b         TEXT DEFAULT '北京舜天龙兴信息技术有限公司',  -- 乙方（默认本公司）
    amount          REAL    NOT NULL DEFAULT 0,         -- 合同总金额
    effective_date  TEXT    NOT NULL,                   -- 生效日期（YYYY-MM-DD）
    expire_date     TEXT    NOT NULL,                   -- 到期日期（周期节点生成上限）
    region_id       INTEGER REFERENCES region(id),      -- 履约区域
    office_id       INTEGER REFERENCES office(id),      -- 履约办事处（旧字段，已弃用）
    owner_id        INTEGER REFERENCES personnel(id),   -- 合同负责人
    status          TEXT    NOT NULL DEFAULT 'normal'
                    CHECK (status IN ('normal','expired','terminated')),
                    -- 合同状态：正常 / 已到期 / 已终止
    remark          TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CHECK (expire_date >= effective_date)               -- 到期日不得早于生效日
);

CREATE INDEX idx_contract_customer ON contract(customer_id);
CREATE INDEX idx_contract_office   ON contract(office_id);
CREATE INDEX idx_contract_owner    ON contract(owner_id);
CREATE INDEX idx_contract_expire   ON contract(expire_date, status);

-- -------------------------------------------------------------
-- 9. 合同-设备关联（一个合同可关联多台设备，多对多）
-- -------------------------------------------------------------
CREATE TABLE contract_equipment (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    contract_id     INTEGER NOT NULL REFERENCES contract(id),
    equipment_id    INTEGER NOT NULL REFERENCES equipment(id),
    UNIQUE (contract_id, equipment_id)
);

-- -------------------------------------------------------------
-- 10. 车站档案（一个客户单位下可有多个车站）
-- -------------------------------------------------------------
CREATE TABLE station (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,                       -- 车站名称
    customer_id INTEGER NOT NULL REFERENCES customer(id),
    address     TEXT,
    contact     TEXT,
    phone       TEXT,
    status      TEXT    NOT NULL DEFAULT 'active'
                CHECK (status IN ('active','disabled')),
    remark      TEXT,
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_station_customer ON station(customer_id);

-- -------------------------------------------------------------
-- 11. 设备台账（设备归属车站）
--     run_status：in_use 在用 / repairing 维修中 / stopped 停用
-- -------------------------------------------------------------
CREATE TABLE equipment (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    code            TEXT    NOT NULL UNIQUE,            -- 设备编号（设备自身标号，如铭牌/出厂编号，手工录入，唯一）
    model           TEXT    NOT NULL,                   -- 设备型号，如 BEV100100D
    customer_id     INTEGER REFERENCES customer(id),    -- 所属客户（可由车站带出）
    station_id      INTEGER REFERENCES station(id),     -- 所属车站
    install_date    TEXT,                               -- 安装/投用日期
    run_status      TEXT    NOT NULL DEFAULT 'in_use'
                    CHECK (run_status IN ('in_use','repairing','stopped')),
    status          TEXT    NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active','disabled')),    -- 档案启用/停用
    remark          TEXT,
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_equipment_customer ON equipment(customer_id);
CREATE INDEX idx_equipment_station  ON equipment(station_id);
CREATE INDEX idx_equipment_model    ON equipment(model);

-- -------------------------------------------------------------
-- 11. 履约节点（核心表）
--     status      ：not_due 未到期 / pending 待完成 / completed 已完成
--     cycle_flag  ：normal 正常 / paused 暂停 / terminated 终止
--                   （暂停、终止的周期节点不再产生提醒与下期）
--     pay_amount / pay_status：付款节点专用（当期应付金额、付款状态）
--     parent_node_id：周期节点完成后滚动生成的下期节点，指向本期
-- -------------------------------------------------------------
CREATE TABLE contract_node (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    node_no             TEXT    NOT NULL UNIQUE,        -- 节点编号（自动生成）
    contract_id         INTEGER NOT NULL REFERENCES contract(id),
    template_node_id    INTEGER REFERENCES template_node(id),  -- 来源模板节点（可追溯）
    parent_node_id      INTEGER REFERENCES contract_node(id),  -- 上期节点（循环链）
    node_name           TEXT    NOT NULL,               -- 节点名称，如“第二季度巡检”
    node_type           TEXT    NOT NULL
                        CHECK (node_type IN ('payment','inspection','maintenance','training')),
    cycle               TEXT    NOT NULL DEFAULT 'once'
                        CHECK (cycle IN ('once','weekly','monthly','quarterly','half_year','yearly')),
    equipment_id        INTEGER REFERENCES equipment(id),   -- 关联设备（默认继承合同）
    due_date            TEXT    NOT NULL,               -- 本期到期日期
    advance_remind_days INTEGER NOT NULL DEFAULT 3,     -- 提前提醒天数
    owner_id            INTEGER REFERENCES personnel(id),   -- 责任人
    office_id           INTEGER REFERENCES office(id),      -- 所属办事处（旧字段，已弃用）
    region_id           INTEGER REFERENCES region(id),      -- 履约区域（默认继承合同）
    pay_amount          REAL,                           -- 当期应付金额（付款节点）
    pay_status          TEXT    DEFAULT 'unpaid'
                        CHECK (pay_status IN ('unpaid','paid')),    -- 付款状态
    status              TEXT    NOT NULL DEFAULT 'pending'
                        CHECK (status IN ('not_due','pending','completed')),
    cycle_flag          TEXT    NOT NULL DEFAULT 'normal'
                        CHECK (cycle_flag IN ('normal','paused','terminated')),
    completed_at        TEXT,                           -- 完成确认时间
    remark              TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_node_contract  ON contract_node(contract_id, due_date);
CREATE INDEX idx_node_owner     ON contract_node(owner_id, status);
CREATE INDEX idx_node_due       ON contract_node(due_date, status, cycle_flag);
CREATE INDEX idx_node_type      ON contract_node(node_type, status);

-- -------------------------------------------------------------
-- 12. 异常记录（超时 / 异常维修台账）
--     status：open 未处理 / processing 处理中 / done 已完成
-- -------------------------------------------------------------
CREATE TABLE anomaly_record (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL UNIQUE,        -- 记录编号（自动生成）
    anomaly_type        TEXT    NOT NULL DEFAULT 'timeout'
                        CHECK (anomaly_type IN ('timeout','abnormal_repair')),
                        -- 异常类型：超时 / 异常维修（可扩展）
    contract_id         INTEGER REFERENCES contract(id),    -- 关联合同（可选）
    customer_id         INTEGER REFERENCES customer(id),    -- 客户/车站
    customer_nature     TEXT,                           -- 客户性质快照（大包/小包）
    equipment_id        INTEGER REFERENCES equipment(id),
    equipment_model     TEXT,                           -- 设备型号快照
    equipment_code      TEXT,                           -- 设备编号快照
    fault_desc          TEXT,                           -- 故障现象/描述
    report_time         TEXT    NOT NULL,               -- 报修时间（YYYY-MM-DD HH:MM）
    arrive_time         TEXT,                           -- 到达现场时间
    engineer_id         INTEGER REFERENCES personnel(id),   -- 处理工程师
    unfinished_reason   TEXT,                           -- 未完成原因/异常原因
    result_remark       TEXT,                           -- 处理结果/备注
    remind_enabled      INTEGER NOT NULL DEFAULT 0
                        CHECK (remind_enabled IN (0,1)),    -- 是否闹铃提醒
    remind_time         TEXT,                           -- 提醒时间（开启后必填）
    status              TEXT    NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open','processing','done')),
    remark              TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CHECK (remind_enabled = 0 OR remind_time IS NOT NULL)   -- 开启提醒须有提醒时间
);

CREATE INDEX idx_anomaly_status ON anomaly_record(status, remind_time);
CREATE INDEX idx_anomaly_customer ON anomaly_record(customer_id, report_time);
CREATE INDEX idx_anomaly_equipment ON anomaly_record(equipment_id);
CREATE INDEX idx_anomaly_engineer ON anomaly_record(engineer_id, status);

-- -------------------------------------------------------------
-- 13. 任务表（日常临时工作任务）
-- -------------------------------------------------------------
CREATE TABLE task (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    code                TEXT    NOT NULL UNIQUE,        -- 任务编号（自动生成）
    title               TEXT    NOT NULL,               -- 任务标题
    content             TEXT,                           -- 任务内容与要求
    task_time           TEXT    NOT NULL,               -- 计划完成/截止时间
    owner_id            INTEGER NOT NULL REFERENCES personnel(id),  -- 负责人
    customer_id         INTEGER REFERENCES customer(id),    -- 关联客户/车站（可选）
    equipment_id        INTEGER REFERENCES equipment(id),   -- 关联设备（可选）
    remind_enabled      INTEGER NOT NULL DEFAULT 0
                        CHECK (remind_enabled IN (0,1)),
    remind_time         TEXT,
    status              TEXT    NOT NULL DEFAULT 'open'
                        CHECK (status IN ('open','processing','done')),
                        -- 状态：未处理 / 处理中 / 已完成
    remark              TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    CHECK (remind_enabled = 0 OR remind_time IS NOT NULL)
);

CREATE INDEX idx_task_owner   ON task(owner_id, status);
CREATE INDEX idx_task_status  ON task(status, remind_time);
CREATE INDEX idx_task_time    ON task(task_time, status);

-- -------------------------------------------------------------
-- 14. 附件表（通用，按 biz_type + biz_id 关联到各业务记录）
--     数据库仅存相对路径，文件存本地附件目录
--     biz_type：contract 合同 / contract_node 节点 / equipment 设备
--               / personnel 人员 / anomaly 异常 / task 任务
--               / printing_expense 打印费用 / print_factory_expense 印刷厂费用
--               / other_expense 其他费用 / logistics 物流快递
-- -------------------------------------------------------------
CREATE TABLE attachment (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    biz_type    TEXT    NOT NULL,
    biz_id      INTEGER NOT NULL,
    file_name   TEXT    NOT NULL,                       -- 原始文件名
    file_path   TEXT    NOT NULL,                       -- 相对路径
    file_size   INTEGER,                                -- 字节数
    uploaded_at TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_attachment_biz ON attachment(biz_type, biz_id);

-- -------------------------------------------------------------
-- 15. 编号规则表（前缀 + 日期 + 流水号，可在软件设置中配置）
--     biz_type：contract / customer / node / anomaly / task
--     （设备编号为设备自身标号，手工录入，不走自动编号规则）
-- -------------------------------------------------------------
CREATE TABLE number_rule (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    biz_type    TEXT    NOT NULL UNIQUE,
    prefix      TEXT    NOT NULL,                       -- 编号前缀，如 HT / SB
    date_format TEXT    NOT NULL DEFAULT 'YYYYMMDD',    -- 日期段格式
    seq_start   INTEGER NOT NULL DEFAULT 1,             -- 流水号起始
    current_seq INTEGER NOT NULL DEFAULT 0,             -- 当前流水号
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 16. 系统配置表（键值对，随数据库备份恢复）
--     覆盖：开机启动、托盘常驻、启动密码、主题、待办阈值、
--           闹铃参数、备份位置、自动备份开关与周期、保留份数等
-- -------------------------------------------------------------
CREATE TABLE sys_config (
    key         TEXT    PRIMARY KEY,                    -- 配置键
    value       TEXT,                                   -- 配置值（统一存文本）
    remark      TEXT,                                   -- 配置说明
    updated_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

-- -------------------------------------------------------------
-- 17. 操作日志表（新增/修改/删除/停用/调派/导入导出留痕，只增不改）
-- -------------------------------------------------------------
CREATE TABLE operation_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    module      TEXT    NOT NULL,                       -- 模块：contract/customer/...
    biz_type    TEXT,                                   -- 业务对象类型
    biz_id      INTEGER,                                -- 业务对象 id（删除后仍留痕）
    action      TEXT    NOT NULL,                       -- 动作：create/update/delete/disable/
                                                        --       transfer/import/export/backup...
    detail      TEXT,                                   -- 操作内容摘要（JSON 或文本）
    operator    TEXT    NOT NULL DEFAULT '本机使用人',  -- 单机环境固定为使用人
    created_at  TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_log_module ON operation_log(module, created_at);
CREATE INDEX idx_log_biz    ON operation_log(biz_type, biz_id);

-- -------------------------------------------------------------
-- 18. 打印费用报销（合计 = 数量 × 单价，保存时自动计算）
--     状态：未报销 / 已报销；标记已报销时记录报销时间
-- -------------------------------------------------------------
CREATE TABLE printing_expense (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date    TEXT    NOT NULL,                       -- 日期
    project_name    TEXT,                                   -- 项目名称
    quantity        INTEGER NOT NULL DEFAULT 0,             -- 数量
    unit_price      REAL    NOT NULL DEFAULT 0,             -- 单价
    total           REAL    NOT NULL DEFAULT 0,             -- 合计（自动计算）
    person          TEXT    NOT NULL DEFAULT '谭枭雄',      -- 负责人
    remark          TEXT,
    status          TEXT    NOT NULL DEFAULT 'unreimbursed'
                    CHECK (status IN ('unreimbursed','reimbursed')),
                    -- 状态：未报销 / 已报销
    reimburse_time  TEXT,                                   -- 报销时间（标记已报销时记录）
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_printing_expense_date ON printing_expense(expense_date, status);

-- -------------------------------------------------------------
-- 19. 印刷厂费用报销（开始/结尾编号为印刷批次流水号）
--     状态：未报销 / 已报销；标记已报销时记录报销时间
-- -------------------------------------------------------------
CREATE TABLE print_factory_expense (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date    TEXT    NOT NULL,                       -- 日期
    project_name    TEXT,                                   -- 项目名称
    print_content   TEXT,                                   -- 印刷内容
    quantity        INTEGER NOT NULL DEFAULT 0,             -- 定做数量
    start_no        TEXT,                                   -- 开始编号
    end_no          TEXT,                                   -- 结尾编号
    requirement     TEXT,                                   -- 要求
    amount          REAL    NOT NULL DEFAULT 0,             -- 金额
    remark          TEXT,
    status          TEXT    NOT NULL DEFAULT 'unreimbursed'
                    CHECK (status IN ('unreimbursed','reimbursed')),
    reimburse_time  TEXT,                                   -- 报销时间（标记已报销时记录）
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_print_factory_expense_date ON print_factory_expense(expense_date, status);

-- -------------------------------------------------------------
-- 20. 其他费用报销
--     状态：未报销 / 已报销；标记已报销时记录报销时间
-- -------------------------------------------------------------
CREATE TABLE other_expense (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date    TEXT    NOT NULL,                       -- 日期
    project_name    TEXT,                                   -- 项目名称
    content         TEXT,                                   -- 报销内容
    amount          REAL    NOT NULL DEFAULT 0,             -- 金额
    remark          TEXT,
    status          TEXT    NOT NULL DEFAULT 'unreimbursed'
                    CHECK (status IN ('unreimbursed','reimbursed')),
    reimburse_time  TEXT,                                   -- 报销时间（标记已报销时记录）
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_other_expense_date ON other_expense(expense_date, status);

-- -------------------------------------------------------------
-- 21. 快运管理（付款方式：自费 / 月结；状态：待处理 / 已处理）
-- -------------------------------------------------------------
CREATE TABLE logistics (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    expense_date    TEXT    NOT NULL,                       -- 日期
    project_name    TEXT,                                   -- 项目名称
    item_content    TEXT,                                   -- 物品内容
    express_address TEXT,                                   -- 收货地址
    tracking_no     TEXT,                                   -- 快递单号
    pay_type        TEXT    NOT NULL DEFAULT 'self'
                    CHECK (pay_type IN ('self','monthly')), -- 付款方式：自费 / 月结
    remark          TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','processed')),
                    -- 状态：待处理 / 已处理
    created_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime')),
    updated_at      TEXT    NOT NULL DEFAULT (datetime('now','localtime'))
);

CREATE INDEX idx_logistics_date ON logistics(expense_date, status);

-- =============================================================
-- 初始化数据
-- =============================================================

-- 默认编号规则
INSERT INTO number_rule (biz_type, prefix, date_format, seq_start, current_seq) VALUES
    ('contract', 'HT', 'YYYYMMDD', 1, 0),
    ('customer', 'KH', 'YYYYMMDD', 1, 0),
    ('node',     'JD', 'YYYYMMDD', 1, 0),
    ('anomaly',  'YC', 'YYYYMMDD', 1, 0),
    ('task',     'RW', 'YYYYMMDD', 1, 0);

-- 默认系统配置（待办阈值默认三天，闹铃开启，浅色主题）
INSERT INTO sys_config (key, value, remark) VALUES
    ('todo.threshold_days',   '3',      '合同节点提前 N 天纳入待办中心（默认三天）'),
    ('alarm.enabled',         '1',      '闹铃提醒总开关'),
    ('alarm.sound',           'default','闹铃声音'),
    ('alarm.volume',          '80',     '闹铃音量'),
    ('node.default_advance',  '3',      '新增节点默认提前提醒天数'),
    ('app.autostart',         '0',      '开机启动'),
    ('app.tray',              '1',      '托盘常驻'),
    ('app.password',          '',       '启动密码（空为未设置）'),
    ('app.theme',             'light',  '主题风格：light/dark/system'),
    ('backup.dir',            '',       '备份目录'),
    ('backup.auto_enabled',   '0',      '自动备份开关'),
    ('backup.auto_cycle',     'daily',  '自动备份周期：daily/weekly'),
    ('backup.keep_count',     '10',     '备份保留份数'),
    ('storage.attach_dir',    'attachments', '附件存储相对目录');

-- 内置默认模板示例：一年期维保模板（可按需增删模板节点）
INSERT INTO contract_template (name, years, status, remark) VALUES
    ('一年期维保模板', 1, 'active', NULL),
    ('三年期维保模板', 3, 'active', NULL);

INSERT INTO template_node (template_id, node_name, node_type, cycle, first_due_offset, advance_remind_days, sort_no) VALUES
    (1, '首次付款',     'payment',     'once',      15, 7,  1),
    (1, '月度巡检',     'inspection',  'monthly',   30, 3,  2),
    (1, '半年度保养',   'maintenance', 'half_year', 180, 5, 3),
    (1, '年度复训',     'training',    'yearly',    365, 15, 4),
    (2, '首期付款',     'payment',     'quarterly', 90,  7,  1),
    (2, '月度巡检',     'inspection',  'monthly',   30,  3,  2),
    (2, '半年度保养',   'maintenance', 'half_year', 180, 5,  3),
    (2, '年度复训',     'training',    'yearly',    365, 15, 4);

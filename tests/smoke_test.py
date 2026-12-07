"""冒烟测试：初始化数据库并验证核心服务逻辑（使用独立临时库，不影响正式数据）"""
import datetime
import sys, os, tempfile, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 必须在导入 app.models 之前重定向路径，否则测试会删除正式的 data/vms.db
import app.paths
_TMP = os.path.join(tempfile.gettempdir(), "vms_smoke_test")
shutil.rmtree(_TMP, ignore_errors=True)
os.makedirs(_TMP, exist_ok=True)
app.paths.DB_PATH = os.path.join(_TMP, "vms.db")
app.paths.ATTACH_DIR = os.path.join(_TMP, "attachments")
app.paths.BACKUP_DIR_DEFAULT = os.path.join(_TMP, "backups")
os.makedirs(app.paths.ATTACH_DIR, exist_ok=True)
os.makedirs(app.paths.BACKUP_DIR_DEFAULT, exist_ok=True)

from app.models import (init_db, db, Customer, Contract, ContractNode,
                        Personnel, Region, Office, AnomalyRecord, Task,
                        SysConfig, Equipment, Station, ContractEquipment)
from app.services import contracts as node_svc, todo, backup
from app.services.helpers import gen_code, hash_password, next_cycle_date

init_db()
db.connect(reuse_if_open=True)

# 1. 密码校验
assert SysConfig.get_value("app.login_password") == hash_password("123456")
assert SysConfig.get_value("app.db_password") == "Nas1584131421"
print("1. 密码初始配置 OK（登录密码123456 / 数据库密码 Nas1584131421）")

# 2. 自动编号
code1, code2 = gen_code("contract"), gen_code("contract")
assert code1 != code2 and code1.startswith("HT")
print("2. 自动编号 OK:", code1, code2)

# 3. 周期日期
d = next_cycle_date(datetime.date(2026, 1, 31), "monthly")
assert d == datetime.date(2026, 2, 28), d
print("3. 周期日期计算 OK（1/31 -> 2/28）")

# 4. 按合同计划生成节点
region = Region.create(name="华中区域")
office = Office.create(name="郑州办事处", region=region)
eng = Personnel.create(name="测试工程师", emp_no="E001", phone="13800000000",
                       office=office, region=region)
cust = Customer.create(code="KH001", name="洛阳机车段", nature="大包")
station = Station.create(name="洛阳龙门站", customer=cust)
station2 = Station.create(name="洛阳站", customer=cust)
equip = Equipment.create(code="BEV-001", model="BEV100100D", customer=cust, station=station)
equip2 = Equipment.create(code="BEV-002", model="BEV200200C", customer=cust, station=station2)
print("3a. 车站档案 OK: 客户[洛阳机车段]下", cust.stations.count(), "个车站")

contract = Contract.create(code="HT001", name="洛阳维保合同", customer=cust,
                           effective_date=datetime.date(2026, 1, 1),
                           expire_date=datetime.date(2028, 12, 31),
                           office=office, owner=eng)
# 模拟"添加合同自动关联客户下车站与设备"
station_ids = [s.id for s in Station.select().where(Station.customer_id == cust)]
for eq in Equipment.select().where(Equipment.station_id.in_(station_ids)):
    ContractEquipment.get_or_create(contract=contract, equipment=eq)
assert contract.equipments.count() == 2
print("4a. 合同自动关联客户车站下设备 OK:", contract.equipments.count(), "台")

n = node_svc.generate_plan_nodes(contract, {
    "inspection": {"cycle": "monthly", "first_date": datetime.date(2026, 1, 31),
                   "owner": eng, "advance": 3},
    "maintenance": {"cycle": "quarterly", "first_date": datetime.date(2026, 2, 1),
                    "owner": eng, "advance": 3},
}, [{"amount": 10000, "due_date": datetime.date(2026, 3, 1),
     "remark": "手动添加的首期回款", "advance": 7}])
assert n == 3, n
print("4. 按合同计划生成节点 OK:", n, "个（含手动回款期次，不自动生成回款）")
plans, pays = node_svc.load_plan_from_nodes(contract)
assert plans["inspection"]["cycle"] == "monthly" and len(pays) == 1
print("4b. 编辑回填计划配置 OK")

# 5. 完成节点 -> 循环生成下一期
node = ContractNode.select().where(ContractNode.contract == contract,
                                   ContractNode.cycle == "monthly").first()
assert node is not None
node_svc.complete_node(node)
child = ContractNode.get_or_none(ContractNode.parent == node)
assert child is not None and child.node_name == node.node_name
print("5. 循环滚动生成下一期 OK:", node.due_date, "->", child.due_date)

# 6. 待办聚合
items = todo.build_todo_items(3)
assert any(i["source_key"] == "contract" for i in items)
st = todo.stats(3)
print("6. 待办聚合 OK:", st)

# 7. 备份
path = backup.do_backup()
assert os.path.exists(path) and os.path.basename(path).startswith("vms_backup_")
print("7. 加密备份 OK:", os.path.basename(path))
assert backup.restore_backup(os.path.basename(path))
print("8. 备份恢复 OK")

# 9. 异常/任务
AnomalyRecord.create(code="YC001", customer=cust, report_time=datetime.datetime.now(),
                     status="open", remind_enabled=True,
                     remind_time=datetime.datetime.now())
Task.create(code="RW001", title="测试任务", task_time=datetime.datetime.now(),
            owner=eng, status="open")
items = todo.build_todo_items(3)
assert any(i["source_key"] == "anomaly" for i in items)
assert any(i["source_key"] == "task" for i in items)
print("9. 异常/任务进入待办 OK")

# 10. 全局搜索
from app.services import search as search_svc
r = search_svc.global_search("洛阳")
assert "合同" in r or "客户" in r
print("10. 全局搜索 OK:", {k: len(v) for k, v in r.items()})

db.close()
print("\n=== 全部冒烟测试通过 ===")

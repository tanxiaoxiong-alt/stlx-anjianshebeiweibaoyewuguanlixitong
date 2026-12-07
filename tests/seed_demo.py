"""清空正式库并写入演示测试数据（可重复执行）"""
import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models import (init_db, db, Customer, Station, Equipment, Contract,
                        ContractEquipment, ContractNode, AnomalyRecord, Task,
                        Personnel, Office, Region)
from app.services import contracts as node_svc
from app.services.helpers import gen_code

init_db()
db.connect(reuse_if_open=True)

today = datetime.date.today()
now = datetime.datetime.now()

# ---------- 组织与人员 ----------
r1 = Region.create(name="华北区域")
r2 = Region.create(name="华中区域")
o1 = Office.create(name="北京办事处", region=r1, city="北京", phone="0379-66660001")
o2 = Office.create(name="洛阳办事处", region=r2, city="洛阳", phone="0379-66660002")
o3 = Office.create(name="郑州办事处", region=r2, city="郑州", phone="0379-66660003")

p1 = Personnel.create(name="张伟", emp_no="RY001", role="region_manager,office_leader",
                      region=r1, office=o1, phone="13800000001",
                      email="zhangwei@demo.com", hire_date=today.replace(year=2024))
p2 = Personnel.create(name="李娜", emp_no="RY002", role="office_leader",
                      region=r2, office=o2, phone="13800000002",
                      email="lina@demo.com", hire_date=today.replace(year=2024))
p3 = Personnel.create(name="王强", emp_no="RY003", role="engineer",
                      region=r2, office=o2, phone="13800000003",
                      email="wangqiang@demo.com", hire_date=today.replace(year=2025))
p4 = Personnel.create(name="赵磊", emp_no="RY004", role="office_leader",
                      region=r2, office=o3, phone="13800000004",
                      email="zhaolei@demo.com", hire_date=today.replace(year=2025))
p5 = Personnel.create(name="周敏", emp_no="RY005", role="region_manager",
                      region=r2, office=o2, phone="13800000005",
                      email="zhoumin@demo.com", hire_date=today.replace(year=2024))
o1.leader = p1
o2.leader = p2
o3.leader = p4
Office.bulk_update([o1, o2, o3], fields=[Office.leader])
r1.leader = p1  # 华北区域负责人：张伟（区域经理）
r2.leader = p5  # 华中区域负责人：周敏（区域经理）
Region.bulk_update([r1, r2], fields=[Region.leader])

# ---------- 客户 / 车站 / 设备 ----------
c1 = Customer.create(code=gen_code("customer"), name="洛阳机车段", nature="大包",
                     contact="刘主任", phone="0379-88010001",
                     address="洛阳市洛龙区龙门大道 1 号")
c2 = Customer.create(code=gen_code("customer"), name="郑州机务段", nature="小包",
                     contact="陈主任", phone="0371-88020001",
                     address="郑州市金水区郑东新区站前路 8 号")

s1 = Station.create(name="洛阳龙门站", customer=c1, address="洛阳市洛龙区",
                    contact="刘站长", phone="0379-88010002")
s2 = Station.create(name="洛阳站", customer=c1, address="洛阳市西工区",
                    contact="马站长", phone="0379-88010003")
s3 = Station.create(name="郑州东站", customer=c2, address="郑州市郑东新区",
                    contact="周站长", phone="0371-88020002")
s4 = Station.create(name="郑州站", customer=c2, address="郑州市二七区",
                    contact="吴站长", phone="0371-88020003")

e1 = Equipment.create(code="BEV100100D-A001", model="BEV100100D", customer=c1,
                      station=s1, install_date=today.replace(year=2025, month=6))
e2 = Equipment.create(code="BEV100100D-A002", model="BEV100100D", customer=c1,
                      station=s1, install_date=today.replace(year=2025, month=6))
e3 = Equipment.create(code="BEV200200C-B001", model="BEV200200C", customer=c1,
                      station=s2, install_date=today.replace(year=2025, month=9),
                      run_status="repairing")
e4 = Equipment.create(code="BEV300300A-C001", model="BEV300300A", customer=c2,
                      station=s3, install_date=today.replace(year=2026, month=1))

# ---------- 合同（按表单计划生成节点 + 手动回款期次 + 自动关联设备） ----------
start = today.replace(month=1, day=1)
ct1 = Contract.create(code=gen_code("contract"), name="洛阳龙门站安检设备维保合同",
                      customer=c1, station=s1,
                      party_a="洛阳机车段", amount=360000,
                      effective_date=start,
                      expire_date=start.replace(year=today.year + 2),
                      region=r2, owner=p5)  # 履约区域=华中，负责人=区域经理周敏
node_svc.generate_plan_nodes(ct1, {
    "inspection": {"cycle": "quarterly", "first_date": start, "owner": p3, "advance": 3},
    "maintenance": {"cycle": "half_year", "first_date": start, "owner": p3, "advance": 5},
    "training": {"cycle": "yearly", "first_date": start, "owner": p2, "advance": 7},
}, [
    {"amount": 120000, "due_date": start, "remark": "首期回款", "advance": 7},
    {"amount": 120000, "due_date": start.replace(year=today.year + 1),
     "remark": "第二期回款", "advance": 7},
])
for eq in Equipment.select().where(Equipment.station_id == s1.id):
    ContractEquipment.get_or_create(contract=ct1, equipment=eq)

ct2 = Contract.create(code=gen_code("contract"), name="郑州东站安检设备维保合同",
                      customer=c2, station=s3,
                      party_a="郑州机务段", amount=98000,
                      effective_date=start,
                      expire_date=start.replace(year=today.year + 1),
                      region=r2, owner=p5)
node_svc.generate_plan_nodes(ct2, {
    "inspection": {"cycle": "monthly", "first_date": start, "owner": p4, "advance": 3},
    "maintenance": {"cycle": "quarterly", "first_date": start, "owner": p4, "advance": 5},
}, [
    {"amount": 98000, "due_date": start, "remark": "一次性回款", "advance": 7},
])
for eq in Equipment.select().where(Equipment.station_id == s3.id):
    ContractEquipment.get_or_create(contract=ct2, equipment=eq)

# ---------- 异常记录 ----------
a1 = AnomalyRecord.create(code=gen_code("anomaly"), anomaly_type="abnormal_repair",
                          contract=ct1, customer=c1, customer_nature=c1.nature,
                          equipment=e1, equipment_model=e1.model,
                          equipment_code=e1.code,
                          fault_desc="闸机检票模块通讯中断，无法出票",
                          report_time=now.replace(hour=10, minute=0, second=0,
                                                  microsecond=0),
                          arrive_time=now.replace(hour=10, minute=45, second=0,
                                                  microsecond=0),
                          engineer=p3, status="processing",
                          remind_enabled=True,
                          remind_time=(now + datetime.timedelta(days=1)).replace(
                              hour=9, minute=0, second=0, microsecond=0))
a2 = AnomalyRecord.create(code=gen_code("anomaly"), anomaly_type="timeout",
                          customer=c2, equipment=e4,
                          equipment_model=e4.model, equipment_code=e4.code,
                          fault_desc="安检机传送带异响，需更换皮带",
                          report_time=now - datetime.timedelta(days=3),
                          engineer=p4, status="open")

# ---------- 任务 ----------
t1 = Task.create(code=gen_code("task"), title="季度巡检报告整理",
                 content="汇总洛阳龙门站 Q4 巡检记录并归档",
                 task_time=(now + datetime.timedelta(days=1)).replace(
                     hour=15, minute=0, second=0, microsecond=0),
                 owner=p2, customer=c1, status="open",
                 remind_enabled=True,
                 remind_time=(now + datetime.timedelta(days=1)).replace(
                     hour=14, minute=30, second=0, microsecond=0))
t2 = Task.create(code=gen_code("task"), title="备件采购申请",
                 content="申请传送带备件 2 套、检票模块 1 套",
                 task_time=(now + datetime.timedelta(days=3)).replace(
                     hour=10, minute=0, second=0, microsecond=0),
                 owner=p4, customer=c2, equipment=e4, status="processing")

print("组织:", Region.select().count(), "区域 /", Office.select().count(), "办事处 /",
      Personnel.select().count(), "人员")
print("客户:", Customer.select().count(), "/ 车站:", Station.select().count(),
      "/ 设备:", Equipment.select().count())
print("合同:", Contract.select().count(), "/ 节点:", ContractNode.select().count(),
      "/ 关联设备:", ContractEquipment.select().count())
print("异常:", AnomalyRecord.select().count(), "/ 任务:", Task.select().count())
print("=== 演示数据写入完成 ===")

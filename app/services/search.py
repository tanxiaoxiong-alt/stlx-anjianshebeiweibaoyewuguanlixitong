"""全局搜索：跨模块关键词检索，结果按模块分组"""
from functools import reduce
from operator import or_

from app.models import (AnomalyRecord, Contract, ContractNode, Customer,
                        Equipment, Logistics, OtherExpense, Personnel,
                        PrintFactoryExpense, PrintingExpense, Task)
from app.services.helpers import fmt_date


def global_search(q: str) -> dict:
    if not q:
        return {}
    like = q  # contains 直接使用关键词
    results = {"合同": [], "客户": [], "设备": [], "人员": [], "异常": [],
               "任务": [], "报销": [], "物流": []}

    for c in Contract.select().where(reduce(or_, [Contract.code.contains(like),
                                                  Contract.name.contains(like)])):
        results["合同"].append(f"{c.code} {c.name}（{Contract.STATUS_LABELS.get(c.status)}）")
    for n in ContractNode.select().where(reduce(or_, [ContractNode.node_no.contains(like),
                                                      ContractNode.node_name.contains(like)])):
        results["合同"].append(f"节点 {n.node_no} {n.node_name} · {n.contract.name}")
    for c in Customer.select().where(reduce(or_, [Customer.code.contains(like),
                                                  Customer.name.contains(like),
                                                  Customer.contact.contains(like),
                                                  Customer.phone.contains(like)])):
        results["客户"].append(f"{c.code} {c.name}（{c.contact} {c.phone}）")
    for e in Equipment.select().where(reduce(or_, [Equipment.code.contains(like),
                                                   Equipment.model.contains(like)])):
        results["设备"].append(f"{e.model}（{e.code}）· {e.customer_name or '-'}")
    for p in Personnel.select().where(reduce(or_, [Personnel.name.contains(like),
                                                   Personnel.emp_no.contains(like),
                                                   Personnel.phone.contains(like)])):
        results["人员"].append(f"{p.emp_no} {p.name}（{p.role_label()}，{p.phone}）")
    for a in AnomalyRecord.select().where(reduce(or_, [AnomalyRecord.code.contains(like),
                                                       AnomalyRecord.equipment_code.contains(like),
                                                       AnomalyRecord.equipment_model.contains(like),
                                                       AnomalyRecord.fault_desc.contains(like)])):
        results["异常"].append(f"{a.code} {AnomalyRecord.TYPE_LABELS.get(a.anomaly_type, '')}"
                              f"（{AnomalyRecord.STATUS_LABELS.get(a.status)}）")
    for t in Task.select().where(reduce(or_, [Task.code.contains(like), Task.title.contains(like),
                                              Task.content.contains(like)])):
        results["任务"].append(f"{t.code} {t.title}（{Task.STATUS_LABELS.get(t.status)}）")
    for e in PrintingExpense.select().where(PrintingExpense.project_name.contains(like)):
        results["报销"].append(f"打印费用 {fmt_date(e.expense_date)} {e.project_name} · "
                              f"合计{e.total:.2f}（{PrintingExpense.STATUS_LABELS.get(e.status)}）")
    for e in PrintFactoryExpense.select().where(
            reduce(or_, [PrintFactoryExpense.project_name.contains(like),
                         PrintFactoryExpense.print_content.contains(like)])):
        results["报销"].append(f"印刷厂费用 {fmt_date(e.expense_date)} {e.project_name} · "
                              f"{e.amount:.2f}（{PrintFactoryExpense.STATUS_LABELS.get(e.status)}）")
    for e in OtherExpense.select().where(OtherExpense.project_name.contains(like)):
        results["报销"].append(f"其他费用 {fmt_date(e.expense_date)} {e.project_name} · "
                              f"{e.amount:.2f}（{OtherExpense.STATUS_LABELS.get(e.status)}）")
    for l in Logistics.select().where(
            reduce(or_, [Logistics.project_name.contains(like),
                         Logistics.item_content.contains(like),
                         Logistics.express_address.contains(like)])):
        results["物流"].append(f"{fmt_date(l.expense_date)} {l.project_name} · "
                              f"{l.item_content}（{Logistics.STATUS_LABELS.get(l.status)}）")
    return {k: v for k, v in results.items() if v}

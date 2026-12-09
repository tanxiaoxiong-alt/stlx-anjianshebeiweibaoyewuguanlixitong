"""合同履约节点服务：按合同计划生成、完成确认、循环滚动"""
import datetime

from app.models import (ContractNode, Contract, TemplateNode, SysConfig, db)
from app.services.helpers import gen_code, next_cycle_date, log_op

PLAN_NODE_NAMES = {"inspection": "巡检", "maintenance": "保养", "training": "培训"}


def generate_nodes_for_contract(contract: Contract) -> int:
    """按模板批量生成履约节点，返回生成数量"""
    if not contract.template:
        return 0
    count = 0
    with db.atomic():
        for tn in contract.template.nodes.order_by(TemplateNode.sort_no):
            due = contract.effective_date + datetime.timedelta(days=tn.first_due_offset)
            if due > contract.expire_date:
                continue
            advance = tn.advance_remind_days
            status = "pending" if due <= datetime.date.today() else "not_due"
            ContractNode.create(
                node_no=gen_code("node"), contract=contract, template_node=tn,
                node_name=tn.node_name, node_type=tn.node_type, cycle=tn.cycle,
                due_date=due, advance_remind_days=advance,
                owner_name=contract.owner_name or "",
                office_name="", region_name=contract.region_name or "",
                status=status, remark=f"模板自动生成",
            )
            count += 1
    log_op("contract", "generate_nodes", "contract", contract.id,
           f"模板[{contract.template.name}]生成{count}个节点")
    return count


def generate_plan_nodes(contract: Contract, plans: dict, payments: list) -> int:
    """按合同表单里的计划配置生成节点。

    plans:    {"inspection": {"cycle": "monthly", "first_date": date,
                              "owner": Personnel|None, "advance": int}, ...}
              cycle 为空/"不启用" 的计划跳过；周期计划只生成首期，
              完成后由 complete_node 自动滚动下一期。
    payments: [{"amount": float, "due_date": date, "remark": str,
                "advance": int}, ...]  # 回款期次完全由用户手动添加
    编辑合同时会删除该合同下所有未完成节点后重建，已完成节点保留。
    """
    today = datetime.date.today()
    count = 0
    with db.atomic():
        ContractNode.delete().where(
            ContractNode.contract == contract,
            ContractNode.status != "completed").execute()

        for node_type, cfg in (plans or {}).items():
            cycle = cfg.get("cycle")
            first = cfg.get("first_date")
            if not cycle or not first or first > contract.expire_date:
                continue
            ContractNode.create(
                node_no=gen_code("node"), contract=contract,
                node_name=PLAN_NODE_NAMES.get(node_type, node_type),
                node_type=node_type, cycle=cycle, due_date=first,
                advance_remind_days=int(cfg.get("advance") or 3),
                owner_name=cfg.get("owner") or "", region_name=contract.region_name or "",
                status="pending" if first <= today else "not_due",
                remark="按合同计划生成，完成后自动滚动下一期")
            count += 1

        for idx, p in enumerate(payments or [], 1):
            due = p.get("due_date")
            if not due:
                continue
            ContractNode.create(
                node_no=gen_code("node"), contract=contract,
                node_name=f"第{idx}期回款", node_type="payment", cycle="once",
                due_date=due, advance_remind_days=int(p.get("advance") or 7),
                owner_name=contract.owner_name or "", region_name=contract.region_name or "",
                pay_amount=p.get("amount"), pay_status="unpaid",
                status="pending" if due <= today else "not_due",
                remark=p.get("remark") or "手动添加回款期次")
            count += 1
    log_op("contract", "generate_plan_nodes", "contract", contract.id,
           f"按计划生成{count}个节点（周期计划{len(plans or {})}项，"
           f"回款期次{len(payments or [])}期）")
    return count


def load_plan_from_nodes(contract: Contract):
    """编辑合同时，从现有未完成节点回填计划与回款期次配置"""
    plans, payments = {}, []
    for n in (ContractNode.select()
              .where(ContractNode.contract == contract,
                     ContractNode.status != "completed")
              .order_by(ContractNode.due_date)):
        if n.node_type == "payment" and n.cycle == "once":
            payments.append({"amount": n.pay_amount, "due_date": n.due_date,
                             "remark": n.remark or "",
                             "advance": n.advance_remind_days})
        elif n.node_type in PLAN_NODE_NAMES and n.cycle != "once":
            plans.setdefault(n.node_type, {
                "cycle": n.cycle, "first_date": n.due_date,
                "owner": n.owner_name or "", "advance": n.advance_remind_days})
    return plans, payments


def complete_node(node: ContractNode):
    """确认完成；周期节点自动滚动生成下一期（以合同到期日为上限）"""
    node.status = "completed"
    node.completed_at = datetime.datetime.now()
    node.save()

    next_due = next_cycle_date(node.due_date, node.cycle)
    contract = node.contract
    if node.cycle != "once" and contract and contract.status != "terminated" \
            and next_due <= contract.expire_date:
        ContractNode.create(
            node_no=gen_code("node"), contract=contract,
            template_node=node.template_node, parent=node,
            node_name=node.node_name, node_type=node.node_type, cycle=node.cycle,
            equipment_name=node.equipment_name or "", due_date=next_due,
            advance_remind_days=node.advance_remind_days,
            owner_name=node.owner_name or "", region_name=node.region_name or "",
            office_name=node.office_name or "",
            status="pending" if next_due <= datetime.date.today() else "not_due",
            pay_amount=None, pay_status="unpaid",
            remark=f"由{node.node_no}按周期自动生成",
        )
    log_op("contract_node", "complete", "contract_node", node.id,
           f"节点[{node.node_name}]确认完成" +
           (f"，已生成下一期({next_due})" if node.cycle != "once" else ""))


def refresh_node_statuses():
    """按到期日刷新节点状态（未到期 → 待完成）"""
    today = datetime.date.today()
    ContractNode.update(status="pending").where(
        ContractNode.status == "not_due", ContractNode.due_date <= today).execute()
    # 合同全部到期后同步合同状态
    Contract.update(status="expired").where(
        Contract.status == "normal", Contract.expire_date < today).execute()


def threshold_days() -> int:
    return int(SysConfig.get_value("todo.threshold_days", "3") or 3)

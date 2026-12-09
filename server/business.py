"""业务接口：合同履约计划/节点、报销统计、异常解析、到期提醒、前端配置。"""
import calendar as _cal
import datetime
import json
import re

from fastapi import APIRouter, Body, Depends, HTTPException
from peewee import Case, fn

from app.models import (AnomalyRecord, Contract, ContractNode, OtherExpense,
                        PrintFactoryExpense, PrintingExpense, SysConfig, Task)
from app.services import contracts as node_svc
from app.services import helpers
from server.common import db_session

router = APIRouter(prefix="/api", dependencies=[Depends(db_session)])


def _int_setting(key: str, default: int) -> int:
    try:
        return int(SysConfig.get_value(key, str(default)) or default)
    except (TypeError, ValueError):
        return default


# ---------- 前端运行配置 ----------
@router.get("/config")
def config():
    return {
        "page_size": helpers.get_page_size(),
        "threshold_days": _int_setting("todo.threshold_days", 3),
        "advance_days": _int_setting("node.default_advance", 3),
        "print_pages_per_book": _int_setting("app.print_pages_per_book", 30),
        "theme": SysConfig.get_value("app.theme", "system"),
        "alarm": SysConfig.get_value("alarm.enabled", "1") == "1",
        "auto_login_days": _int_setting("app.auto_login_days", 1),
        "version": helpers.APP_VERSION,
    }


# ---------- 合同履约计划 ----------
@router.get("/contracts/{cid}/plan")
def contract_plan(cid: int):
    c = Contract.get_or_none(Contract.id == cid)
    if not c:
        raise HTTPException(404, "合同不存在")
    plans, payments = node_svc.load_plan_from_nodes(c)
    out_plans = {}
    for key, cfg in plans.items():
        out_plans[key] = {
            "cycle": cfg.get("cycle") or "",
            "first_date": cfg["first_date"].isoformat()
            if cfg.get("first_date") else "",
            "owner": cfg.get("owner") or "",
            "advance": cfg.get("advance") or 3,
        }
    out_payments = [{
        "amount": p.get("amount"),
        "due_date": p["due_date"].isoformat() if p.get("due_date") else "",
        "remark": p.get("remark") or "",
        "advance": p.get("advance") or 7,
    } for p in payments]
    return {"plans": out_plans, "payments": out_payments}


@router.post("/contracts/{cid}/plan")
def save_contract_plan(cid: int, payload: dict = Body(...)):
    c = Contract.get_or_none(Contract.id == cid)
    if not c:
        raise HTTPException(404, "合同不存在")
    plans = {}
    for key, cfg in (payload.get("plans") or {}).items():
        cycle = (cfg or {}).get("cycle") or ""
        if not cycle:
            continue
        first = (cfg or {}).get("first_date") or ""
        if not first:
            raise HTTPException(400, "请填写首次执行日期")
        plans[key] = {
            "cycle": cycle,
            "first_date": datetime.date.fromisoformat(str(first)[:10]),
            "owner": (cfg or {}).get("owner") or "",
            "advance": int((cfg or {}).get("advance") or 3),
        }
    payments = []
    for p in payload.get("payments") or []:
        due = (p or {}).get("due_date") or ""
        amount = (p or {}).get("amount")
        if not due:
            if amount not in (None, ""):
                raise HTTPException(400, "回款期次请填写回款日期")
            continue
        payments.append({
            "amount": float(amount) if amount not in (None, "") else None,
            "due_date": datetime.date.fromisoformat(str(due)[:10]),
            "remark": (p or {}).get("remark") or "",
            "advance": int((p or {}).get("advance") or 7),
        })
    count = node_svc.generate_plan_nodes(c, plans, payments)
    return {"ok": True, "count": count,
            "message": f"合同已保存，按计划生成 {count} 个履约节点"}


# ---------- 节点操作 ----------
@router.post("/todo/complete")
def complete_todo(payload: dict = Body(...)):
    """待办列表上的「标记完成」：合同节点走滚动逻辑，异常/任务直接置完成"""
    source = payload.get("source_key")
    try:
        rid = int(payload.get("id") or 0)
    except (TypeError, ValueError):
        rid = 0
    if source == "contract_expire":
        rec = Contract.get_or_none(Contract.id == rid)
        if not rec:
            raise HTTPException(404, "合同不存在")
        rec.status = "expired"
        rec.save()
        helpers.log_op("contract", "done", "contract", rec.id, "待办到期标记完成")
    elif source == "contract":
        node = ContractNode.get_or_none(ContractNode.id == rid)
        if not node:
            raise HTTPException(404, "节点不存在")
        node_svc.complete_node(node)
    elif source == "anomaly":
        rec = AnomalyRecord.get_or_none(AnomalyRecord.id == rid)
        if not rec:
            raise HTTPException(404, "记录不存在")
        rec.status = "done"
        if not rec.completed_time:
            rec.completed_time = datetime.datetime.now()
        rec.save()
        helpers.log_op("anomaly", "done", "anomaly", rec.id, "待办标记完成")
    elif source == "task":
        rec = Task.get_or_none(Task.id == rid)
        if not rec:
            raise HTTPException(404, "记录不存在")
        rec.status = "done"
        if not rec.completed_time:
            rec.completed_time = datetime.datetime.now()
        rec.save()
        helpers.log_op("task", "done", "task", rec.id, "待办标记完成")
    else:
        raise HTTPException(400, "不支持的待办来源")
    return {"ok": True, "message": "已标记完成"}


@router.post("/nodes/{nid}/complete")
def complete_node(nid: int):
    node = ContractNode.get_or_none(ContractNode.id == nid)
    if not node:
        raise HTTPException(404, "节点不存在")
    cycle = node.cycle
    node_svc.complete_node(node)
    msg = "节点已完成" + ("，已生成下一期" if cycle != "once" else "")
    return {"ok": True, "message": msg}


@router.post("/nodes/{nid}/flag")
def set_node_flag(nid: int, payload: dict = Body(...)):
    flag = payload.get("flag")
    if flag not in ("normal", "paused", "terminated"):
        raise HTTPException(400, "无效的循环标记")
    node = ContractNode.get_or_none(ContractNode.id == nid)
    if not node:
        raise HTTPException(404, "节点不存在")
    node.cycle_flag = flag
    node.save()
    label = {"normal": "恢复", "paused": "暂停", "terminated": "终止"}[flag]
    helpers.log_op("contract_node", flag, "contract_node", node.id, label)
    return {"ok": True, "message": f"节点已{label}，不再提醒" if flag != "normal"
            else "节点已恢复提醒"}


@router.get("/nodes/calendar")
def nodes_calendar(year: int = 0, month: int = 0):
    today = datetime.date.today()
    year = year or today.year
    month = month or today.month
    month = max(1, min(12, month))
    first = datetime.date(year, month, 1)
    last = datetime.date(year, month, _cal.monthrange(year, month)[1])
    nodes = (ContractNode
             .select(ContractNode, Contract)
             .join(Contract)
             .where(ContractNode.due_date >= first,
                    ContractNode.due_date <= last)
             .order_by(ContractNode.due_date))
    days: dict[str, list] = {}
    for n in nodes:
        overdue = n.due_date < today and n.status != "completed"
        days.setdefault(str(n.due_date.day), []).append({
            "id": n.id, "code": n.node_no,
            "label": (f"{ContractNode.NODE_TYPE_LABELS.get(n.node_type, '')}"
                      f"·{n.node_name}"),
            "contract": n.contract.name,
            "due_date": n.due_date.isoformat(),
            "status": n.status, "overdue": overdue,
        })
    return {"year": year, "month": month, "first_weekday": first.weekday(),
            "days_in_month": last.day, "today": today.isoformat(),
            "days": days}


# ---------- 报销统计 ----------
_EXPENSE_MODULES = {
    "printing_expense": (PrintingExpense, "total", True),
    "print_factory_expense": (PrintFactoryExpense, "amount", False),
    "other_expense": (OtherExpense, "amount", False),
}


def _amount_expr(model, field: str, has_fallback: bool):
    col = getattr(model, field)
    if has_fallback:
        return Case(None, [(col > 0, col)], model.quantity * model.unit_price)
    return col


@router.get("/expenses/stats/{module_key}")
def expense_stats(module_key: str):
    if module_key not in _EXPENSE_MODULES:
        raise HTTPException(404, "该模块无统计")
    model, field, has_fallback = _EXPENSE_MODULES[module_key]
    expr = _amount_expr(model, field, has_fallback)

    summary = model.select(
        fn.COUNT(model.id).alias("cnt"),
        fn.SUM(expr).alias("total"),
        fn.SUM(Case(None, [(model.status == "reimbursed", expr)], 0)).alias("r_amt"),
        fn.SUM(Case(None, [(model.status == "unreimbursed", expr)], 0)).alias("u_amt"),
        fn.SUM(Case(None, [(model.status == "reimbursed", 1)], 0)).alias("r_cnt"),
        fn.SUM(Case(None, [(model.status == "unreimbursed", 1)], 0)).alias("u_cnt"),
    ).dicts()[0]

    projects = []
    for row in (model.select(
            model.project_name.alias("project_name"),
            fn.COUNT(model.id).alias("cnt"),
            fn.SUM(expr).alias("total"),
            fn.SUM(Case(None, [(model.status == "reimbursed", expr)], 0)).alias("r_amt"),
            fn.SUM(Case(None, [(model.status == "unreimbursed", expr)], 0)).alias("u_amt"))
            .group_by(model.project_name)
            .order_by(fn.SUM(expr).desc())):
        projects.append({
            "project_name": row.project_name or "(未填写)",
            "cnt": row.cnt or 0,
            "total": round(row.total or 0, 2),
            "r_amt": round(row.r_amt or 0, 2),
            "u_amt": round(row.u_amt or 0, 2),
        })

    return {
        "summary": {
            "cnt": summary["cnt"] or 0,
            "total": round(summary["total"] or 0, 2),
            "reimbursed_cnt": summary["r_cnt"] or 0,
            "unreimbursed_cnt": summary["u_cnt"] or 0,
            "reimbursed_amount": round(summary["r_amt"] or 0, 2),
            "unreimbursed_amount": round(summary["u_amt"] or 0, 2),
        },
        "projects": projects,
    }


@router.post("/expenses/bulk-reimburse")
def bulk_reimburse(payload: dict = Body(...)):
    """批量报销：把选中的未报销记录置为已报销并写入报销时间"""
    module_key = payload.get("module_key")
    if module_key not in _EXPENSE_MODULES:
        raise HTTPException(400, "该模块不支持批量报销")
    ids = [int(i) for i in (payload.get("ids") or []) if str(i).isdigit()]
    if not ids:
        return {"ok": True, "count": 0, "message": "没有需要报销的记录"}
    model = _EXPENSE_MODULES[module_key][0]
    now = datetime.datetime.now()
    n = (model.update(status="reimbursed", reimburse_time=now)
         .where(model.id.in_(ids), model.status == "unreimbursed").execute())
    helpers.log_op(module_key, "reimburse", module_key, None,
                   f"批量报销 {n} 条")
    return {"ok": True, "count": n,
            "message": f"已报销 {n} 条记录" if n else "选中记录均已报销"}


@router.get("/print-factory/next-start")
def print_factory_next_start():
    last = (PrintFactoryExpense.select()
            .order_by(PrintFactoryExpense.expense_date.desc(),
                      PrintFactoryExpense.id.desc()).first())
    if not last or not (last.end_no or "").strip():
        return {"start_no": ""}
    try:
        return {"start_no": str(int(str(last.end_no).strip()) + 1)}
    except ValueError:
        return {"start_no": ""}


# ---------- 异常描述自动解析 ----------
_PARSE_KEYS = {
    "客户名称": "station", "设备型号": "equipment_model",
    "客户性质": "customer_nature", "报修时间": "report_time",
    "维修人员": "engineer", "故障现象": "fault_desc",
    "未完成原因": "unfinished_reason",
}


@router.post("/anomaly/parse")
def parse_anomaly(payload: dict = Body(...)):
    text = payload.get("text") or ""
    result: dict = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "：" in line:
            key, value = line.split("：", 1)
        elif ":" in line:
            key, value = line.split(":", 1)
        else:
            continue
        key, value = key.strip(), value.strip()
        if not value or key not in _PARSE_KEYS:
            continue
        result[_PARSE_KEYS[key]] = value

    report = result.get("report_time")
    if report and not re.search(r"\d{4}", report):
        m = re.search(r"(\d{1,2})\s*[月/-]\s*(\d{1,2})", report)
        if m:
            result["report_time"] = (f"{datetime.date.today().year}-"
                                     f"{int(m.group(1)):02d}-"
                                     f"{int(m.group(2)):02d}")
    return result


# ---------- 到期提醒 ----------
@router.get("/reminders")
def reminders():
    if SysConfig.get_value("alarm.enabled", "1") != "1":
        return []
    today = datetime.date.today()
    now = datetime.datetime.now()
    out = []

    for n in (ContractNode.select(ContractNode, Contract)
              .join(Contract)
              .where(ContractNode.status != "completed",
                     ContractNode.cycle_flag == "normal")):
        start = n.due_date - datetime.timedelta(days=n.advance_remind_days or 0)
        if start <= today <= n.due_date:
            left = (n.due_date - today).days
            desc = f"已逾期{-left}天" if left < 0 else f"剩余{left}天"
            out.append({
                "kind": "node", "id": n.id,
                "key": f"node:{n.id}:{today.isoformat()}",
                "title": f"履约节点提醒 · {desc}",
                "content": (f"{n.contract.name}\n{n.node_name}（{n.node_no}）\n"
                            f"负责人：{n.owner_name or '-'}\n"
                            f"到期日期：{n.due_date:%Y-%m-%d} · {desc}"),
            })
        elif n.due_date < today:
            out.append({
                "kind": "node_overdue", "id": n.id,
                "key": f"overdue:{n.id}:{today.isoformat()}",
                "title": "履约节点逾期提醒",
                "content": (f"{n.contract.name}\n{n.node_name}（{n.node_no}）"
                            f"已逾期，请尽快处理。"),
            })

    for a in AnomalyRecord.select().where(
            AnomalyRecord.remind_enabled == True,  # noqa: E712
            AnomalyRecord.status != "done",
            AnomalyRecord.remind_time.is_null(False)):
        if a.remind_time and a.remind_time <= now:
            out.append({
                "kind": "anomaly", "id": a.id,
                "key": f"anomaly:{a.id}:{a.remind_time.isoformat()}",
                "title": "异常记录闹铃提醒",
                "content": (f"{a.code} "
                            f"{AnomalyRecord.TYPE_LABELS.get(a.anomaly_type, '')}\n"
                            f"状态：{AnomalyRecord.STATUS_LABELS.get(a.status, '')}"),
            })

    for t in Task.select().where(
            Task.remind_enabled == True,  # noqa: E712
            Task.status != "done",
            Task.remind_time.is_null(False)):
        if t.remind_time and t.remind_time <= now:
            out.append({
                "kind": "task", "id": t.id,
                "key": f"task:{t.id}:{t.remind_time.isoformat()}",
                "title": "任务闹铃提醒",
                "content": f"{t.code} {t.title}",
            })
    return out

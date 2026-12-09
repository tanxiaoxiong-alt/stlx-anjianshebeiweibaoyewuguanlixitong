"""待办中心聚合服务：合同到期 / 履约节点 / 异常超期 / 任务，统一红黄绿分级。"""
import datetime

from peewee import fn

from app.models import AnomalyRecord, Contract, ContractNode, Task

LEVEL_RED = "red"       # 逾期 / 超期，需立即处理
LEVEL_YELLOW = "yellow" # 临期（阈值内）
LEVEL_GREEN = "green"   # 正常关注，期限尚远

# 异常报修超过 N 天仍未闭环视为超期
ANOMALY_OVERDUE_DAYS = 3

# 分级排序权重：红最前
_LEVEL_ORDER = {LEVEL_RED: 0, LEVEL_YELLOW: 1, LEVEL_GREEN: 2}


def level_of(days, threshold: int) -> str:
    """距到期天数 → 红黄绿。days<0 逾期；<=threshold 临期；否则正常。"""
    if days is None:
        return LEVEL_GREEN
    if days < 0:
        return LEVEL_RED
    if days <= threshold:
        return LEVEL_YELLOW
    return LEVEL_GREEN


def _as_date(value):
    if isinstance(value, datetime.datetime):
        return value.date()
    return value


def todo_contract_expire():
    """合同本体到期（仍处正常状态的合同，按到期日升序）"""
    return Contract.select().where(
        Contract.status == "normal",
        Contract.expire_date.is_null(False),
    ).order_by(Contract.expire_date)


def todo_nodes(threshold: int = 3):
    """阈值内（含逾期）未完成履约节点"""
    latest = datetime.date.today() + datetime.timedelta(days=threshold)
    return ContractNode.select().where(
        ContractNode.status != "completed",
        ContractNode.cycle_flag == "normal",
        ContractNode.due_date <= latest,
    ).order_by(ContractNode.due_date)


def todo_anomalies():
    return AnomalyRecord.select().where(
        AnomalyRecord.status != "done").order_by(AnomalyRecord.report_time)


def todo_tasks():
    return Task.select().where(Task.status != "done").order_by(Task.task_time)


def build_todo_items(threshold: int = 3) -> list:
    """聚合四类待办为统一列表，附带 level 红黄绿分级，并按紧急程度排序。"""
    today = datetime.date.today()
    items = []

    for c in todo_contract_expire():
        days = (c.expire_date - today).days
        items.append({
            "source": "合同到期", "source_key": "contract_expire", "obj": c,
            "title": c.name, "type": "合同到期",
            "owner": c.owner_name or "-", "org": c.customer_name or "-",
            "time": c.expire_date.strftime("%Y-%m-%d"),
            "days": days, "level": level_of(days, threshold), "status": c.status,
            "remind": True, "code": c.code,
        })

    for n in todo_nodes(threshold):
        days = (n.due_date - today).days
        items.append({
            "source": "履约节点", "source_key": "contract", "obj": n,
            "title": f"{n.contract.name} · {n.node_name}",
            "type": ContractNode.NODE_TYPE_LABELS.get(n.node_type, n.node_type),
            "owner": n.owner_name or "-", "org": n.office_name or "-",
            "time": n.due_date.strftime("%Y-%m-%d"),
            "days": days, "level": level_of(days, threshold), "status": n.status,
            "remind": True, "code": n.node_no,
        })

    for a in todo_anomalies():
        age = (today - _as_date(a.report_time)).days
        # days = 距超期还剩几天；负数表示已超期 N 天
        days = ANOMALY_OVERDUE_DAYS - age
        items.append({
            "source": "异常管理", "source_key": "anomaly", "obj": a,
            "title": AnomalyRecord.TYPE_LABELS.get(a.anomaly_type, ''),
            "type": "异常记录",
            "owner": a.engineer or "-", "org": a.station or "-",
            "time": a.report_time.strftime("%Y-%m-%d %H:%M"),
            "days": days, "level": level_of(days, threshold), "status": a.status,
            "remind": a.remind_enabled, "code": a.code,
        })

    for t in todo_tasks():
        days = (_as_date(t.task_time) - today).days
        items.append({
            "source": "任务管理", "source_key": "task", "obj": t,
            "title": t.title, "type": "任务",
            "owner": t.owner_name or "-", "org": t.customer_name or "-",
            "time": t.task_time.strftime("%Y-%m-%d %H:%M"),
            "days": days, "level": level_of(days, threshold), "status": t.status,
            "remind": t.remind_enabled, "code": t.code,
        })

    items.sort(key=lambda x: (_LEVEL_ORDER.get(x["level"], 9),
                              x["days"] if x["days"] is not None else 9999))
    return items


def stats(threshold: int = 3, items: list = None) -> dict:
    items = build_todo_items(threshold) if items is None else items
    nodes = list(todo_nodes(threshold))
    today = datetime.date.today()
    return {
        "todo_total": len(items),
        "level_red": sum(1 for i in items if i["level"] == LEVEL_RED),
        "level_yellow": sum(1 for i in items if i["level"] == LEVEL_YELLOW),
        "level_green": sum(1 for i in items if i["level"] == LEVEL_GREEN),
        "contract_expire": sum(1 for i in items if i["source_key"] == "contract_expire"),
        "due_nodes": len(nodes),
        "overdue_nodes": sum(1 for n in nodes if n.due_date < today),
        "open_anomalies": todo_anomalies().count(),
        "processing_tasks": todo_tasks().count(),
        "month_anomalies": AnomalyRecord.select().where(
            AnomalyRecord.status != "done",
            fn.strftime("%Y-%m", AnomalyRecord.report_time) ==
            today.strftime("%Y-%m")).count(),
    }

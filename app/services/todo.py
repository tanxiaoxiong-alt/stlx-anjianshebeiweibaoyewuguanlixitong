"""待办中心聚合服务"""
import datetime

from peewee import fn

from app.models import AnomalyRecord, ContractNode, Task


def todo_nodes(threshold: int = 3):
    """阈值内（含逾期）未完成履约节点"""
    today = datetime.date.today()
    earliest = today - datetime.timedelta(days=365)
    latest = today + datetime.timedelta(days=threshold)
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
    """聚合三类待办为统一列表 [{source, title, owner, org, time, days, status, obj}]"""
    today = datetime.date.today()
    items = []
    for n in todo_nodes(threshold):
        days = (n.due_date - today).days
        items.append({
            "source": "合同管理", "source_key": "contract", "obj": n,
            "title": f"{n.contract.name} · {n.node_name}",
            "type": ContractNode.NODE_TYPE_LABELS.get(n.node_type, n.node_type),
            "owner": n.owner_name or "-",
            "org": n.office_name or "-",
            "time": n.due_date.strftime("%Y-%m-%d"),
            "days": days, "status": n.status,
            "remind": True, "code": n.node_no,
        })
    for a in todo_anomalies():
        items.append({
            "source": "异常管理", "source_key": "anomaly", "obj": a,
            "title": AnomalyRecord.TYPE_LABELS.get(a.anomaly_type, ''),
            "type": "异常记录",
            "owner": a.engineer or "-",
            "org": a.station or "-",
            "time": a.report_time.strftime("%Y-%m-%d %H:%M"),
            "days": None, "status": a.status, "remind": a.remind_enabled,
            "code": a.code,
        })
    for t in todo_tasks():
        items.append({
            "source": "任务管理", "source_key": "task", "obj": t,
            "title": t.title, "type": "任务",
            "owner": t.owner_name or "-", "org": t.customer_name or "-",
            "time": t.task_time.strftime("%Y-%m-%d %H:%M"),
            "days": None, "status": t.status, "remind": t.remind_enabled,
            "code": t.code,
        })
    return items


def stats(threshold: int = 3) -> dict:
    nodes = list(todo_nodes(threshold))
    return {
        "todo_total": len(nodes) + todo_anomalies().count() + todo_tasks().count(),
        "due_nodes": len(nodes),
        "overdue_nodes": sum(1 for n in nodes if n.due_date < datetime.date.today()),
        "open_anomalies": todo_anomalies().count(),
        "processing_tasks": todo_tasks().count(),
        "month_anomalies": AnomalyRecord.select().where(
            AnomalyRecord.status != "done",
            fn.strftime("%Y-%m", AnomalyRecord.report_time) ==
            datetime.date.today().strftime("%Y-%m")).count(),
    }

"""待办中心、操作日志、系统设置、备份、全局搜索。"""
import datetime

from fastapi import APIRouter, Body, Depends, HTTPException

from app.models import OperationLog, SysConfig
from app.services import backup, helpers, todo
from app.services import search as search_svc
from server.common import db_session

router = APIRouter(prefix="/api", dependencies=[Depends(db_session)])

SETTING_KEYS = [
    ("todo.threshold_days", "待办提前天数", "number", "合同节点提前N天纳入待办"),
    ("node.default_advance", "节点默认提前提醒天数", "number", ""),
    ("alarm.enabled", "闹铃提醒", "switch", "1 开启 / 0 关闭"),
    ("app.auto_login_days", "自动登录有效期(天)", "number", "1~7"),
    ("app.theme", "主题", "select", "system/light/dark"),
]


# ---------- 待办 ----------
# 待办来源 → 实际业务模块（行标记存在该模块名下的记录 id 上）
TODO_SOURCE_MODULE = {
    "contract_expire": "contract",
    "contract": "contract_node",
    "anomaly": "anomaly",
    "task": "task",
}


def _item(it) -> dict:
    obj = it["obj"]
    return {
        "key": f"{it['source_key']}:{obj.id}", "source_key": it["source_key"],
        "id": obj.id, "title": it["title"], "type": it["type"],
        "owner": it["owner"], "org": it["org"], "time": it["time"],
        "days": it["days"], "level": it["level"], "status": it["status"],
        "remind": it["remind"], "code": it["code"], "_mark": "",
    }


@router.get("/todo")
def todo_list(threshold: int = 0):
    if not threshold:
        try:
            threshold = int(SysConfig.get_value("todo.threshold_days", "3") or 3)
        except ValueError:
            threshold = 3
    raw_items = todo.build_todo_items(threshold)
    items = [_item(i) for i in raw_items]

    # 补齐行标记：待办里的记录来自不同模块，按模块批量查一次。
    # 同时兼容旧版把标记存在 "todo:<来源>" 名下的数据。
    from app.models import RowMark
    marks = {}
    for source_key, module_key in TODO_SOURCE_MODULE.items():
        ids = [it["id"] for it in items if it["source_key"] == source_key]
        if not ids:
            continue
        for m in RowMark.select().where(
                RowMark.module.in_([module_key, f"todo:{source_key}"]),
                RowMark.biz_id.in_(ids)):
            marks[f"{source_key}:{m.biz_id}"] = m.color
    for it in items:
        it["_mark"] = marks.get(it["key"], "")

    return {"threshold": threshold, "overdue_days": todo.ANOMALY_OVERDUE_DAYS,
            "stats": todo.stats(threshold, raw_items), "items": items}


# ---------- 操作日志 ----------
@router.get("/logs")
def logs(page: int = 1, size: int = 50, q: str = ""):
    query = OperationLog.select()
    if q:
        from functools import reduce
        from operator import or_
        query = query.where(reduce(or_, [
            OperationLog.module.contains(q), OperationLog.action.contains(q),
            OperationLog.detail.contains(q), OperationLog.operator.contains(q)]))
    query = query.order_by(OperationLog.id.desc())
    total = query.count()
    page = max(1, page)
    size = max(5, min(size, 500))
    items = [{"id": o.id,
              "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S"),
              "module": o.module, "action": o.action,
              "detail": o.detail, "operator": o.operator}
             for o in query.limit(size).offset((page - 1) * size)]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/logs/export")
def logs_export(q: str = ""):
    import datetime as _dt
    import urllib.parse
    from fastapi.responses import Response

    from functools import reduce
    from operator import or_
    query = OperationLog.select()
    if q:
        query = query.where(reduce(or_, [
            OperationLog.module.contains(q), OperationLog.action.contains(q),
            OperationLog.detail.contains(q), OperationLog.operator.contains(q)]))
    rows = []
    for o in query.order_by(OperationLog.id.desc()).limit(20000):
        rows.append([o.created_at.strftime("%Y-%m-%d %H:%M:%S"), o.module,
                     o.action, o.detail or "", o.operator or ""])
    content = helpers.export_excel_bytes(
        ["时间", "模块", "动作", "内容", "操作人"], rows)
    name = f"操作日志_{_dt.datetime.now():%Y%m%d_%H%M%S}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument."
                   "spreadsheetml.sheet",
        headers={"Content-Disposition":
                 f"attachment; filename*=UTF-8''{urllib.parse.quote(name)}"})


# ---------- 系统设置 ----------
@router.get("/settings")
def get_settings():
    items = [{"key": k, "label": label, "type": t, "remark": remark,
              "value": SysConfig.get_value(k, "")}
             for k, label, t, remark in SETTING_KEYS]
    return {"items": items}


@router.post("/settings")
def save_settings(payload: dict = Body(...)):
    allowed = {k for k, _l, _t, _r in SETTING_KEYS}
    for key, value in (payload.get("values") or {}).items():
        if key in allowed:
            helpers.set_setting(key, str(value))
    helpers.log_op("settings", "save", "settings", None, "系统设置更新")
    return {"ok": True}


# ---------- 备份 ----------
@router.get("/backup/list")
def backup_list():
    try:
        files = backup.list_backups()
    except Exception as ex:
        return {"items": [], "error": str(ex)}
    items = []
    for f in files:
        name = getattr(f, "name", None) or f[0] if isinstance(f, tuple) else str(f)
        items.append({"name": str(name)})
    return {"items": items}


@router.post("/backup/create")
def backup_create():
    try:
        path = backup.do_backup()
        helpers.log_op("backup", "create", "backup", None, str(path))
        return {"ok": True, "path": str(path)}
    except Exception as ex:
        raise HTTPException(500, f"备份失败：{ex}")


@router.post("/backup/restore")
def backup_restore(payload: dict = Body(...)):
    name = payload.get("filename", "")
    if not name:
        raise HTTPException(400, "缺少备份文件名")
    try:
        backup.restore_backup(name)
        helpers.log_op("backup", "restore", "backup", None, name)
        return {"ok": True}
    except Exception as ex:
        raise HTTPException(500, f"恢复失败：{ex}")


# ---------- 全局搜索 ----------
@router.get("/search")
def search(q: str = ""):
    if not q.strip():
        return {}
    return search_svc.global_search(q.strip())


# ---------- 仪表盘概览 ----------
@router.get("/overview")
def overview():
    from app.models import (AnomalyRecord, Contract, ContractNode, Customer,
                            Equipment, Task)
    today = datetime.date.today()
    return {
        "contracts": Contract.select().count(),
        "customers": Customer.select().count(),
        "equipment": Equipment.select().count(),
        "open_anomalies": AnomalyRecord.select().where(
            AnomalyRecord.status != "done").count(),
        "open_tasks": Task.select().where(Task.status != "done").count(),
        "due_nodes": ContractNode.select().where(
            ContractNode.status != "completed",
            ContractNode.due_date <= today + datetime.timedelta(days=7)).count(),
    }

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
        "days": it["days"], "status": it["status"], "remind": it["remind"],
        "code": it["code"], "_mark": "",
    }


@router.get("/todo")
def todo_list(threshold: int = 0):
    if not threshold:
        try:
            threshold = int(SysConfig.get_value("todo.threshold_days", "3") or 3)
        except ValueError:
            threshold = 3
    items = [_item(i) for i in todo.build_todo_items(threshold)]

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

    return {"threshold": threshold, "stats": todo.stats(threshold),
            "items": items}


# ---------- 操作日志 ----------
# 模块 / 动作英文 key → 中文展示名
MODULE_LABELS = {
    "customer": "客户单位", "station": "车站档案", "equipment": "设备台账",
    "contract": "合同管理", "contract_node": "履约节点", "contract_template": "合同模板",
    "personnel": "人员档案", "office": "办事处", "region": "区域",
    "transfer": "调派记录", "anomaly": "异常管理", "task": "任务管理",
    "printing_expense": "打印费用", "print_factory_expense": "印刷厂费用",
    "other_expense": "其他费用", "logistics": "快运管理",
    "custom_field_def": "自定义字段", "settings": "系统设置", "backup": "数据备份",
    "auth": "登录认证", "user": "用户",
}
ACTION_LABELS = {
    "create": "新增", "update": "修改", "delete": "删除", "import": "导入",
    "export": "导出", "save": "保存", "done": "标记完成", "complete": "完成",
    "flag": "标记", "transfer": "调派", "reimburse": "报销",
    "backup": "备份", "restore": "恢复",
    "generate_nodes": "生成履约节点", "generate_plan_nodes": "生成计划节点",
    "webdav_upload": "上传网盘", "webdav_auto": "自动备份",
    "webdav_auto_fail": "自动备份失败", "webdav_restore": "网盘恢复",
    "change_password": "修改密码", "bind_authenticator": "绑定验证器",
    "login": "登录",
}


def _module_label(key: str) -> str:
    return MODULE_LABELS.get(key, key)


def _action_label(key: str) -> str:
    return ACTION_LABELS.get(key, key)


def _log_filter(q: str):
    """构造日志搜索条件：原文匹配 + 中文标签命中反查英文 key。"""
    from functools import reduce
    from operator import or_
    conds = [
        OperationLog.module.contains(q), OperationLog.action.contains(q),
        OperationLog.detail.contains(q), OperationLog.operator.contains(q),
    ]
    mkeys = [k for k, v in MODULE_LABELS.items() if q in v]
    akeys = [k for k, v in ACTION_LABELS.items() if q in v]
    if mkeys:
        conds.append(OperationLog.module.in_(mkeys))
    if akeys:
        conds.append(OperationLog.action.in_(akeys))
    return reduce(or_, conds)


@router.get("/logs")
def logs(page: int = 1, size: int = 50, q: str = ""):
    query = OperationLog.select()
    if q:
        query = query.where(_log_filter(q))
    query = query.order_by(OperationLog.id.desc())
    total = query.count()
    page = max(1, page)
    size = max(5, min(size, 500))
    items = [{"id": o.id,
              "created_at": o.created_at.strftime("%Y-%m-%d %H:%M:%S"),
              "module": o.module, "action": o.action,
              "module_label": _module_label(o.module),
              "action_label": _action_label(o.action),
              "detail": o.detail, "operator": o.operator}
             for o in query.limit(size).offset((page - 1) * size)]
    return {"items": items, "total": total, "page": page, "size": size}


@router.get("/logs/export")
def logs_export(q: str = ""):
    import datetime as _dt
    import urllib.parse
    from fastapi.responses import Response

    query = OperationLog.select()
    if q:
        query = query.where(_log_filter(q))
    rows = []
    for o in query.order_by(OperationLog.id.desc()).limit(20000):
        rows.append([o.created_at.strftime("%Y-%m-%d %H:%M:%S"),
                     _module_label(o.module), _action_label(o.action),
                     o.detail or "", o.operator or ""])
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

"""通用数据层：连接管理、序列化、查询构建、编号、行标记。"""
import datetime
import json
from typing import Optional

from peewee import CharField, TextField

from app.models import Personnel, RowMark, db
from app.services import helpers
from server.schema import MODULES, Module


# ---------- 连接 ----------
def db_session():
    """每个请求取线程局部连接，请求结束关闭。"""
    db.connect(reuse_if_open=True)
    try:
        yield
    finally:
        if not db.is_closed():
            db.close()


# ---------- 序列化 ----------
def _json_custom(raw: str) -> dict:
    try:
        return json.loads(raw or "{}")
    except Exception:
        return {}


def row_to_dict(obj, module: Module) -> dict:
    d: dict = {"id": obj.id}
    for f in module.fields:
        key = f.key
        if key == "contract_name":
            try:
                d[key] = obj.contract.name
            except Exception:
                d[key] = ""
            continue
        if key == "personnel_name":
            pid = getattr(obj, "personnel_id", None)
            if pid:
                p = Personnel.get_or_none(Personnel.id == pid)
                d[key] = p.name if p else ""
            else:
                d[key] = ""
            continue
        v = getattr(obj, key, None)
        if isinstance(v, (datetime.datetime, datetime.date)):
            v = v.isoformat()
        d[key] = v
    if hasattr(obj, "custom_data"):
        d["custom_data"] = _json_custom(obj.custom_data)
    return d


def attach_counts(rows: list[dict], module_key: str) -> list[dict]:
    """批量统计每条记录的附件数量，供列表行内附件按钮显示"""
    from app.models import Attachment
    from peewee import fn
    ids = [r["id"] for r in rows]
    if not ids:
        return rows
    counts = {
        a.biz_id: a.n for a in Attachment.select(
            Attachment.biz_id, fn.COUNT(Attachment.id).alias("n"))
        .where(Attachment.biz_type == module_key,
               Attachment.biz_id.in_(ids))
        .group_by(Attachment.biz_id)
    }
    for r in rows:
        r["_att"] = counts.get(r["id"], 0)
    return rows


def attach_marks(rows: list[dict], module_key: str) -> list[dict]:
    """批量挂载行颜色标记，避免 N+1"""
    ids = [r["id"] for r in rows]
    if not ids:
        return rows
    marks = {m.biz_id: m.color for m in RowMark.select().where(
        RowMark.module == module_key, RowMark.biz_id.in_(ids))}
    for r in rows:
        r["_mark"] = marks.get(r["id"], "")
    return rows


# ---------- 查询 ----------
def _search_fields(module: Module) -> list:
    if module.search:
        return [getattr(module.model, k) for k in module.search]
    cols = []
    for f in module.model._meta.sorted_fields:
        if isinstance(f, (CharField, TextField)):
            cols.append(getattr(module.model, f.name))
    return cols


def build_query(module: Module, q: str = "", filters: Optional[dict] = None,
                sort: str = "", direction: str = "asc", **extra):
    from peewee import fn
    query = module.model.select()
    model = module.model
    # 履约节点需要 join 合同以搜索合同名
    if module.key == "contract_node":
        from app.models import Contract
        query = query.join(Contract)

    if q:
        from functools import reduce
        from operator import or_
        conds = [c.contains(q) for c in _search_fields(module)]
        if module.key == "contract_node":
            # 节点列表的搜索要能命中所属合同名称（旧版行为）
            from app.models import Contract
            conds.append(Contract.name.contains(q))
        # 下拉字段按中文标签反查
        for f in module.fields:
            if f.type in ("select", "multiselect") and f.options:
                vals = [v for v, label in f.options
                        if q.lower() in str(label).lower()]
                if vals and hasattr(model, f.key):
                    conds.append(getattr(model, f.key).in_(vals))
        if conds:
            query = query.where(reduce(or_, conds))

    # 精确筛选：仅接受模块内已声明的字段，防止注入
    allowed = {f.key for f in module.fields} | {"id"}
    for key, value in (filters or {}).items():
        if key not in allowed or not hasattr(model, key):
            continue
        if value in (None, "", []):
            continue
        field = getattr(model, key)
        if isinstance(value, list):
            query = query.where(field.in_(value))
        else:
            query = query.where(field == value)

    # 排序
    order_field = module.order_by
    if sort:
        order_field = ("-" if direction == "desc" else "") + sort
    try:
        field_name = order_field.lstrip("-")
        field = getattr(model, field_name)
        query = query.order_by(field.desc() if order_field.startswith("-") else field)
    except Exception:
        query = query.order_by(model.id.desc())
    return query


def page_data(module: Module, page: int = 1, size: int = 50, **kw) -> dict:
    query = build_query(module, **kw)
    total = query.count()
    page = max(1, page)
    size = max(5, min(int(size or 50), 500))
    max_page = max(0, (total - 1) // size)
    if page - 1 > max_page:
        page = max_page + 1
    rows = [row_to_dict(o, module)
            for o in query.limit(size).offset((page - 1) * size)]
    attach_marks(rows, module.key)
    attach_counts(rows, module.key)
    return {"items": rows, "total": total, "page": page, "size": size}


# ---------- 写入 ----------
def apply_payload(obj, module: Module, payload: dict) -> list[str]:
    """把前端提交的数据写入模型对象，返回变更日志描述"""
    changes = []
    for f in module.fields:
        if f.key not in payload or f.readonly or not f.form:
            continue
        value = payload.get(f.key)
        if f.type in ("date",) and value:
            value = datetime.date.fromisoformat(str(value)[:10])
        elif f.type in ("datetime",) and value:
            value = datetime.datetime.fromisoformat(str(value)[:19])
        elif f.type == "number" and value not in (None, ""):
            value = float(value)
        elif f.type == "int" and value not in (None, ""):
            value = int(value)
        elif f.type == "switch":
            value = bool(value)
        elif f.type == "multiselect":
            value = ",".join(value) if isinstance(value, list) else (value or "")
        if value in ("", None) and f.type in ("date", "datetime"):
            value = None
        old = getattr(obj, f.key, None)
        if f.readonly:
            continue
        try:
            setattr(obj, f.key, value)
        except Exception:
            continue
        if str(old or "") != str(value or ""):
            changes.append(f"{f.label}: {old or '-'} → {value or '-'}")
    # 自定义字段
    if module.custom and "custom_data" in payload:
        try:
            obj.custom_data = json.dumps(payload["custom_data"] or {},
                                         ensure_ascii=False)
        except Exception:
            pass
    return changes


def auto_code(module: Module, obj) -> None:
    if module.auto_code and not getattr(obj, "code", None):
        try:
            obj.code = helpers.gen_code(module.auto_code)
        except Exception:
            pass


# 自动时间：模块 → (触发状态, 时间字段)，规则与旧版 crud_view 的
# auto_complete 参数一致
AUTO_COMPLETE = {
    "anomaly": ("done", "completed_time"),
    "task": ("done", "completed_time"),
    "contract_node": ("completed", "completed_at"),
    "printing_expense": ("reimbursed", "reimburse_time"),
    "print_factory_expense": ("reimbursed", "reimburse_time"),
    "other_expense": ("reimbursed", "reimburse_time"),
}


def fill_auto_complete(module: Module, payload: dict, existing=None) -> dict:
    """保存前补「完成/报销时间」，规则与旧版一致：

    - 状态等于该模块的目标状态；
    - 表单里没给时间（用户没填过）；
    - 记录原本也没有这个时间（用户手动清空后不再回填）。
    三条都满足才写入当前时间，用户填写的值一律保留。
    """
    rule = AUTO_COMPLETE.get(module.key)
    if not rule:
        return payload
    target_status, field = rule
    current = payload.get("status")
    if current in (None, ""):
        current = getattr(existing, "status", "") if existing is not None else ""
    if str(current or "") != target_status:
        return payload
    if payload.get(field):
        return payload
    if existing is not None and getattr(existing, field, None):
        return payload
    payload[field] = datetime.datetime.now().replace(
        microsecond=0).isoformat(sep=" ")
    return payload


def auto_complete(module: Module, obj) -> None:
    """新建对象（导入等）入库前补时间：状态为目标状态且时间空才写"""
    rule = AUTO_COMPLETE.get(module.key)
    if not rule:
        return
    target_status, field = rule
    if getattr(obj, "status", None) == target_status \
            and not getattr(obj, field, None):
        setattr(obj, field, datetime.datetime.now().replace(microsecond=0))


def set_mark(module_key: str, biz_id: int, color: str) -> None:
    RowMark.delete().where(RowMark.module == module_key,
                           RowMark.biz_id == biz_id).execute()
    if color:
        RowMark.create(module=module_key, biz_id=biz_id, color=color)


def get_module(key: str) -> Module:
    m = MODULES.get(key)
    if not m:
        raise KeyError(f"未知模块: {key}")
    return m


# ---------- 导出 / 导入 ----------
def _export_text(f, value) -> str:
    if value is None:
        return ""
    if f.type == "select" and f.options:
        return str(dict(f.options).get(value, value))
    if f.type == "multiselect" and f.options:
        mapping = dict(f.options)
        return "、".join(mapping.get(v, v) for v in str(value).split(",") if v)
    if f.type == "switch":
        return "是" if value else "否"
    if isinstance(value, (datetime.datetime, datetime.date)):
        return helpers.fmt_date(value)
    return str(value)


def export_table(module: Module, q: str = "", only_columns: bool = False,
                 limit: int = 20000):
    """返回 (表头, 行数据)。only_columns=True 用于打印（仅列表列）。"""
    fields = [f for f in module.fields
              if (f.column if only_columns else f.exportable)]
    rows = []
    for obj in build_query(module, q=q).limit(limit):
        d = row_to_dict(obj, module)
        rows.append([_export_text(f, d.get(f.key)) for f in fields])
    return [f.label for f in fields], rows


def _parse_value(f, raw):
    """按字段类型解析 Excel 单元格值，非法时抛 ValueError"""
    if raw is None:
        return None
    if isinstance(raw, str):
        s = raw.strip()
    else:
        s = raw
    if s == "" or s is None:
        return None
    if f.type == "select":
        pairs = f.options or []
        for value, label in pairs:
            if str(s) in (str(value), str(label)):
                return value
        raise ValueError(f"{f.label} 取值无效: {s}")
    if f.type == "multiselect":
        pairs = dict((str(label), value) for value, label in (f.options or []))
        parts = [p.strip() for p in str(s).replace("，", ",").split(",") if p.strip()]
        return ",".join(pairs.get(p, p) for p in parts)
    if f.type in ("number", "int"):
        try:
            num = float(str(s).replace(",", ""))
        except ValueError:
            raise ValueError(f"{f.label} 应为数字: {s}")
        return int(num) if f.type == "int" else num
    if f.type in ("date", "datetime"):
        if isinstance(raw, (datetime.datetime, datetime.date)):
            return raw.date() if f.type == "date" else raw
        text = str(s)
        for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d",
                    "%Y/%m/%d", "%Y-%m-%d %H:%M:%S"):
            try:
                v = datetime.datetime.strptime(text, fmt)
                return v.date() if f.type == "date" else v
            except ValueError:
                continue
        raise ValueError(f"{f.label} 日期格式错误: {s}")
    if f.type == "switch":
        return str(s) in ("1", "是", "true", "True", "Y", "开", "启用")
    return str(s)


def import_rows(module: Module, content: bytes) -> dict:
    """按表头中文标签映射列，逐行导入；返回 {ok, fail, errors}"""
    import io
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(content), data_only=True)
    ws = wb.active
    header = [str(c.value).strip() if c.value is not None else ""
              for c in ws[1]]
    fields = [f for f in module.fields
              if f.form and f.importable
              and not (module.auto_code and f.key == "code")]
    by_label = {f.label: f for f in fields}
    col_map = {i: by_label[h] for i, h in enumerate(header) if h in by_label}

    ok, errors = 0, []
    for row_idx, row in enumerate(ws.iter_rows(min_row=2, values_only=True),
                                  start=2):
        if not any(v not in (None, "") for v in row):
            continue
        vals, missing = {}, []
        try:
            for i, f in col_map.items():
                raw = row[i] if i < len(row) else None
                value = _parse_value(f, raw)
                if value is None:
                    if f.required:
                        missing.append(f.label)
                    continue
                vals[f.key] = value
            for f in fields:
                if f.required and f.key not in vals and \
                        not (module.auto_code and f.key == "code"):
                    if f.label not in missing:
                        missing.append(f.label)
            if missing:
                raise ValueError("缺少必填项: " + "、".join(missing))
            obj = module.model(**vals)
            auto_code(module, obj)
            auto_complete(module, obj)
            if module.key == "printing_expense":
                obj.total = (obj.quantity or 0) * (obj.unit_price or 0)
            obj.save()
            helpers.log_op(module.key, "import", module.key, obj.id)
            ok += 1
        except Exception as ex:
            errors.append(f"第{row_idx}行：{ex}")
    return {"ok": ok, "fail": len(errors), "errors": errors[:20]}

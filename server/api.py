"""通用 CRUD 接口：任何模块只需在 schema.MODULES 注册即可获得完整能力。"""
import datetime
import mimetypes
import os
import subprocess
import sys
import urllib.parse

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Request, UploadFile, File
from fastapi.responses import Response

from app.models import Attachment, CustomFieldDef, Personnel
from app.paths import ATTACH_DIR
from app.services import helpers
from server import auth
from server.common import (apply_payload, attach_marks, auto_code, auto_complete,
                           build_query, db_session, export_table,
                           fill_auto_complete, get_module, import_rows,
                           page_data, row_to_dict, set_mark)
from server.schema import MODULES, NAV

router = APIRouter(prefix="/api", dependencies=[Depends(db_session)])


# ---------- 元数据 ----------
@router.get("/nav")
def nav(request: Request):
    items = NAV
    if auth.is_guest(request):
        items = [n for n in NAV if n.get("key") not in ("settings",)]
    return {"nav": items, "modules": {k: {"title": m.title, "custom": m.custom}
                                      for k, m in MODULES.items()}}


@router.get("/meta/{module_key}")
def meta(module_key: str, request: Request):
    m = get_module(module_key)
    readonly = auth.is_guest(request)
    fields = []
    for f in m.fields:
        item = {"key": f.key, "label": f.label, "type": f.type,
                "required": f.required, "options": f.options,
                "form": f.form, "column": f.column, "width": f.width,
                "default": f.default, "ref": f.ref, "money": f.money,
                "readonly": f.readonly, "no_default": f.no_default,
                "importable": f.importable}
        fields.append(item)
    custom_defs = []
    if m.custom:
        import json as _json
        for d in CustomFieldDef.select().where(
                CustomFieldDef.module == module_key).order_by(
                    CustomFieldDef.sort_order, CustomFieldDef.id):
            try:
                opts = _json.loads(d.options or "[]") or []
            except Exception:
                opts = []
            custom_defs.append({"key": d.field_key, "label": d.field_label,
                                "type": d.field_type, "options": opts,
                                "required": d.required,
                                "column": d.show_in_list})
    status_options = []
    if hasattr(m.model, "STATUS_LABELS"):
        status_options = [["", "全部"]] + [[k, v] for k, v in
                                          m.model.STATUS_LABELS.items()]
    return {"key": m.key, "title": m.title, "fields": fields,
            "custom_fields": custom_defs,
            "add": bool(m.add) and not readonly,
            "edit": bool(m.edit) and not readonly,
            "delete": bool(m.delete) and not readonly,
            "auto_code": bool(m.auto_code),
            "status_options": status_options,
            "import": bool(m.add and m.can_import) and not readonly,
            "print": m.can_print, "attachments": m.attachments}


@router.get("/options/{module_key}")
def options(module_key: str, q: str = ""):
    m = get_module(module_key)
    query = m.model.select()
    label_field = getattr(m.model, m.label_field, None)
    if q and label_field is not None:
        query = query.where(label_field.contains(q))
    return [{"id": o.id, "label": str(getattr(o, m.label_field, "") or o.id)}
            for o in query.order_by(m.model.id.desc()).limit(200)]


@router.get("/options/personnel/all")
def personnel_options(q: str = ""):
    query = Personnel.select()
    if q:
        query = query.where(Personnel.name.contains(q)
                            | Personnel.emp_no.contains(q))
    return [{"id": p.id, "label": p.name} for p in query.limit(300)]


# ---------- 列表 / 详情 ----------
@router.get("/data/{module_key}")
def list_data(module_key: str, page: int = 1, size: int = 50, q: str = "",
              sort: str = "", direction: str = "asc", status: str = "",
              node_type: str = "", filters: str = ""):
    m = get_module(module_key)
    import json as _json
    flt: dict = {}
    if filters:
        try:
            flt = _json.loads(filters)
        except Exception:
            flt = {}
    if status:
        flt["status"] = status
    if node_type:
        flt["node_type"] = node_type
    return page_data(m, page=page, size=size, q=q, sort=sort,
                     direction=direction, filters=flt)


@router.get("/data/{module_key}/{rec_id}")
def get_one(module_key: str, rec_id: int):
    m = get_module(module_key)
    obj = m.model.get_or_none(m.model.id == rec_id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    return attach_marks([row_to_dict(obj, m)], m.key)[0]


# ---------- 增删改 ----------
def _fill_date_defaults(m, obj) -> None:
    """选填字段留空时补默认值：日期补当前、文本补空串，避免 NOT NULL 约束报错

    no_default 的字段（完成时间/报销时间等）保持为空，由状态变更时自动写入。
    """
    now = datetime.datetime.now().replace(microsecond=0)
    for f in m.fields:
        if f.no_default:
            continue
        if f.type in ("date", "datetime"):
            if getattr(obj, f.key, None):
                continue
            try:
                setattr(obj, f.key, now.date() if f.type == "date" else now)
            except Exception:
                continue
        elif f.type in ("text", "textarea"):
            if getattr(obj, f.key, None) is not None:
                continue
            try:
                setattr(obj, f.key, "")
            except Exception:
                continue


def _validate(m, payload):
    missing = [f.label for f in m.fields
               if f.required and f.form and not f.readonly
               and payload.get(f.key) in (None, "")]
    if missing:
        raise HTTPException(400, "必填项未填：" + "、".join(missing))


@router.post("/data/{module_key}")
def create(module_key: str, payload: dict = Body(...)):
    m = get_module(module_key)
    payload = fill_auto_complete(m, dict(payload))
    _validate(m, payload)
    obj = m.model()
    changes = apply_payload(obj, m, payload)
    _fill_date_defaults(m, obj)
    auto_code(m, obj)
    auto_complete(m, obj)
    if m.key == "printing_expense":
        obj.total = (obj.quantity or 0) * (obj.unit_price or 0)
    obj.save()
    helpers.log_op(m.key, "create", m.key, obj.id)
    return row_to_dict(obj, m)


@router.put("/data/{module_key}/{rec_id}")
def update(module_key: str, rec_id: int, payload: dict = Body(...)):
    m = get_module(module_key)
    obj = m.model.get_or_none(m.model.id == rec_id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    _validate(m, payload)
    old_snapshot = None
    if m.key == "personnel":
        old_snapshot = {"region_name": obj.region_name or "",
                        "office_name": obj.office_name or "",
                        "role": obj.role or ""}
    payload = fill_auto_complete(m, dict(payload), obj)
    changes = apply_payload(obj, m, payload)
    auto_code(m, obj)
    if m.key == "printing_expense":
        obj.total = (obj.quantity or 0) * (obj.unit_price or 0)
    obj.save()
    helpers.log_op(m.key, "update", m.key, obj.id, "；".join(changes[:6]))
    if old_snapshot is not None:
        _record_transfer(obj, old_snapshot)
    return row_to_dict(obj, m)


def _record_transfer(rec, old: dict):
    """人员区域/办事处/岗位变更时自动记入调派记录"""
    from app.models import TransferRecord
    diffs = []
    for key, label in (("region_name", "区域"), ("office_name", "办事处"),
                       ("role", "岗位")):
        before, after = old.get(key, ""), getattr(rec, key, "") or ""
        if before != after:
            diffs.append(f"{label}：{before or '-'} → {after or '-'}")
    if not diffs:
        return
    TransferRecord.create(
        personnel_id=rec.id,
        old_region_name=old.get("region_name", ""),
        new_region_name=rec.region_name or "",
        old_office_name=old.get("office_name", ""),
        new_office_name=rec.office_name or "",
        old_role=old.get("role", ""), new_role=rec.role or "",
        reason="；".join(diffs))
    helpers.log_op("personnel", "transfer", "personnel", rec.id,
                   "；".join(diffs))


@router.delete("/data/{module_key}/{rec_id}")
def delete(module_key: str, rec_id: int):
    m = get_module(module_key)
    obj = m.model.get_or_none(m.model.id == rec_id)
    if not obj:
        raise HTTPException(404, "记录不存在")
    obj.delete_instance()
    helpers.log_op(m.key, "delete", m.key, rec_id)
    return {"ok": True}


# ---------- 标记 / 导出 ----------
@router.post("/data/{module_key}/{rec_id}/mark")
def mark(module_key: str, rec_id: int, payload: dict = Body(...)):
    get_module(module_key)
    set_mark(module_key, rec_id, payload.get("color", ""))
    return {"ok": True}


@router.get("/export/{module_key}")
def export(module_key: str, q: str = ""):
    import datetime as _dt
    import urllib.parse
    m = get_module(module_key)
    headers, data = export_table(m, q=q)
    content = helpers.export_excel_bytes(headers, data)
    name = f"{m.title}_{_dt.datetime.now():%Y%m%d_%H%M%S}.xlsx"
    helpers.log_op(module_key, "export", module_key, None,
                   f"导出{m.title} {len(data)}条")
    return Response(content=content,
                    media_type="application/vnd.openxmlformats-officedocument."
                               "spreadsheetml.sheet",
                    headers={"Content-Disposition":
                             f"attachment; filename*=UTF-8''"
                             f"{urllib.parse.quote(name)}"})


@router.get("/print/{module_key}")
def print_page(module_key: str, q: str = ""):
    """返回可直接打印的 HTML（浏览器另存为 PDF）"""
    m = get_module(module_key)
    headers, rows = export_table(m, q=q, only_columns=True)
    content = helpers.export_print_html_bytes(m.title, headers, rows)
    return Response(content=content, media_type="text/html; charset=utf-8")


@router.post("/import/{module_key}")
async def import_excel(module_key: str, file: UploadFile = File(...)):
    m = get_module(module_key)
    if not (m.add and m.can_import):
        raise HTTPException(400, "该模块不支持导入")
    content = await file.read()
    try:
        result = import_rows(m, content)
    except Exception as ex:
        raise HTTPException(400, f"导入失败：{ex}")
    helpers.log_op(module_key, "import", module_key, None,
                   f"导入{m.title} 成功{result['ok']} 失败{result['fail']}")
    return result


# ---------- 附件 ----------
def resolve_attach_path(a) -> str:
    """定位附件的实际文件，兼容新旧两种存放规则：

    旧版（也是现在写入的格式）：attachments/<biz_type>/<biz_id>/<时间戳>_<原名>
        —— 数据库记录形如 contract\\3\\20261204103215936877_xxx.pdf
    新版早期上传的扁平文件：attachments/<biz_type>_<biz_id>_<时间戳>_<原名>

    找不到时再按目录 + 文件名兜底匹配，方便把旧程序的 attachments
    整个目录直接拷过来使用。
    """
    rel = (a.file_path or "").replace("/", os.sep).replace("\\", os.sep)
    target = os.path.join(ATTACH_DIR, rel)
    if os.path.exists(target):
        return target

    name = os.path.basename(rel) or a.file_name
    folder = os.path.join(ATTACH_DIR, a.biz_type, str(a.biz_id))
    # 1) 同名（含时间戳前缀相同）
    cand = os.path.join(folder, name)
    if os.path.exists(cand):
        return cand
    # 2) 同目录下「时间戳_原名」形式的文件
    if os.path.isdir(folder):
        try:
            for fn in os.listdir(folder):
                if fn == a.file_name or fn.endswith("_" + a.file_name):
                    return os.path.join(folder, fn)
        except OSError:
            pass
    # 3) 扁平存放于 attachments 根目录
    for flat in (os.path.join(ATTACH_DIR, name),
                 os.path.join(ATTACH_DIR, a.file_name)):
        if os.path.exists(flat):
            return flat
    return target


@router.get("/attachments/{biz_type}/{biz_id}")
def list_attachments(biz_type: str, biz_id: int):
    rows = []
    for a in Attachment.select().where(
            Attachment.biz_type == biz_type, Attachment.biz_id == biz_id
    ).order_by(Attachment.id.desc()):
        rows.append({"id": a.id, "file_name": a.file_name,
                     "file_size": a.file_size,
                     "exists": os.path.exists(resolve_attach_path(a)),
                     "created_at": a.created_at.isoformat()})
    return rows


@router.post("/attachments/{biz_type}/{biz_id}")
async def upload_attachment(biz_type: str, biz_id: int,
                            file: UploadFile = File(...)):
    """存放规则与旧版完全一致：<biz_type>/<biz_id>/<时间戳>_<原文件名>"""
    name = os.path.basename(file.filename or "file")
    sub = os.path.join(biz_type, str(biz_id))
    os.makedirs(os.path.join(ATTACH_DIR, sub), exist_ok=True)
    rel = os.path.join(
        sub, f"{datetime.datetime.now():%Y%m%d%H%M%S%f}_{name}")
    dest = os.path.join(ATTACH_DIR, rel)
    data = await file.read()
    with open(dest, "wb") as f:
        f.write(data)
    a = Attachment.create(biz_type=biz_type, biz_id=biz_id, file_name=name,
                          file_path=rel, file_size=len(data))
    helpers.mark_data_changed()
    return {"id": a.id, "file_name": a.file_name, "file_size": a.file_size}


@router.delete("/attachments/{att_id}")
def delete_attachment(att_id: int):
    a = Attachment.get_or_none(Attachment.id == att_id)
    if not a:
        raise HTTPException(404, "附件不存在")
    try:
        os.remove(resolve_attach_path(a))
    except Exception:
        pass
    a.delete_instance()
    helpers.mark_data_changed()
    return {"ok": True}


@router.get("/attachment/open/{att_id}")
def open_attachment(att_id: int):
    """在浏览器中直接打开附件（可预览的直接显示，Office 类会交给本机程序）"""
    a = Attachment.get_or_none(Attachment.id == att_id)
    if not a:
        raise HTTPException(404, "附件不存在")
    path = resolve_attach_path(a)
    if not os.path.exists(path):
        raise HTTPException(404, "文件已丢失")
    with open(path, "rb") as f:
        content = f.read()
    mime = mimetypes.guess_type(a.file_name)[0] or "application/octet-stream"
    return Response(
        content=content, media_type=mime,
        headers={"Content-Disposition":
                 "inline; filename*=UTF-8''"
                 f"{urllib.parse.quote(a.file_name)}"})


@router.post("/attachment/launch/{att_id}")
def launch_attachment(att_id: int):
    """用系统默认程序打开附件（Word/Excel/PDF 等，仅当服务运行在本机时有效）"""
    a = Attachment.get_or_none(Attachment.id == att_id)
    if not a:
        raise HTTPException(404, "附件不存在")
    path = os.path.normpath(resolve_attach_path(a))
    if not os.path.exists(path):
        raise HTTPException(404, "文件已丢失")
    try:
        if sys.platform.startswith("win"):
            os.startfile(path)  # noqa: S606
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as ex:
        raise HTTPException(400, f"无法打开文件：{ex}")
    return {"ok": True, "message": f"已用默认程序打开：{a.file_name}"}


@router.post("/attachment/reveal/{att_id}")
def reveal_attachment(att_id: int):
    """在本机资源管理器中定位并选中附件（仅当服务运行在本机时有效）"""
    a = Attachment.get_or_none(Attachment.id == att_id)
    if not a:
        raise HTTPException(404, "附件不存在")
    path = resolve_attach_path(a)
    if not os.path.exists(path):
        raise HTTPException(404, "文件已丢失")
    try:
        if sys.platform.startswith("win"):
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", path])
        else:
            subprocess.Popen(["xdg-open", os.path.dirname(path)])
    except Exception as ex:
        raise HTTPException(400, f"无法打开文件夹：{ex}")
    return {"ok": True, "path": path,
            "message": "已在本机资源管理器中定位该附件"}


@router.get("/attachments/download/{att_id}")
def download_attachment(att_id: int):
    a = Attachment.get_or_none(Attachment.id == att_id)
    if not a:
        raise HTTPException(404, "附件不存在")
    path = resolve_attach_path(a)
    if not os.path.exists(path):
        raise HTTPException(404, "文件已丢失")
    with open(path, "rb") as f:
        content = f.read()
    return Response(content=content, media_type="application/octet-stream",
                    headers={"Content-Disposition":
                             f"attachment; filename*=UTF-8''"
                             f"{__import__('urllib.parse', fromlist=['quote']).quote(a.file_name)}"})


# ---------- 自定义字段定义 ----------
@router.get("/custom-fields/{module_key}")
def list_custom_fields(module_key: str):
    return [{"id": d.id, "key": d.field_key, "label": d.field_label,
             "type": d.field_type, "options": d.options,
             "required": d.required, "show_in_list": d.show_in_list}
            for d in CustomFieldDef.select().where(
                CustomFieldDef.module == module_key)
            .order_by(CustomFieldDef.sort_order)]

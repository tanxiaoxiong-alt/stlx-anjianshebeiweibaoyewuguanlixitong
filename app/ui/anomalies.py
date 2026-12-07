"""异常管理视图"""
import datetime
import re

import flet as ft

from app.models import AnomalyRecord
from app.ui.crud import crud_view
from app.ui.widgets import (Field, build_control, control_value, dialog_title,
                            form_cell, apply_ref_linkage, style_field)


FIELDS = [
    # 记录编号由系统自动生成：新增表单不显示（无需用户填写/修改），
    # 编辑表单保留显示，便于识别记录；crud_view(auto_code="anomaly")
    # 在保存时自动补全编号
    Field("code", "记录编号", required=True, column=False),
    Field("anomaly_type", "异常类型", default="abnormal_repair",
          options=[(k, v) for k, v in AnomalyRecord.TYPE_LABELS.items()],
          formatter=lambda r: AnomalyRecord.TYPE_LABELS.get(r.anomaly_type),
          column=False),
    Field("station", "车站", ftype="text"),
    Field("office", "办事处", ftype="text"),
    Field("customer_nature", "客户性质", column=False,
          options=[("大包", "大包"), ("小包", "小包"), ("其他", "其他")]),
    Field("equipment_model", "设备型号", column=True),
    Field("equipment_code", "设备编号", column=False),
    Field("fault_desc", "故障现象/描述", ftype="multiline"),
    Field("report_time", "报修时间", ftype="datetime", required=True),
    Field("arrive_time", "到达时间", ftype="datetime", column=False),
    Field("engineer", "处理工程师", ftype="text"),
    Field("unfinished_reason", "未完成原因/异常原因", ftype="multiline"),
    Field("result_remark", "处理结果/备注", ftype="multiline", column=False),
    Field("completed_time", "完成修复时间", ftype="datetime", no_default=True),
    Field("remind_enabled", "是否提醒", ftype="switch", column=False),
    Field("remind_time", "提醒时间", ftype="datetime", column=False),
    Field("status", "状态",
          options=[(k, v) for k, v in AnomalyRecord.STATUS_LABELS.items()],
          formatter=lambda r: AnomalyRecord.STATUS_LABELS.get(r.status)),
    Field("remark", "备注", ftype="multiline", column=False),
]


def _parse_anomaly_text(text: str) -> dict:
    """解析粘贴的异常描述文本，返回 {字段key: 值}。

    支持每行 "中文键：值" 或 "中文键: 值"，键名映射：
      客户名称 -> 车站（station）
      设备型号 -> equipment_model
      客户性质 -> customer_nature
      报修时间 -> report_time
      维修人员 -> engineer（人员）
      故障现象 -> fault_desc
      未完成原因 -> unfinished_reason
    """
    result = {}
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if "：" in line:
            k, v = line.split("：", 1)
        elif ":" in line:
            k, v = line.split(":", 1)
        else:
            continue
        k = k.strip()
        v = v.strip()
        if not v:
            continue
        if k == "客户名称":
            result["station_name"] = v
        elif k == "设备型号":
            result["equipment_model"] = v
        elif k == "客户性质":
            result["customer_nature"] = v
        elif k == "报修时间":
            result["report_time"] = v
        elif k == "维修人员":
            result["engineer_name"] = v
        elif k == "故障现象":
            result["fault_desc"] = v
        elif k == "未完成原因":
            result["unfinished_reason"] = v
    return result


def _resolve_ref_by_name(model, name: str):
    """按名称精确/模糊查找一条启用记录，返回 id 或 None"""
    q = model.select()
    row = q.where(model.name == name).first()
    if row:
        return row.id
    row = q.where(model.name.contains(name)).first()
    if row:
        return row.id
    return None


def anomaly_form_builder(page: ft.Page, title: str, rec, on_save):
    """带自动解析的异常记录表单（替代默认 form_dialog）。

    新增时表单不显示“记录编号”（系统自动生成，无需填写/修改），
    编辑时保留显示；其余字段与默认 form_dialog 一致。
    """
    initial = {}
    if rec is not None:
        initial = {f.key: getattr(rec, f.key, None) for f in FIELDS if f.form}
        for k, v in initial.items():
            if hasattr(v, "id"):
                initial[k] = v.id

    # 新增时隐藏记录编号（自动生成），编辑时显示
    form_fields = [f for f in FIELDS if f.form
                   and not (rec is None and f.key == "code")]

    controls = {}
    for f in form_fields:
        controls[f.key] = build_control(page, f, initial.get(f.key, f.default),
                                        initial)
    apply_ref_linkage(FIELDS, controls)

    err = ft.Text("", color=ft.Colors.RED, size=12, visible=False)

    # ---------- 自动解析区域 ----------
    parse_txt = style_field(ft.TextField(
        label="自动解析（粘贴异常描述）",
        multiline=True, min_lines=7, max_lines=12,
        hint_text=(
            "客户名称：洛阳龙门站\n"
            "设备型号：BEV100100D\n"
            "客户性质: 大包\n"
            "报修时间:11月27日\n"
            "维修人员:单培龙\n"
            "故障现象: 开机报错\n"
            "未完成原因:等待厂家远程操控"
        ),
        expand=True,
    ), multiline=True)

    def do_parse(e):
        parsed = _parse_anomaly_text(parse_txt.value or "")
        now = datetime.datetime.now()
        # 车站（直接存文本，不再关联 Station 表）
        if parsed.get("station_name") and "station" in controls:
            controls["station"].value = parsed["station_name"]
            controls["station"].update()
        # 设备型号
        if parsed.get("equipment_model") and "equipment_model" in controls:
            controls["equipment_model"].value = parsed["equipment_model"]
            controls["equipment_model"].update()
        # 客户性质
        if parsed.get("customer_nature") and "customer_nature" in controls:
            controls["customer_nature"].value = parsed["customer_nature"]
            controls["customer_nature"].update()
        # 报修时间：仅 "11月27日" 这类时补足当年
        if parsed.get("report_time") and "report_time" in controls:
            rt = parsed["report_time"]
            if not re.search(r"\d{4}", rt):
                m = re.search(r"(\d{1,2})\s*[月/-]\s*(\d{1,2})", rt)
                if m:
                    rt = f"{now.year}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
            controls["report_time"].value = rt
            controls["report_time"].update()
        # 维修人员（直接存文本，不再关联 Personnel 表）
        if parsed.get("engineer_name") and "engineer" in controls:
            controls["engineer"].value = parsed["engineer_name"]
            controls["engineer"].update()
        # 故障现象
        if parsed.get("fault_desc") and "fault_desc" in controls:
            controls["fault_desc"].value = parsed["fault_desc"]
            controls["fault_desc"].update()
        # 未完成原因
        if parsed.get("unfinished_reason") and "unfinished_reason" in controls:
            controls["unfinished_reason"].value = parsed["unfinished_reason"]
            controls["unfinished_reason"].update()
        page.update()

    parse_btn = ft.FilledButton("解析填充", icon=ft.Icons.CHECK, on_click=do_parse)
    parse_card = ft.Container(
        ft.Column([
            ft.Text("自动解析", size=12, weight=ft.FontWeight.BOLD,
                    color=ft.Colors.GREY_700),
            parse_txt,
            ft.Row([parse_btn], alignment=ft.MainAxisAlignment.END),
        ], spacing=6, tight=True,
           horizontal_alignment=ft.CrossAxisAlignment.STRETCH),
        padding=10, border=ft.Border.all(0.5, ft.Colors.GREY_300),
        border_radius=6, expand=True,
    )

    # ---------- 保存 ----------
    def save(e):
        vals = {}
        try:
            for f in form_fields:
                v = control_value(f, controls[f.key])
                if f.required and (v is None or v == "" or v is False
                                   and f.ftype != "switch"):
                    raise ValueError(f"必填项未填写：{f.label}")
                vals[f.key] = v
        except ValueError as ex:
            err.value = str(ex)
            err.visible = True
            page.update()
            return
        # 编号唯一性校验
        code_val = (vals.get("code") or "").strip()
        if code_val:
            dup = AnomalyRecord.select().where(AnomalyRecord.code == code_val)
            if rec is not None:
                dup = dup.where(AnomalyRecord.id != rec.id)
            if dup.exists():
                err.value = f"编号 {code_val} 已存在，请使用其他编号"
                err.visible = True
                page.update()
                return

        try:
            on_save(vals)
        except Exception as ex:
            err.value = f"保存失败：{ex}"
            err.visible = True
            page.update()
            return
        page.pop_dialog()

    rows = [form_cell(f, controls[f.key]) for f in form_fields]
    content = ft.Column([
        parse_card,
        ft.ResponsiveRow(rows),
        err,
    ], tight=True, scroll=ft.ScrollMode.AUTO,
       horizontal_alignment=ft.CrossAxisAlignment.STRETCH)
    dlg = ft.AlertDialog(
        modal=True, title=dialog_title(page, title),
        content=ft.Container(content, width=780),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("保存", on_click=save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.show_dialog(dlg)


def build(page: ft.Page):
    return crud_view(page, model=AnomalyRecord, title="异常记录", module="anomaly",
                     fields=FIELDS,
                                         auto_code="anomaly", form_width=780,
                     form_builder=anomaly_form_builder, custom_fields=True,
                     auto_complete=("done", "completed_time"))

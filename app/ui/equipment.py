"""设备台账视图：独立表，不再关联客户、车站"""
import flet as ft

from app.models import Equipment
from app.ui.crud import crud_view
from app.ui.widgets import Field


def build(page: ft.Page):
    fields = [
        Field("model", "设备型号", required=True),
        Field("code", "设备编号", required=True),  # 设备自身标号，手工录入
        Field("customer_name", "所属客户", ftype="text"),
        Field("station_name", "所属车站", ftype="text"),
        Field("location", "设备位置", ftype="text"),
        Field("install_date", "安装日期", ftype="date"),
        Field("run_status", "运行状态",
              options=[("in_use", "在用"), ("repairing", "维修中"), ("stopped", "停用")]),
        Field("status", "档案状态",
              options=[("active", "启用"), ("disabled", "停用")]),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Equipment, title="设备", module="equipment",
                     fields=fields, custom_fields=True)

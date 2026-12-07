"""客户管理视图：客户单位 + 车站档案"""
import flet as ft

from app.models import Customer, Station
from app.ui.crud import crud_view
from app.ui.widgets import Field, make_tabs


def customer_view(page: ft.Page):
    fields = [
        Field("code", "客户编号", required=True, formatter=lambda r: r.code),
        Field("name", "客户单位名称", required=True),
        Field("nature", "客户性质",
              options=[("大包", "大包"), ("小包", "小包"), ("其他", "其他")]),
        Field("contact", "联系人"),
        Field("phone", "联系电话"),
        Field("address", "地址"),
        Field("status", "状态",
              options=[("active", "启用"), ("disabled", "停用")]),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Customer, title="客户单位", module="customer",
                     fields=fields, 
                     auto_code="customer", custom_fields=True)


def station_view(page: ft.Page):
    fields = [
        Field("name", "车站名称", required=True),
        Field("customer", "所属客户单位", ftype="ref", ref_model=Customer, required=True),
        Field("contact", "联系人"),
        Field("phone", "联系电话"),
        Field("address", "地址"),
        Field("status", "状态",
              options=[("active", "启用"), ("disabled", "停用")]),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Station, title="车站", module="station",
                     fields=fields, custom_fields=True)


def build(page: ft.Page):
    return make_tabs([
        ("客户单位", ft.Container(customer_view(page), expand=True)),
        ("车站档案", ft.Container(station_view(page), expand=True)),
    ])

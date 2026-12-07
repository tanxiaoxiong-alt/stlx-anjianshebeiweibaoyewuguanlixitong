"""组织管理视图：区域/办事处已并入人员档案，此处保留独立表但不再关联外部"""
import flet as ft

from app.models import Office, Region
from app.ui.crud import crud_view
from app.ui.widgets import Field, form_dialog, make_tabs, snack


def region_view(page: ft.Page):
    fields = [
        Field("name", "区域名称", required=True),
        Field("leader_name", "区域负责人"),
        Field("status", "状态", options=[("active", "启用"), ("disabled", "停用")]),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Region, title="区域", module="region",
                     fields=fields, custom_fields=True)


def compose_office_remark(controls, set_values):
    """备注 = 办事处负责人，联系电话，办公地址（源字段变化时实时刷新，空值自动跳过）"""
    def sync(e=None):
        parts = [controls[k].value for k in ("leader_name", "phone", "address")
                 if controls.get(k) and controls[k].value]
        set_values({"remark": "，".join(parts)})

    for k in ("leader_name", "phone", "address"):
        c = controls.get(k)
        if c is not None:
            c.on_change = sync
    sync()


def office_view(page: ft.Page):
    fields = [
        Field("name", "办事处名称", required=True),
        Field("leader_name", "办事处负责人"),
        Field("city", "所在区域"),
        Field("address", "办公地址"),
        Field("phone", "联系电话"),
        Field("status", "状态", options=[("active", "启用"), ("disabled", "停用")]),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Office, title="办事处", module="office",
                     fields=fields, compose=compose_office_remark, custom_fields=True)


def build(page: ft.Page):
    return make_tabs([
        ("办事处", ft.Container(office_view(page), expand=True)),
        ("区域", ft.Container(region_view(page), expand=True)),
    ])

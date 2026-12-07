"""快运管理视图（独立功能模块）"""
import flet as ft

from app.models import Logistics
from app.ui.crud import crud_view
from app.ui.widgets import Field

# 物流状态（默认待处理）
LOGISTICS_STATUS = [("pending", "待处理"), ("processed", "已处理")]
# 付款方式（默认自费）
PAY_TYPES = [("self", "自费"), ("monthly", "月结")]


def build(page: ft.Page):
    fields = [
        Field("expense_date", "日期", ftype="date", required=True),
        Field("project_name", "项目名称", required=True),
        Field("item_content", "物品内容"),
        Field("express_address", "收货地址"),
        Field("tracking_no", "快递单号"),
        Field("pay_type", "付款方式", options=PAY_TYPES),
        Field("status", "状态", options=LOGISTICS_STATUS),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Logistics, title="快运管理",
                     module="logistics", fields=fields,
                     order_by=[Logistics.expense_date.desc(),
                               Logistics.id.desc()], custom_fields=True)
"""任务管理视图"""
import flet as ft

from app.models import Attachment, Task
from app.ui.crud import crud_view
from app.ui.widgets import Field


def _attach_count(r) -> str:
    """任务附件数量（附件上传/打开/删除见行内“附件”按钮）"""
    n = Attachment.select().where(Attachment.biz_type == "task",
                                  Attachment.biz_id == r.id).count()
    return f"{n} 个" if n else "-"


def build(page: ft.Page):
    fields = [
        Field("code", "任务编号", required=True),  # 留空自动生成（auto_code）
        Field("title", "任务标题", required=True),
        Field("content", "任务内容", ftype="multiline"),
        Field("task_time", "任务时间", ftype="datetime", required=True),
        Field("owner_name", "负责人", ftype="text", required=True),
        Field("customer_name", "关联客户", ftype="text", form=False, column=False),
        Field("equipment_name", "关联设备", ftype="text", form=False, column=False),
        Field("remind_enabled", "是否提醒", ftype="switch", column=False),
        Field("remind_time", "提醒时间", ftype="datetime", column=False),
        Field("status", "状态",
              options=[(k, v) for k, v in Task.STATUS_LABELS.items()],
              formatter=lambda r: Task.STATUS_LABELS.get(r.status)),
        # 完成任务时间：默认空（不预填当前时间），表单可填可改，
        # 状态变已完成且原本没有完成时间时自动填入
        Field("completed_time", "完成任务时间", ftype="datetime", no_default=True),
        Field("_attach_count", "附件", form=False, column=False,
              formatter=_attach_count),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Task, title="任务", module="task",
                     fields=fields,
                                         auto_code="task", custom_fields=True,
                     auto_complete=("done", "completed_time"))
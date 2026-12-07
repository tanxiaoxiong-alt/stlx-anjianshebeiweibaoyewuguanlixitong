"""组织与人员视图：人员档案 CRUD + 调派记录标签页"""
import datetime

import flet as ft

from app.models import Personnel, TransferRecord
from app.services.helpers import log_op
from app.ui.crud import crud_view
from app.ui.widgets import Field


def _personnel_name(pid):
    p = Personnel.get_or_none(Personnel.id == pid) if pid else None
    return p.name if p else "-"


def _role_label(v):
    """多选岗位（逗号分隔 key）转中文标签"""
    if not v:
        return "-"
    return "、".join(Personnel.ROLE_LABELS.get(k, k)
                     for k in str(v).split(",") if k)


# ================= 人员档案 =================
def personnel_view(page: ft.Page, transfer_refresh=None):
    # 保存前快照旧值（此时记录尚未被修改），用于自动生成调派留痕
    old_snapshot = {}

    def _before_save(rec, is_create):
        old_snapshot.clear()
        if not is_create and rec is not None:
            old_snapshot.update({k: getattr(rec, k, None)
                                 for k in ("region_name", "office_name", "role")})

    def _record_transfer(rec, created):
        """人员区域/办事处/角色变更时自动生成调派记录"""
        if created:
            return
        if not old_snapshot:
            return
        changes = []
        if old_snapshot.get("region_name") != rec.region_name:
            changes.append(f"区域：{old_snapshot.get('region_name') or '-'} → "
                           f"{rec.region_name or '-'}")
        if old_snapshot.get("office_name") != rec.office_name:
            changes.append(f"办事处：{old_snapshot.get('office_name') or '-'} → "
                           f"{rec.office_name or '-'}")
        if old_snapshot.get("role") != rec.role:
            changes.append(f"角色：{_role_label(old_snapshot.get('role'))} → "
                           f"{_role_label(rec.role)}")
        if changes:
            TransferRecord.create(
                personnel_id=rec.id,
                old_region_name=old_snapshot.get("region_name") or "",
                new_region_name=rec.region_name or "",
                old_office_name=old_snapshot.get("office_name") or "",
                new_office_name=rec.office_name or "",
                old_role=old_snapshot.get("role") or "",
                new_role=rec.role or "",
                reason="；".join(changes),
            )
            log_op("personnel", "transfer", "personnel", rec.id, "；".join(changes))
            if transfer_refresh:
                try:
                    transfer_refresh()
                except Exception:
                    pass

    fields = [
        Field("name", "姓名", required=True),
        Field("emp_no", "工号", required=True),
        Field("role", "岗位角色", ftype="multichoice",
              options=[(k, v) for k, v in Personnel.ROLE_LABELS.items()],
              formatter=lambda r: r.role_label()),
        Field("region_name", "所属区域", ftype="text"),
        Field("office_name", "所属办事处", ftype="text"),
        Field("phone", "手机号码", required=True),
        Field("email", "邮箱", column=False),
        Field("work_status", "在职状态",
              options=[("active", "在职"), ("resigned", "离职"), ("disabled", "停用")],
              formatter=lambda r: {"active": "在职", "resigned": "离职",
                                   "disabled": "停用"}.get(r.work_status)),
        Field("hire_date", "入职日期", ftype="date"),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return crud_view(page, model=Personnel, title="人员", module="personnel",
                     fields=fields,
                     on_before_save=_before_save,
                     on_after_save=_record_transfer, custom_fields=True)


# ================= 调派记录（由系统自动生成，只读展示） =================
def transfer_view(page: ft.Page):
    fields = [
        Field("personnel_id", "人员", ftype="ref", ref_model=Personnel,
              ref_active_only=False,
              formatter=lambda r: _personnel_name(r.personnel_id)),
        Field("old_region_name", "原区域"),
        Field("new_region_name", "新区域"),
        Field("old_office_name", "原办事处"),
        Field("new_office_name", "新办事处"),
        Field("old_role", "原岗位", column=False,
              formatter=lambda r: _role_label(r.old_role)),
        Field("new_role", "新岗位", column=False,
              formatter=lambda r: _role_label(r.new_role)),
        Field("reason", "调派原因", ftype="multiline"),
        Field("operator", "登记人", form=False),
        Field("created_at", "调派时间", ftype="datetime", form=False,
              formatter=lambda r: f"{r.created_at:%Y-%m-%d %H:%M}"),
    ]
    return crud_view(page, model=TransferRecord, title="调派记录", module="transfer",
                     fields=fields, custom_fields=True,
                                allow_add=False)

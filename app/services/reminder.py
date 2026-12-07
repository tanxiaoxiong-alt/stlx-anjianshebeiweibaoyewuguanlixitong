"""后台提醒扫描：履约节点提前提醒 + 异常/任务到点闹铃"""
import datetime
import threading

import flet as ft

from app.models import AnomalyRecord, ContractNode, SysConfig, Task


def _beep():
    """Windows 闹铃提示音"""
    try:
        import winsound
        for _ in range(3):
            winsound.Beep(1000, 400)
    except Exception:
        pass


class ReminderService:
    """每 60 秒扫描一次，到点通过回调通知 UI 弹窗+闹铃"""

    def __init__(self, page: ft.Page, on_alert):
        self.page = page
        self.on_alert = on_alert  # callable(title, content)
        self._shown = set()       # (kind, id, key) 去重，避免重复弹窗
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.wait(60):
            try:
                self.scan()
            except Exception:
                pass

    def _fire(self, kind, obj_id, key, title, content):
        tag = (kind, obj_id, key)
        if tag in self._shown:
            return
        self._shown.add(tag)
        self.on_alert(title, content)

    def scan(self):
        if SysConfig.get_value("alarm.enabled", "1") != "1":
            return
        today = datetime.date.today()
        now = datetime.datetime.now()

        # 1. 履约节点：进入提前提醒窗口且未完成（每天提醒一次）
        for n in ContractNode.select().where(
                ContractNode.status != "completed",
                ContractNode.cycle_flag == "normal"):
            start = n.due_date - datetime.timedelta(days=n.advance_remind_days)
            if start <= today <= n.due_date:
                left = (n.due_date - today).days
                desc = f"已逾期{-left}天" if left < 0 else f"剩余{left}天"
                self._fire("node", n.id, today.isoformat(),
                           f"履约节点提醒 · {desc}",
                           f"{n.contract.name}\n{n.node_name}（{n.node_no}）\n"
                           f"负责人：{n.owner_name or '-'}\n"
                           f"到期日期：{n.due_date:%Y-%m-%d} · {desc}")
        # 逾期已久的节点也要持续提醒（窗口下限控制，避免无限弹出）
        for n in ContractNode.select().where(
                ContractNode.status != "completed",
                ContractNode.cycle_flag == "normal",
                ContractNode.due_date < today):
            self._fire("node_overdue", n.id, today.isoformat(),
                       "履约节点逾期提醒",
                       f"{n.contract.name}\n{n.node_name}（{n.node_no}）已逾期，"
                       f"请尽快处理。")

        # 2. 异常记录：到点闹铃
        for a in AnomalyRecord.select().where(
                AnomalyRecord.remind_enabled == True,  # noqa: E712
                AnomalyRecord.status != "done",
                AnomalyRecord.remind_time.is_null(False)):
            if a.remind_time <= now:
                self._fire("anomaly", a.id, a.remind_time.isoformat(),
                           "异常记录闹铃提醒",
                           f"{a.code} {AnomalyRecord.TYPE_LABELS.get(a.anomaly_type, '')}\n"
                           f"状态：{AnomalyRecord.STATUS_LABELS.get(a.status)}")

        # 3. 任务：到点闹铃
        for t in Task.select().where(
                Task.remind_enabled == True,  # noqa: E712
                Task.status != "done",
                Task.remind_time.is_null(False)):
            if t.remind_time <= now:
                self._fire("task", t.id, t.remind_time.isoformat(),
                           "任务闹铃提醒", f"{t.code} {t.title}")

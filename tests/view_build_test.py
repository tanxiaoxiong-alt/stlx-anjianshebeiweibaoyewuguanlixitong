"""无头验证：所有视图构建不抛异常"""
import sys, os, types
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flet as ft

# 构造最小 mock page
page = types.SimpleNamespace(
    overlay=[], services=[], title="mock", update=lambda *a, **k: None,
    open=lambda *a, **k: None, close=lambda *a, **k: None,
    show_dialog=lambda *a, **k: None, pop_dialog=lambda *a, **k: None,
)
page.window = types.SimpleNamespace(width=1280, height=820, hide=lambda: None,
                                    show=lambda: None, destroy=lambda: None)

from app.models import init_db
init_db()
db_open = True

from app.ui import customers, equipment, logistics, offices, personnel, anomalies, tasks, contracts, todo_center, settings, reimbursement

def apply_theme(mode): pass
def navigate(name): pass

builders = {
    "customers": lambda: customers.build(page),
    "equipment": lambda: equipment.build(page),
    "personnel": lambda: personnel.build(page),
    "anomalies": lambda: anomalies.build(page),
    "tasks": lambda: tasks.build(page),
    "reimbursement": lambda: reimbursement.build(page),
    "logistics": lambda: logistics.build(page),
    "contracts": lambda: contracts.build(page),
    "offices": lambda: offices.build(page),
    "settings": lambda: settings.build(page, apply_theme),
    "todo": lambda: todo_center.build(page, navigate),
}
for name, fn in builders.items():
    try:
        view = fn()
        print(f"{name:12s} 构建OK {'(refresh已挂接)' if hasattr(view, 'refresh') else ''}")
    except Exception as ex:
        print(f"{name:12s} 失败: {type(ex).__name__}: {ex}")
        raise
print("\n=== 全部视图构建通过 ===")

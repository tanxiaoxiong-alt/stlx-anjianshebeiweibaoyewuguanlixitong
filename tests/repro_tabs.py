"""最小复现：真实桌面页面中构建 合同管理 / 组织人员 视图"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import flet as ft
from app.models import init_db
init_db()

def main(page: ft.Page):
    page.title = "repro"

    def build_now():
        try:
            from app.ui import contracts, offices, personnel
            v1 = contracts.build(page)
            v2 = ft.Tabs(selected_index=0, tabs=[
                ft.Tab(text="办事处", content=ft.Container(offices.office_view(page), expand=True)),
                ft.Tab(text="区域", content=ft.Container(offices.region_view(page), expand=True)),
                ft.Tab(text="人员档案", content=ft.Container(personnel.build(page), expand=True)),
            ], expand=True)
            page.add(v1, v2)
            page.update()
            print("REPRO_OK: 合同+组织视图已在真实页面构建")
        except Exception:
            import traceback
            traceback.print_exc()
            print("REPRO_FAIL")

    page.add(ft.Text("auto build..."))
    build_now()

ft.app(target=main)

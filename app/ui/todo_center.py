"""待办中心：统计看板 + 聚合待办列表"""
import datetime

import flet as ft

from app.models import AnomalyRecord, ContractNode, Task
from app.services import todo, helpers
from app.services.contracts import threshold_days
from app.ui.widgets import confirm, snack

STATUS_COLORS = {
    "not_due": ft.Colors.BLUE_400,
    "pending": ft.Colors.ORANGE_400,
    "open": ft.Colors.RED_400,
    "processing": ft.Colors.AMBER_600,
    "completed": ft.Colors.GREEN_400,
    "done": ft.Colors.GREEN_400,
}

SOURCE_COLORS = {
    "合同管理": ft.Colors.INDIGO_300,
    "异常管理": ft.Colors.RED_300,
    "任务管理": ft.Colors.BLUE_300,
}


def build(page: ft.Page, navigate):
    threshold = threshold_days()
    state = {"source": None, "q": "", "page": 0}

    def card(label, value, key, color):
        return ft.Container(
            content=ft.Column([
                ft.Text(str(value), size=28, weight=ft.FontWeight.BOLD, color=color),
                ft.Text(label, size=12, color=ft.Colors.GREY_600),
            ], spacing=2, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
            expand=True, padding=16, border_radius=10,
            bgcolor=ft.Colors.with_opacity(0.08, color),
            on_click=lambda e, k=key: (state.__setitem__("source", k),
                                       refresh(),
                                       source_dd.__setattr__("value", k),
                                       source_dd.update()),
        )

    stats_row = ft.Row([], spacing=12)

    _COL_WEIGHTS = [0.8, 2.0, 1.0, 1.0, 1.5, 1.2, 0.8, 0.8, 1.0, 1.5]
    _COL_LABELS = ["来源", "事项标题", "类型", "负责人", "所属办事处/车站",
                   "到期/提醒时间", "剩余/逾期", "闹铃", "状态", "操作"]
    _COL_SPACING = 14

    table = ft.DataTable(columns=[], column_spacing=_COL_SPACING)
    table.expand = True  # 撑满容器宽度，避免内容居中留白

    col_w = {}   # {列索引: 列宽}，窗口大小变化时随 refresh 重算

    def _rebuild_columns():
        """按当前可用宽度按权重重算各列宽度，并重建表格列头"""
        nonlocal col_w
        avail = helpers.avail_width(page)
        # 留出安全余量，避免 page.window.width 不准导致表格总宽超出容器
        safe_avail = int(avail * 0.95)
        spacing_total = _COL_SPACING * (len(_COL_LABELS) - 1)
        budget = max(160, safe_avail - spacing_total - 24)
        total_w = sum(_COL_WEIGHTS)
        min_w = 48
        # 按权重算基础宽度
        base = [budget * w / total_w for w in _COL_WEIGHTS]
        base = [max(min_w, w) for w in base]
        # 若总宽超出预算，按比例缩放并保证最小宽度
        cur_total = sum(base)
        if cur_total > budget:
            scale = budget / cur_total
            base = [max(min_w, w * scale) for w in base]
        col_w = dict(enumerate(base))
        cols = []
        for i, label in enumerate(_COL_LABELS):
            cols.append(ft.DataColumn(ft.Container(
                ft.Text(label, weight=ft.FontWeight.BOLD, no_wrap=True,
                        max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                        tooltip=label),
                width=col_w.get(i, 100), height=32,
                alignment=ft.Alignment(0, 0),
                clip_behavior=ft.ClipBehavior.HARD_EDGE)))
        table.columns = cols

    def source_key_of(item):
        return {"contract": "due_nodes", "anomaly": "open_anomalies",
                "task": "processing_tasks"}.get(item["source_key"])

    def do_complete(item):
        obj = item["obj"]
        if item["source_key"] == "contract":
            from app.services.contracts import complete_node
            complete_node(obj)
        else:
            obj.status = "done"
            # 异常/任务标记完成时自动记录完成时间；已有完成时间不覆盖
            # （与异常管理、任务管理表单保存时的自动填写规则一致）
            if item["source_key"] in ("anomaly", "task") \
                    and not getattr(obj, "completed_time", None):
                obj.completed_time = datetime.datetime.now()
            obj.save()
        snack(page, "已完成，已从待办移除")
        refresh()

    def make_complete_handler(item):
        def handler(e):
            confirm(page, f"确认完成：{item['title']}？",
                    lambda e: do_complete(item))
        return handler

    def render():
        nonlocal page_size
        _rebuild_columns()   # 窗口大小可能变化，列宽按最新可用宽度重算
        items = todo.build_todo_items(threshold)
        st = todo.stats(threshold)
        stats_row.controls = [
            card("待办总数", st["todo_total"], None, ft.Colors.INDIGO_400),
            card("临期/逾期合同节点", st["due_nodes"], "due_nodes", ft.Colors.ORANGE_400),
            card("未闭环异常", st["open_anomalies"], "open_anomalies", ft.Colors.RED_400),
            card("处理中任务", st["processing_tasks"], "processing_tasks",
                 ft.Colors.BLUE_400),
            card("本月新增异常", st["month_anomalies"], None, ft.Colors.PURPLE_400),
        ]

        total = len(items)
        max_page = max(0, (total - 1) // page_size)
        if state["page"] > max_page:
            state["page"] = max_page
        paged_items = items[state["page"] * page_size:(state["page"] + 1) * page_size]

        today = datetime.date.today()

        def cell(ctrl, idx):
            """给单元格加宽度容器，内容不超出列宽，行内垂直居中"""
            w = col_w.get(idx, 100)
            return ft.DataCell(ft.Container(ctrl, width=w, height=32,
                                            alignment=ft.Alignment(0, 0)))

        rows = []
        for it in paged_items:
            if state["source"] and source_key_of(it) != state["source"]:
                continue
            if state["q"]:
                haystack = " ".join(str(it.get(k, "") or "") for k in
                                    ("source", "title", "type", "owner", "org", "time", "code", "status"))
                if state["q"] not in haystack:
                    continue
            if it["source_key"] == "contract" and isinstance(it["obj"], ContractNode):
                days = (it["obj"].due_date - today).days
                day_txt = f"逾期{-days}天" if days < 0 else f"剩余{days}天"
                day_color = ft.Colors.RED_400 if days < 0 else ft.Colors.ORANGE_400
            else:
                day_txt = "-"
                day_color = None
            rows.append(ft.DataRow(cells=[
            cell(ft.Container(ft.Text(it["source"], size=12, color=ft.Colors.WHITE),
                              bgcolor=SOURCE_COLORS.get(it["source"], ft.Colors.GREY_300),
                              padding=3, border_radius=4,
                              alignment=ft.Alignment(0, 0)), 0),
            cell(ft.Container(ft.Text(it["title"], size=13,
                                      no_wrap=True, max_lines=1,
                                      overflow=ft.TextOverflow.ELLIPSIS),
                              tooltip=it["title"]), 1),
            cell(ft.Text(it["type"], size=13,
                         no_wrap=True, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS,
                         tooltip=it["type"]), 2),
            cell(ft.Text(it["owner"], size=13,
                         no_wrap=True, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS,
                         tooltip=it["owner"]), 3),
            cell(ft.Text(it["org"], size=13,
                         no_wrap=True, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS,
                         tooltip=it["org"]), 4),
            cell(ft.Text(it["time"], size=13,
                         no_wrap=True, max_lines=1,
                         overflow=ft.TextOverflow.ELLIPSIS,
                         tooltip=it["time"]), 5),
            cell(ft.Text(day_txt, size=13, color=day_color,
                         weight=ft.FontWeight.BOLD if day_txt.startswith("逾期") else None), 6),
            cell(ft.Icon(ft.Icons.NOTIFICATIONS_ACTIVE if it["remind"]
                         else ft.Icons.NOTIFICATIONS_OFF,
                         size=16, color=ft.Colors.ORANGE_400 if it["remind"]
                         else ft.Colors.GREY_400), 7),
            cell(ft.Container(
                ft.Text({
                    "contract": ContractNode.STATUS_LABELS,
                    "anomaly": AnomalyRecord.STATUS_LABELS,
                    "task": Task.STATUS_LABELS,
                }.get(it["source_key"], {}).get(it["status"], it["status"]),
                    size=12),
                bgcolor=ft.Colors.with_opacity(0.15,
                                               STATUS_COLORS.get(it["status"], ft.Colors.GREY)),
                padding=3, border_radius=4,
                alignment=ft.Alignment(0, 0)), 8),
            cell(ft.Row([
                ft.FilledTonalButton("处理", on_click=lambda e, i=it: navigate(
                    {"contract": "contracts", "anomaly": "anomalies",
                     "task": "tasks"}[i["source_key"]],
                    {"kind": i["source_key"], "id": i["obj"].id})),
                ft.IconButton(ft.Icons.CHECK, icon_size=18, tooltip="标记完成",
                              on_click=make_complete_handler(it)),
            ], tight=True), 9),
        ]))
        # 每次刷新重新读取页大小，确保 SysConfig 修改后生效
        page_size = helpers.get_page_size()
        size_txt.content.value = f"每页 {page_size} 条"
        table.rows = rows
        count_txt.content.value = f"共 {total} 条待办"
        page_txt.content.value = f"第 {state['page'] + 1} 页 / 共 {max_page + 1} 页"
        first_btn.disabled = state["page"] <= 0
        prev_btn.disabled = state["page"] <= 0
        next_btn.disabled = state["page"] >= max_page
        for c in (first_btn, prev_btn, next_btn, page_txt, size_txt, count_txt):
            try:
                c.update()
            except Exception:
                pass

    def refresh(e=None):
        render()
        view.update()

    def reset(e=None):
        """切换页面时重置搜索与筛选状态，避免残留上次的查询条件"""
        state["q"] = ""
        state["source"] = None
        state["highlight_id"] = None
        state["page"] = 0
        search.value = ""
        source_dd.value = None
        refresh()

    _TOOLBAR_HEIGHT = 30

    source_dd = ft.Dropdown(label="来源", width=150, dense=True, height=_TOOLBAR_HEIGHT,
                            content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                            options=[ft.dropdown.Option(key="", text="全部"),
                                     ft.dropdown.Option(key="due_nodes", text="合同节点"),
                                     ft.dropdown.Option(key="open_anomalies", text="异常"),
                                     ft.dropdown.Option(key="processing_tasks", text="任务")],
                            on_select=lambda e: (state.__setitem__("source",
                                                                    e.control.value or None),
                                                 refresh()))
    def _on_search(e=None):
        state["q"] = search.value or ""
        refresh()

    search = ft.TextField(label="搜索标题/负责人", width=220, dense=True,
                          height=_TOOLBAR_HEIGHT,
                          content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                          on_change=_on_search, on_submit=_on_search)
    search.on_blur = _on_search

    # ---------- 分页 ----------
    page_size = helpers.get_page_size()
    page_txt = ft.Container(
        ft.Text(f"第 1 页 / 共 1 页", size=12, color=ft.Colors.GREY_600),
        height=_TOOLBAR_HEIGHT, alignment=ft.Alignment(0, 0))
    size_txt = ft.Container(
        ft.Text(f"每页 {page_size} 条", size=12, color=ft.Colors.GREY_600),
        height=_TOOLBAR_HEIGHT, alignment=ft.Alignment(0, 0))
    count_txt = ft.Container(
        ft.Text(f"共 0 条待办", size=12, color=ft.Colors.GREY_600),
        height=_TOOLBAR_HEIGHT, alignment=ft.Alignment(0, 0))

    def go_page(delta):
        state["page"] = max(0, state["page"] + delta)
        refresh()

    def go_first(e):
        state["page"] = 0
        refresh()

    first_btn = ft.TextButton("首页", on_click=go_first, height=_TOOLBAR_HEIGHT)
    prev_btn = ft.TextButton("上一页", on_click=lambda e: go_page(-1),
                             height=_TOOLBAR_HEIGHT)
    next_btn = ft.TextButton("下一页", on_click=lambda e: go_page(1),
                             height=_TOOLBAR_HEIGHT)

    pager_row = ft.Row([
        first_btn, prev_btn, page_txt, next_btn,
        ft.VerticalDivider(width=1, color=ft.Colors.GREY_300),
        size_txt, count_txt,
    ], spacing=10, alignment=ft.MainAxisAlignment.END,
       vertical_alignment=ft.CrossAxisAlignment.CENTER, expand=True)

    pager_bar = ft.Container(
        pager_row,
        alignment=ft.Alignment(1, 0),
        padding=ft.Padding(0, 8, 8, 0))

    view = ft.Column([
        stats_row,
        ft.Row([source_dd, search], spacing=10,
               height=56, scroll=ft.ScrollMode.AUTO,
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Container(
            ft.Column([table], expand=True, spacing=0,
                      scroll=ft.ScrollMode.AUTO),
            expand=True, border=ft.Border.all(0.5, ft.Colors.GREY_300),
            border_radius=6, padding=8),
        pager_bar,
    ], expand=True, spacing=5)
    view.refresh = refresh
    view.reset = reset
    # 窗口大小变化时重算列宽，让表格随窗口缩放
    _orig_resize = getattr(page, "on_resize", None)
    def _on_resize(e=None):
        try:
            if callable(_orig_resize):
                _orig_resize(e)
        except Exception:
            pass
        try:
            refresh()
        except Exception:
            pass
    page.on_resize = _on_resize

    render()
    return view

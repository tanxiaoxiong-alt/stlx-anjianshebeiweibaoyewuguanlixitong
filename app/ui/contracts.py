"""合同管理视图：合同台账 + 履约节点 + 日历视图"""
import calendar
import datetime
from functools import reduce
from operator import or_

import flet as ft

from app.models import Contract, ContractNode
from app.services import contracts as node_svc
from app.services.helpers import log_op
from app.ui.crud import crud_view, fit_widths, row_icon_button
from app.ui.widgets import (Field, SearchSelect, apply_ref_linkage,
                            build_control, confirm, control_value, dialog_title,
                            form_cell, form_dialog, make_tabs, snack, style_field)


# ================= 合同字段（台账表格与专属表单共用） =================
CONTRACT_FIELDS = [
    Field("code", "合同编号"),          # 留空自动生成（auto_code="contract"）
    Field("name", "合同名称", required=True),
    Field("customer_name", "客户单位", ftype="text"),
    Field("party_a", "甲方", column=False),
    Field("party_b", "乙方", column=False,
          default="北京舜天龙兴信息技术有限公司"),
    Field("amount", "合同金额", ftype="number"),
    Field("region_name", "履约区域", ftype="text"),
    Field("owner_name", "合同负责人", ftype="text"),
    Field("effective_date", "生效日期", ftype="date", required=True),
    Field("expire_date", "到期日期", ftype="date", required=True),
    Field("status", "合同状态",
          options=[(k, v) for k, v in Contract.STATUS_LABELS.items()],
          formatter=lambda r: Contract.STATUS_LABELS.get(r.status)),
    Field("remark", "备注", ftype="multiline", column=False),
]

CYCLE_OPTIONS = [("", "不启用")] + [
    (k, v) for k, v in ContractNode.CYCLE_LABELS.items() if k != "once"]
PLAN_TYPES = [("inspection", "巡检"), ("maintenance", "保养"),
              ("training", "培训")]


# ================= 合同专属表单（计划 + 手动回款期次） =================
def contract_form_builder(page: ft.Page, title: str, rec, on_save):
    """添加/编辑合同时直接配置节点：巡检/保养/培训计划 + 手动回款期次"""
    today = datetime.date.today()
    initial = {}
    if rec:
        for f in CONTRACT_FIELDS:
            initial[f.key] = getattr(rec, f.key, None)
    else:
        initial = {"effective_date": today,
                   "expire_date": today.replace(year=today.year + 1)}

    controls = {}
    for f in CONTRACT_FIELDS:
        controls[f.key] = build_control(page, f, initial.get(f.key, f.default), initial)

    plan_cfg, pay_cfg = node_svc.load_plan_from_nodes(rec) if rec else ({}, [])
    plan_ctls = {}

    def plan_block(node_type, label):
        cfg = plan_cfg.get(node_type, {})
        freq = SearchSelect(page, label=f"{label}频率", width=190,
                            options=[ft.dropdown.Option(key=k, text=v)
                                     for k, v in CYCLE_OPTIONS],
                            value=cfg.get("cycle") or "")
        f_first = Field(f"first_{node_type}", f"首次{label}日期", ftype="date")
        c_first = build_control(page, f_first, cfg.get("first_date") or today)
        f_owner = Field(f"owner_{node_type}", "负责人", ftype="text")
        c_owner = build_control(page, f_owner, cfg.get("owner"))
        plan_ctls[node_type] = {"freq": freq, "first_field": f_first,
                                "first": c_first, "owner_field": f_owner,
                                "owner": c_owner, "advance": cfg.get("advance") or 3}
        return ft.Container(
            ft.Column([
                ft.Text(f"{label}计划", size=14, weight=ft.FontWeight.BOLD),
                ft.Row([freq.control, ft.Container(c_first, width=210),
                        ft.Container(c_owner, width=230)],
                       spacing=14, wrap=True),
            ], spacing=8),
            padding=12, border=ft.Border.all(0.5, ft.Colors.GREY_400),
            border_radius=8)

    # ---------- 回款计划：完全手动添加期次 ----------
    pay_col = ft.Column([], spacing=8)
    pay_rows = []

    def renumber():
        for i, en in enumerate(pay_rows, 1):
            en["seq"].value = f"第{i}期"

    def try_update(c):
        try:
            c.update()
        except Exception:
            pass

    def remove_row(entry):
        if entry in pay_rows:
            pay_rows.remove(entry)
        if entry["row"] in pay_col.controls:
            pay_col.controls.remove(entry["row"])
        renumber()
        try_update(pay_col)

    def add_pay(data=None):
        data = data or {}
        seq = ft.Text(f"第{len(pay_rows) + 1}期", width=44, size=12)
        amount = style_field(ft.TextField(
            hint_text="金额", width=120,
            keyboard_type=ft.KeyboardType.NUMBER,
            value="" if data.get("amount") is None else str(data["amount"])))
        f_due = Field(f"pay_due_{len(pay_rows) + 1}", "回款日期", ftype="date")
        c_due = build_control(page, f_due, data.get("due_date"))
        remark = style_field(ft.TextField(
            hint_text="备注", width=170, value=data.get("remark") or ""))
        advance = style_field(ft.TextField(
            hint_text="提前提醒", width=100,
            keyboard_type=ft.KeyboardType.NUMBER,
            value=str(data.get("advance")
                      if data.get("advance") is not None else 7)))
        del_btn = ft.IconButton(ft.Icons.CLOSE, icon_size=18,
                                icon_color=ft.Colors.RED_400, tooltip="删除该期次")
        row = ft.Row([seq, ft.Container(amount, width=120),
                      ft.Container(c_due, width=190), ft.Container(remark, width=170),
                      ft.Container(advance, width=100), ft.Text("天提醒", size=12),
                      del_btn], spacing=8,
                     vertical_alignment=ft.CrossAxisAlignment.CENTER, wrap=True)
        entry = {"seq": seq, "amount": amount, "due_field": f_due, "due": c_due,
                 "remark": remark, "advance": advance, "row": row}
        del_btn.on_click = lambda e, en=entry: remove_row(en)
        pay_rows.append(entry)
        pay_col.controls.append(row)

    for p in pay_cfg:
        add_pay(p)

    def on_add_pay(e):
        add_pay()
        try_update(pay_col)

    err = ft.Text("", color=ft.Colors.RED_400, size=12, visible=False)

    def show_err(msg):
        err.value = msg
        err.visible = True
        try_update(err)

    def submit(e):
        vals = {}
        try:
            for f in CONTRACT_FIELDS:
                if not f.form:
                    continue
                v = control_value(f, controls[f.key])
                if f.required and (v is None or v == ""):
                    raise ValueError(f"必填项未填写：{f.label}")
                vals[f.key] = v
            if vals.get("effective_date") and vals.get("expire_date") and \
                    vals["expire_date"] < vals["effective_date"]:
                raise ValueError("到期日期不得早于生效日期")

            plans = {}
            for node_type, label in PLAN_TYPES:
                pc = plan_ctls[node_type]
                cycle = pc["freq"].value or ""
                if not cycle:
                    continue
                first = control_value(pc["first_field"], pc["first"])
                if not first:
                    raise ValueError(f"请填写首次{label}日期")
                owner_name = control_value(pc["owner_field"], pc["owner"]) or ""
                plans[node_type] = {
                    "cycle": cycle, "first_date": first,
                    "owner": owner_name, "advance": pc["advance"]}

            payments = []
            for en in pay_rows:
                due = control_value(en["due_field"], en["due"])
                amt = (en["amount"].value or "").strip()
                if not due and not amt:
                    continue
                if not due:
                    raise ValueError("回款期次请填写回款日期")
                adv = (en["advance"].value or "").strip()
                payments.append({
                    "amount": float(amt) if amt else None,
                    "due_date": due,
                    "remark": (en["remark"].value or "").strip(),
                    "advance": int(float(adv)) if adv else 7})
        except (ValueError, TypeError) as ex:
            show_err(str(ex))
            return
        try:
            saved = on_save(vals)
            if saved is None:
                return
            n = node_svc.generate_plan_nodes(saved, plans, payments)
            if _node_refresh_cb:
                _node_refresh_cb()
            snack(page, f"合同已保存，按计划生成 {n} 个履约节点")
        except Exception as ex:
            show_err(f"保存失败：{ex}")
            return
        page.pop_dialog()

    section = lambda t: ft.Text(t, size=15, weight=ft.FontWeight.BOLD)
    base_rows = [form_cell(f, controls[f.key])
                 for f in CONTRACT_FIELDS if f.form]

    body = ft.Column([
        section("基本信息"),
        ft.ResponsiveRow(base_rows),
        ft.Divider(),
        section("履约计划"),
        ft.Text("设置频率后按周期生成首期节点，完成节点后自动滚动下一期；"
                "不启用则不会生成该类节点。", size=12, color=ft.Colors.GREY_600),
        *[plan_block(k, v) for k, v in PLAN_TYPES],
        ft.Divider(),
        section("回款计划"),
        ft.Row([ft.Text("回款期次由您手动添加，系统不会自动生成。",
                        size=12, color=ft.Colors.GREY_600),
                ft.OutlinedButton("+ 添加回款期次", on_click=on_add_pay)],
               alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
        pay_col,
        ft.Text("保存后将按此处计划重建未完成节点（已完成节点保留）。",
                size=11, color=ft.Colors.GREY_500),
        err,
    ], spacing=10, tight=True, scroll=ft.ScrollMode.AUTO)

    dlg = ft.AlertDialog(
        modal=True, title=dialog_title(page, title),
        content=ft.Container(body, width=880, height=560),
        actions=[ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
                 ft.FilledButton("保存", on_click=submit)])
    page.show_dialog(dlg)


# ================= 合同台账 =================
_node_refresh_cb = None    # 由 build() 注册，合同保存/删除后刷新履约节点视图


def contract_view(page: ft.Page):
    fields = CONTRACT_FIELDS

    def _refresh_nodes(rec_id=None):
        if _node_refresh_cb:
            _node_refresh_cb()

    return crud_view(page, model=Contract, title="合同", module="contract",
                     fields=fields, 
                     auto_code="contract", form_builder=contract_form_builder,
                     on_after_delete=_refresh_nodes, custom_fields=True)


# ================= 履约节点 =================
def node_view(page: ft.Page):
    state = {"q": "", "ntype": None, "status": None, "highlight_id": None}

    def query():
        q = ContractNode.select().join(Contract)
        if state["q"]:
            # 搜索框覆盖节点列表全部列：编号/名称/负责人/区域/到期日期/合同名
            kw = state["q"]
            conds = [ContractNode.node_no.contains(kw),
                     ContractNode.node_name.contains(kw),
                     ContractNode.owner_name.contains(kw),
                     ContractNode.region_name.contains(kw),
                     ContractNode.due_date.contains(kw),
                     Contract.name.contains(kw)]
            # 下拉字段（类型/循环/状态/标记）：除匹配存储值外，按中文标签反查
            for fld, labels in (
                    (ContractNode.node_type, ContractNode.NODE_TYPE_LABELS),
                    (ContractNode.cycle, ContractNode.CYCLE_LABELS),
                    (ContractNode.status, ContractNode.STATUS_LABELS),
                    (ContractNode.cycle_flag, ContractNode.CYCLE_FLAG_LABELS)):
                conds.append(fld.contains(kw))
                vals = [v for v, lbl in labels.items()
                        if kw.lower() in str(lbl).lower()]
                if vals:
                    conds.append(fld.in_(vals))
            q = q.where(reduce(or_, conds))
        if state["ntype"]:
            q = q.where(ContractNode.node_type == state["ntype"])
        if state["status"]:
            q = q.where(ContractNode.status == state["status"])
        return q.order_by(ContractNode.due_date)

    # 节点列表：列宽权重 + 固定列（与 render 中的顺序一致）
    _NODE_HEADERS = ["节点编号", "合同", "节点名称", "类型", "负责人", "履约区域",
                     "到期日期", "剩余/逾期", "循环", "状态", "履约完成时间"]
    _NODE_WEIGHTS = [0.85, 1.15, 1.15, 0.85, 1.0, 1.0, 1.0, 0.95, 0.85, 1.05, 1.05]
    _NODE_ACT_W = 168      # 操作列：确认完成/暂停/终止/编辑 4 个 34px 按钮
    _NODE_SPACING = 10

    def _ntxt(v, w):
        """节点单元格：固定列宽 + 单行省略号 + 悬停查看完整内容"""
        return ft.Container(
            ft.Text(v or "-", size=13, no_wrap=True, max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS, tooltip=v),
            width=w, clip_behavior=ft.ClipBehavior.HARD_EDGE)

    def _node_columns(ws, act_w):
        cols = [ft.DataColumn(ft.Container(
                    ft.Text(h, weight=ft.FontWeight.BOLD, no_wrap=True, max_lines=1,
                            overflow=ft.TextOverflow.ELLIPSIS, tooltip=h),
                    width=w, clip_behavior=ft.ClipBehavior.HARD_EDGE))
                for h, w in zip(_NODE_HEADERS, ws)]
        cols.append(ft.DataColumn(ft.Container(
            ft.Text("操作", weight=ft.FontWeight.BOLD), width=act_w)))
        return cols

    table = ft.DataTable(columns=[], column_spacing=_NODE_SPACING)

    def do_complete(node):
        node_svc.complete_node(node)
        snack(page, f"节点已完成" + ("，已生成下一期" if node.cycle != "once" else ""))
        refresh()

    def flag_action(node, flag):
        node.cycle_flag = flag
        node.save()
        log_op("contract_node", flag, "contract_node", node.id)
        refresh()
        snack(page, f"节点已{'暂停' if flag=='paused' else '终止'}，不再提醒")

    def open_edit(node):
        fields = [
            Field("node_name", "节点名称", required=True),
            Field("due_date", "到期日期", ftype="date", required=True),
            Field("advance_remind_days", "提前提醒天数", ftype="number", number_int=True),
            Field("owner_name", "责任人", ftype="text"),
            Field("region_name", "履约区域", ftype="text"),
            Field("equipment_name", "关联设备", ftype="text"),
            Field("pay_amount", "当期应付金额", ftype="number"),
            Field("pay_status", "付款状态",
                  options=[("unpaid", "未付"), ("paid", "已付")]),
            # 履约完成时间：默认空（不预填当前时间），表单可填可改，
            # 确认完成/待办完成时由 complete_node 自动写入
            Field("completed_at", "履约完成时间", ftype="datetime", no_default=True),
            Field("remark", "备注", ftype="multiline"),
        ]

        def on_save(vals):
            old_completed_at = node.completed_at
            for k, v in vals.items():
                setattr(node, k, v)
            # 老数据兜底：状态已是完成但原本没有完成时间的，补填当前时间；
            # 表单内已填写/清空的一律按用户输入保存，不被覆盖
            if node.status == "completed" and not vals.get("completed_at") \
                    and old_completed_at is None:
                node.completed_at = datetime.datetime.now()
            node.save()
            log_op("contract_node", "update", "contract_node", node.id)
            refresh()
            snack(page, "保存成功")
        form_dialog(page, f"编辑节点 - {node.node_no}", fields,
                    {k: getattr(node, k, None) for k in
                     ["node_name", "due_date", "advance_remind_days", "owner_name",
                      "region_name", "equipment_name", "pay_amount",
                      "pay_status", "completed_at", "remark"]},
                    on_save, width=640)

    def render():
        # 所有列按可用宽度收缩分配，保证不超出容器、无横向滚动
        _ws = fit_widths(page, _NODE_WEIGHTS,
                         reserved=_NODE_ACT_W + _NODE_SPACING * 12 + 30)
        table.columns = _node_columns(_ws, _NODE_ACT_W)
        today = datetime.date.today()
        rows = []
        for n in query():
            days = (n.due_date - today).days
            day_txt = f"逾期{-days}天" if days < 0 else f"剩余{days}天"
            day_color = ft.Colors.RED_400 if days < 0 else \
                (ft.Colors.ORANGE_400 if days <= node_svc.threshold_days() else None)
            actions = [
                row_icon_button(ft.Icons.CHECK_CIRCLE, "确认完成",
                                lambda e, nn=n: confirm(
                                    page, "确认该节点完成？周期节点将自动生成下一期。",
                                    lambda e, nn=n: do_complete(nn))),
                row_icon_button(ft.Icons.PAUSE_CIRCLE, "暂停循环",
                                lambda e, nn=n: flag_action(nn, "paused")),
                row_icon_button(ft.Icons.STOP_CIRCLE, "终止循环",
                                lambda e, nn=n: flag_action(nn, "terminated")),
                row_icon_button(ft.Icons.EDIT, "编辑",
                                lambda e, nn=n: open_edit(nn)),
            ]
            rows.append(ft.DataRow(selected=n.id == state.get("highlight_id"),
                                   cells=[
                ft.DataCell(_ntxt(n.node_no, _ws[0])),
                ft.DataCell(_ntxt(n.contract.name, _ws[1])),
                ft.DataCell(_ntxt(n.node_name, _ws[2])),
                ft.DataCell(_ntxt(ContractNode.NODE_TYPE_LABELS.get(n.node_type), _ws[3])),
                ft.DataCell(_ntxt(n.owner_name, _ws[4])),
                ft.DataCell(_ntxt(n.region_name, _ws[5])),
                ft.DataCell(_ntxt(f"{n.due_date:%Y-%m-%d}", _ws[6])),
                ft.DataCell(ft.Container(
                    ft.Text(day_txt, size=13, color=day_color,
                            weight=ft.FontWeight.BOLD if days < 0 else None),
                    width=_ws[7], clip_behavior=ft.ClipBehavior.HARD_EDGE)),
                ft.DataCell(_ntxt(ContractNode.CYCLE_LABELS.get(n.cycle), _ws[8])),
                ft.DataCell(_ntxt(
                    ContractNode.STATUS_LABELS.get(n.status, "") +
                    ("" if n.cycle_flag == "normal" else f"·{ContractNode.CYCLE_FLAG_LABELS[n.cycle_flag]}"),
                    _ws[9])),
                ft.DataCell(_ntxt(
                    f"{n.completed_at:%m-%d %H:%M}" if n.completed_at else None,
                    _ws[10])),
                ft.DataCell(ft.Container(ft.Row(actions, tight=True, spacing=4),
                                         width=_NODE_ACT_W,
                                         clip_behavior=ft.ClipBehavior.HARD_EDGE)),
            ]))
        table.rows = rows
        count.value = f"共 {len(rows)} 条"

    count = ft.Text("", size=12, color=ft.Colors.GREY_600)

    def refresh(e=None):
        render()
        view.update()

    _TOOLBAR_HEIGHT = 30

    def _on_search(e=None):
        state["q"] = search.value or ""
        state["highlight_id"] = None  # 用户主动搜索时取消高亮，避免干扰
        refresh()

    search = ft.TextField(label="搜索 编号/节点/合同", width=240, dense=True,
                          height=_TOOLBAR_HEIGHT,
                          content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                          on_change=_on_search, on_submit=_on_search)
    search.on_blur = _on_search
    type_dd = ft.Dropdown(label="类型", width=130, dense=True, height=_TOOLBAR_HEIGHT,
                          content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                          options=[ft.dropdown.Option(key="", text="全部")] +
                                  [ft.dropdown.Option(key=k, text=v) for k, v in
                                   ContractNode.NODE_TYPE_LABELS.items()],
                          on_select=lambda e: (state.__setitem__("ntype", e.control.value or None),
                                               refresh()))
    status_dd = ft.Dropdown(label="状态", width=130, dense=True, height=_TOOLBAR_HEIGHT,
                            content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                            options=[ft.dropdown.Option(key="", text="全部")] +
                                    [ft.dropdown.Option(key=k, text=v) for k, v in
                                     ContractNode.STATUS_LABELS.items()],
                            on_select=lambda e: (state.__setitem__("status", e.control.value or None),
                                                 refresh()))

    view = ft.Column([
        ft.Row([search, type_dd, status_dd, count], spacing=10,
               height=56, scroll=ft.ScrollMode.AUTO,
               vertical_alignment=ft.CrossAxisAlignment.CENTER),
        ft.Container(ft.Column([table], expand=True, spacing=0,
                               scroll=ft.ScrollMode.AUTO), expand=True,
                     border=ft.Border.all(0.5, ft.Colors.GREY_300), border_radius=6,
                     padding=8),
    ], expand=True, spacing=10)
    def focus(payload=None):
        """待办跳转：直接打开该节点的编辑界面"""
        if not payload:
            return
        n = ContractNode.get_or_none(ContractNode.id == payload.get("id"))
        if n:
            # 高亮对应节点，方便打开编辑后在列表中定位
            state["highlight_id"] = n.id
            refresh()
            open_edit(n)

    view.refresh = refresh
    view.focus = focus
    render()
    return view


# ================= 日历视图 =================
def calendar_view(page: ft.Page):
    state = {"ym": datetime.date.today().replace(day=1)}

    title = ft.Text("", size=18, weight=ft.FontWeight.BOLD)
    grid = ft.Row([], spacing=6, run_spacing=6, wrap=True)

    def refresh(e=None):
        y, m = state["ym"].year, state["ym"].month
        title.value = f"{y} 年 {m} 月"
        first_weekday = calendar.monthrange(y, m)[0]  # 周一=0
        days = calendar.monthrange(y, m)[1]
        today = datetime.date.today()

        by_day = {}
        start = datetime.date(y, m, 1)
        end = datetime.date(y, m, days)
        for n in ContractNode.select().where(ContractNode.due_date >= start,
                                             ContractNode.due_date <= end):
            by_day.setdefault(n.due_date.day, []).append(n)
        # 填充数据，update 延后到挂载后执行

        cells = []
        for _ in range(first_weekday):
            cells.append(ft.Container(width=148, height=110, border_radius=6))
        for d in range(1, days + 1):
            nodes = by_day.get(d, [])
            is_today = datetime.date(y, m, d) == today
            chips = []
            for n in nodes[:4]:
                color = ft.Colors.RED_400 if n.due_date < today and \
                    n.status != "completed" else ft.Colors.BLUE_400
                chips.append(ft.Container(
                    ft.Text(f"{ContractNode.NODE_TYPE_LABELS.get(n.node_type,'')}·{n.node_name}",
                            size=10, color=ft.Colors.WHITE, no_wrap=True),
                    bgcolor=color, padding=2, border_radius=3))
            cells.append(ft.Container(
                width=148, height=110, border_radius=6,
                border=ft.Border.all(1, ft.Colors.BLUE_400 if is_today else ft.Colors.GREY_300),
                bgcolor=ft.Colors.BLUE_50 if is_today else None,
                padding=4,
                content=ft.Column([
                    ft.Text(str(d), size=13,
                            weight=ft.FontWeight.BOLD if is_today else None),
                    *chips,
                    ft.Text(f"共{len(nodes)}项", size=9, color=ft.Colors.GREY_500)
                    if len(nodes) > 4 else ft.Container(height=0),
                ], spacing=2, scroll=ft.ScrollMode.AUTO)),
            )
        grid.controls = cells
        try:
            view.update()
        except (AssertionError, RuntimeError):
            pass  # 尚未挂载到页面

    def shift(delta):
        y, m = state["ym"].year, state["ym"].month
        m += delta
        if m == 0:
            y, m = y - 1, 12
        if m == 13:
            y, m = y + 1, 1
        state["ym"] = datetime.date(y, m, 1)
        refresh()

    view = ft.Column([
        ft.Row([
            ft.IconButton(ft.Icons.CHEVRON_LEFT, on_click=lambda e: shift(-1)),
            title,
            ft.IconButton(ft.Icons.CHEVRON_RIGHT, on_click=lambda e: shift(1)),
            ft.OutlinedButton("今天", on_click=lambda e: (
                state.__setitem__("ym", datetime.date.today().replace(day=1)), refresh())),
            ft.Text("到期节点按日历展示，红色为逾期", size=12, color=ft.Colors.GREY_500),
        ], spacing=8),
        ft.Container(grid, expand=True),
    ], expand=True, spacing=10)
    view.refresh = refresh
    return view


# ================= 组合视图 =================
def build(page: ft.Page):
    global _node_refresh_cb
    node_tab = node_view(page)
    _node_refresh_cb = node_tab.refresh
    contract_tab = contract_view(page)
    tabs = make_tabs([
        ("合同台账", ft.Container(contract_tab, expand=True)),
        ("履约节点", ft.Container(node_tab, expand=True)),
        ("日历视图", ft.Container(calendar_view(page), expand=True)),
    ])

    def focus(payload=None):
        """待办跳转：合同来源切到履约节点标签并定位该节点"""
        if not payload:
            return
        if payload.get("kind") == "contract":
            tabs.selected_index = 1
            try:
                tabs.update()
            except Exception:
                pass
            node_tab.focus({"id": payload.get("id")})

    tabs.focus = focus
    return tabs

"""报销管理视图：打印费用 / 印刷厂费用 / 其他费用"""
import flet as ft
from peewee import Case, fn

from app.models import (OtherExpense, PrintFactoryExpense, PrintingExpense,
                        SysConfig)
from app.ui.crud import crud_view, fit_widths
from app.ui.widgets import Field, make_tabs, style_field

# 报销状态（默认未报销；标记为已报销且原本没有报销时间时自动记录，
# 报销时间字段在表单中显示、可手动修改或清空）
REIMBURSE_STATUS = [("unreimbursed", "未报销"), ("reimbursed", "已报销")]

# crud_view 自动报销时间配置：状态变为"已报销"且原本没有报销时间时写入当前时间
_AUTO_REIMBURSE = ("reimbursed", "reimburse_time")

# ---------- 统计卡片配色（与系统设置页一致） ----------
_PRIMARY = ft.Colors.INDIGO_400
_MUTED = ft.Colors.GREY_600
_BG = ft.Colors.with_opacity(0.04, ft.Colors.GREY_500)
_BORDER = ft.Colors.with_opacity(0.16, ft.Colors.GREY_500)
_OK = ft.Colors.GREEN_700
_WARN = ft.Colors.ORANGE_700


def _money(v) -> str:
    try:
        return "¥{:,.2f}".format(v or 0)
    except Exception:
        return "¥0.00"


def _count_str(v) -> str:
    return "{:,.0f} 笔".format(v or 0)


# 统计卡项目表标签/行高。
# 该表刻意不用 DataTable：Flet 1.1.4 的 DataCell 未暴露垂直对齐参数，
# 而底层 Flutter TableCell 的默认排布会让内容偏上或贴底（用户实测两种都
# 出现过），居中无从保证。改为自绘行——外层 Container 固定行高 +
# alignment(0,0)，垂直居中完全可控；列宽仍走 fit_widths 与主列表一致。
_PROJ_LABELS = ["项目名称", "笔数", "已报销金额", "未报销金额", "合计金额"]
_PROJ_HEAD_H = 32
_PROJ_ROW_H = 32

# 项目统计列宽权重（项目名 > 金额列 > 笔数），与 fit_widths 同用
_PROJ_WEIGHTS = [1.6, 0.45, 1.0, 1.0, 1.0]


def _printing_after_save(rec, is_create):
    """打印费用保存后：合计 = 数量 × 单价 自动计算。
    用户若已手动输入非零合计，则保留用户值，不覆盖。"""
    total = (rec.quantity or 0) * (rec.unit_price or 0)
    if (rec.total is None or rec.total == 0) and total != 0:
        rec.total = total
        rec.save()


def _status_field():
    return Field("status", "状态", options=REIMBURSE_STATUS)


# ================= 费用统计卡片 =================
def _stat_card(page, model, title, amount_field, fallback_expr=None,
               on_pick=None):
    """费用统计卡片：维度=全部/项目名称；指标=笔数、已报销、未报销、合计。

    amount_field: 金额字段 key（打印费用为 total，印刷厂/其他为 amount）
    fallback_expr: 金额为 0 时的兜底算式（打印费用=数量×单价），None 则不兜底
    on_pick: 点击"项目名称"行的回调 on_pick(项目名或None)——主列表据此
        筛选/取消筛选该项目；None 表示不联动
    返回 (卡片容器, reload函数) —— 列表新增/编辑/删除后调用 reload 刷新
    """
    amount = getattr(model, amount_field)
    amt_expr = Case(None, [(amount > 0, amount)], fallback_expr) \
        if fallback_expr is not None else amount

    # ---------- 汇总（全部维度） ----------
    summary_row = ft.Row([], spacing=8, expand=True)

    def _metric(label, value, sub, color):
        return ft.Container(
            content=ft.Column([
                ft.Text(label, size=11.5, color=_MUTED),
                ft.Text(value, size=19, weight=ft.FontWeight.BOLD, color=color),
                ft.Text(sub, size=10.5, color=_MUTED),
            ], spacing=1),
            expand=True, padding=ft.Padding.symmetric(horizontal=12, vertical=8),
            border_radius=8, border=ft.Border.all(1, _BORDER))

    # ---------- 项目名称维度 ----------
    # 列宽权重与主列表同一套算法（fit_widths），保证随窗口缩放且不横向溢出
    # 表头 + 自绘数据行（见 _PROJ_LABELS 注释：不用 DataTable，Cell 排布不可控）
    proj_col_w = [120, 48, 90, 90, 90]   # 由 _apply_col_widths 覆写
    proj_header = ft.Container(
        content=ft.Row([], spacing=16),
        height=_PROJ_HEAD_H,
        padding=ft.Padding.symmetric(horizontal=8),
        alignment=ft.Alignment(-1, 0),
        bgcolor=_BG,
        border=ft.Border(bottom=ft.BorderSide(1, _BORDER)))
    proj_rows = ft.Column([], spacing=0, tight=True)
    proj_foot = ft.Text("", size=11.5, color=_MUTED)
    # 项目多时表格内部垂直滚动，显示不全的问题（固定高度 + scroll）
    proj_zone = ft.Container(
        content=ft.Column([proj_header, proj_rows, proj_foot], spacing=4,
                          tight=True, scroll=ft.ScrollMode.AUTO),
        visible=False, height=168,
        padding=ft.Padding.symmetric(horizontal=4),
        border=ft.Border.all(1, _BORDER), border_radius=8)

    # 当前筛选的项目名称（None 表示未筛选）
    active_project = {"name": None}

    def _apply_col_widths():
        widths = fit_widths(page, _PROJ_WEIGHTS, reserved=34)
        proj_col_w[:] = widths
        proj_header.content.controls = [
            ft.Container(ft.Text(label, size=12, weight=ft.FontWeight.W_500,
                                 no_wrap=True, max_lines=1,
                                 overflow=ft.TextOverflow.ELLIPSIS),
                         width=w, clip_behavior=ft.ClipBehavior.HARD_EDGE)
            for label, w in zip(_PROJ_LABELS, widths)]

    # 点击项目名：切换筛选（再点一次取消），并联动主列表
    def _pick(name):
        name = name or ""
        active_project["name"] = None if active_project["name"] == name \
            else (name or None)
        _reload(dim_dd.value or "all")
        if on_pick:
            try:
                on_pick(active_project["name"])
            except Exception:
                pass

    def _proj_row(r) -> ft.Control:
        """统计列表数据行：整行单击筛选该项目，再点一次取消（选中行高亮）。
        外层 Container 固定行高 + alignment(-1,0)：垂直/水平都精确可控，
        不受 DataCell 底层排布影响。"""
        name = r["project_name"]
        sel = name == active_project["name"]
        cells = [
            ft.Text(name or "(未填写)", size=12, no_wrap=True, max_lines=1,
                    overflow=ft.TextOverflow.ELLIPSIS,
                    tooltip="点击筛选/取消筛选：{}".format(name or "(未填写)"),
                    color=_PRIMARY if sel else None),
            ft.Text(_count_str(r["cnt"]), size=12),
            ft.Text(_money(r["r_amt"]), size=12, color=_OK),
            ft.Text(_money(r["u_amt"]), size=12, color=_WARN),
            ft.Text(_money(r["total"]), size=12),
        ]
        box = ft.Container(
            content=ft.Row([
                ft.Container(c, width=w,
                             clip_behavior=ft.ClipBehavior.HARD_EDGE)
                for c, w in zip(cells, proj_col_w)], spacing=16),
            height=_PROJ_ROW_H,
            padding=ft.Padding.symmetric(horizontal=8),
            alignment=ft.Alignment(-1, 0),
            bgcolor=ft.Colors.with_opacity(0.12, _PRIMARY) if sel else None,
            border=ft.Border(bottom=ft.BorderSide(1, _BORDER)))
        return ft.GestureDetector(content=box,
                                  on_tap=lambda e, n=name: _pick(n),
                                  mouse_cursor=ft.MouseCursor.CLICK)

    filter_badge = ft.Container(
        content=ft.Row([
            ft.Icon(ft.Icons.FILTER_ALT, size=13, color=_PRIMARY),
            ft.Text("", size=11.5, color=_PRIMARY),
            ft.IconButton(ft.Icons.CLOSE, icon_size=14, tooltip="清除筛选",
                          padding=2, width=20, height=20,
                          on_click=lambda e: _pick(active_project["name"])),
        ], spacing=4, tight=True),
        visible=False, padding=ft.Padding.symmetric(horizontal=8, vertical=2),
        border_radius=6, bgcolor=ft.Colors.with_opacity(0.12, _PRIMARY))

    def _reload(dim):
        if dim == "project":
            summary_row.visible = False
            proj_zone.visible = True
            _apply_col_widths()
            rows, totals = _query_by_project()
            proj_rows.controls = [_proj_row(r) for r in rows]
            proj_foot.value = "共 {} 个项目（点击任意行筛选下方列表，再点取消）| 合计：已报销 {}，未报销 {}，总计 {}".format(
                len(rows), _money(totals["r_amt"]),
                _money(totals["u_amt"]), _money(totals["total"]))
            # 筛选徽标：有激活项目时显示，点 ✕ 清除
            cur = active_project["name"]
            filter_badge.visible = bool(cur)
            filter_badge.content.controls[1].value = \
                "筛选中：{}".format(cur) if cur else ""
        else:
            summary_row.visible = True
            proj_zone.visible = False
            s = _query_summary()
            summary_row.controls = [
                _metric("记录笔数", _count_str(s["cnt"]), "全部费用记录", _PRIMARY),
                _metric("已报销", _count_str(s["r_cnt"]), _money(s["r_amt"]), _OK),
                _metric("未报销", _count_str(s["u_cnt"]), _money(s["u_amt"]), _WARN),
                _metric("合计金额", _money(s["total"]),
                        "已报销 {} + 未报销 {}".format(_money(s["r_amt"]),
                                                      _money(s["u_amt"])),
                        _PRIMARY),
            ]
        if page is not None:
            try:
                page.update()
            except Exception:
                pass

    def _query_summary():
        row = (model.select(
            fn.COUNT(model.id).alias("cnt"),
            fn.SUM(Case(model.status, [("reimbursed", 1)])).alias("r_cnt"),
            fn.SUM(Case(model.status, [("unreimbursed", 1)])).alias("u_cnt"),
            fn.SUM(amt_expr).alias("total"),
            fn.SUM(Case(model.status, [("reimbursed", amt_expr)])).alias("r_amt"),
            fn.SUM(Case(model.status, [("unreimbursed", amt_expr)])).alias("u_amt"),
        ).dicts().get())
        return {k: (v or 0) for k, v in dict(row).items()}

    def _query_by_project():
        rows = [{k: (v or 0) for k, v in r.items()} for r in
                (model.select(
                    model.project_name,
                    fn.COUNT(model.id).alias("cnt"),
                    fn.SUM(Case(model.status,
                                [("reimbursed", amt_expr)])).alias("r_amt"),
                    fn.SUM(Case(model.status,
                                [("unreimbursed", amt_expr)])).alias("u_amt"),
                    fn.SUM(amt_expr).alias("total"),
                ).group_by(model.project_name)
                 .order_by(fn.SUM(amt_expr).desc())).dicts()]
        totals = {"r_amt": sum(r["r_amt"] for r in rows),
                  "u_amt": sum(r["u_amt"] for r in rows),
                  "total": sum(r["total"] for r in rows)}
        return rows, totals

    dim_dd = style_field(ft.Dropdown(
        value="all", dense=True, width=120, text_size=12,
        options=[ft.dropdown.Option(key="all", text="全部"),
                 ft.dropdown.Option(key="project", text="项目名称")],
        on_select=lambda e: _reload(e.control.value or "all")))

    card = ft.Container(
        content=ft.Column([
            ft.Row([
                ft.Icon(ft.Icons.BAR_CHART, color=_PRIMARY, size=20),
                ft.Text("{}统计".format(title), size=13.5,
                        weight=ft.FontWeight.W_500),
                ft.Container(expand=True),
                filter_badge,
                ft.Text("统计维度", size=11.5, color=_MUTED),
                dim_dd,
                ft.IconButton(ft.Icons.REFRESH, icon_size=18, tooltip="刷新统计",
                              on_click=lambda e: _reload(
                                  dim_dd.value or "all")),
            ], spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            summary_row,
            proj_zone,
        ], spacing=8),
        padding=ft.Padding.symmetric(horizontal=14, vertical=10),
        border_radius=10, bgcolor=_BG, border=ft.Border.all(1, _BORDER))

    def _set_active(name=None):
        """外部同步筛选态（如主列表 reset/focus 清空字段筛选时）"""
        active_project["name"] = name or None
        filter_badge.visible = bool(active_project["name"])
        filter_badge.content.controls[1].value = \
            "筛选中：{}".format(active_project["name"]) \
            if active_project["name"] else ""

    _reload("all")   # 构建时即填充最新数据

    # 窗口缩放时重算统计表列宽（与主列表同一时机；主表 resize 会链接此处理器）
    _orig_resize = getattr(page, "on_resize", None)

    def _on_resize(e=None):
        try:
            if callable(_orig_resize):
                _orig_resize(e)
        except Exception:
            pass
        try:
            if proj_zone.visible:
                _apply_col_widths()
                page.update()
        except Exception:
            pass

    page.on_resize = _on_resize

    # 外部刷新（新增/编辑/删除后调用）：按当前维度重新汇总
    # 返回 (卡片, reload, clear_pick)：clear_pick 供主列表 reset 时
    # 同步取消统计卡的筛选高亮
    return card, (lambda: _reload(dim_dd.value or "all")), (lambda: _set_active(None))


def _reimburse_time_field():
    # no_default：新增时不预填当前时间，否则"未报销"记录也带着报销时间
    return Field("reimburse_time", "报销时间", ftype="datetime", no_default=True)


# ---------- 印刷厂费用：编号联动 ----------
# 每本印刷数量（系统设置 → 通用设置 → 每本印刷数量，默认 30）：
# 结尾编号 = 开始编号 + 定做数量 × 每本数量 - 1
PAGES_PER_BOOK_KEY = "app.print_pages_per_book"
PAGES_PER_BOOK_DEFAULT = 30


def _pages_per_book() -> int:
    """每本印刷数量（正整数；脏值/非正数回退默认 30）"""
    try:
        n = int(str(SysConfig.get_value(PAGES_PER_BOOK_KEY,
                                        str(PAGES_PER_BOOK_DEFAULT))
                    or PAGES_PER_BOOK_DEFAULT).strip())
    except (TypeError, ValueError):
        return PAGES_PER_BOOK_DEFAULT
    return n if n > 0 else PAGES_PER_BOOK_DEFAULT


def _to_int(v):
    """编号/数量字段的宽松整数解析（CharField 里可能存在脏值）"""
    if v is None:
        return None
    s = str(v).strip()
    if not s:
        return None
    try:
        return int(float(s))
    except (TypeError, ValueError):
        return None


def _compose_print_factory(controls, set_values):
    """印刷厂费用表单联动（新增/编辑共用）：

    - 打开表单时开始编号为空 → 预填"上一条记录的结尾编号 + 1"
      （编辑已有值的记录不动）
    - 结尾编号 = 开始编号 + 定做数量 × 每本数量 - 1；用户手动改过
      结尾编号则以手动值为准（只跟踪本表单自动写入的值，不覆盖手输值）
    """
    auto = {"end_no": ""}   # 记忆本表单自动写入的结尾编号，区分手输值

    def sync(_=None):
        end_ctrl = controls.get("end_no")
        if end_ctrl is None:
            return
        start = _to_int(controls["start_no"].value) if controls.get("start_no") else None
        qty = _to_int(controls["quantity"].value) if controls.get("quantity") else None
        if start is None or not qty or qty <= 0:
            return
        cur = str(end_ctrl.value or "").strip()
        if cur and cur != auto["end_no"]:
            return             # 用户手动输入过编号，保留手输值
        new_end = str(start + qty * _pages_per_book() - 1)
        if new_end != cur:
            auto["end_no"] = new_end
            set_values({"end_no": new_end})

    def prefill_start_no():
        """开始编号为空时接上一条记录（按列表同序取最新一条）"""
        ctrl = controls.get("start_no")
        if ctrl is None or str(ctrl.value or "").strip():
            return
        last = PrintFactoryExpense.select().order_by(
            PrintFactoryExpense.expense_date.desc(),
            PrintFactoryExpense.id.desc()).first()
        last_end = _to_int(getattr(last, "end_no", None)) if last else None
        if last_end is not None:
            ctrl.value = str(last_end + 1)

    prefill_start_no()     # 打开时预填（新增时值为空才填）
    for _k in ("start_no", "quantity"):
        _c = controls.get(_k)
        if _c is not None:
            _c.on_change = sync
    sync()                 # 开始编号已预填 → 立即算出结尾编号


def _print_factory_after_save(rec, is_create):
    """印刷厂费用保存兜底：结尾编号为空且能算 → 补算
    = 开始编号 + 定做数量 × 每本数量 - 1

    开始编号为空不猜（交由表单预填或用户填写）；用户手填过编号不动。
    """
    if str(rec.end_no or "").strip():
        return
    start = _to_int(rec.start_no)
    qty = _to_int(rec.quantity)
    if start is None or not qty or qty <= 0:
        return
    rec.end_no = str(start + qty * _pages_per_book() - 1)
    rec.save()


def _view_with_stat(page, model, title, module, fields, order_by,
                    amount_field, fallback_expr=None,
                    on_after_save=None, compose=None):
    """构造"统计卡 + CRUD 列表"联动的费用页（打印/印刷厂/其他共用）：

    - 顶部统计卡：维度=全部/项目名称；点击项目行把名称填入搜索框筛选，
      再点一次取消；头部显示筛选徽标
    - 外层 Column 转发主列表的 refresh/reset/focus/filter_by/clear_field_filter
      （main.py 切页、待办跳转依赖这些方法）；reset 额外取消统计卡筛选态，
      refresh 额外重算统计数字
    - on_after_save: 保存后的额外处理（如打印费用先算合计），在统计刷新前执行
    - compose: 表单打开/源字段变化时的联动刷新（如印刷厂编号自动填写）
    """
    # 统计卡先构造、主列表后构造，用占位回调承接"点击项目名筛选"
    _holder_pick = {"fn": None}

    def _pick_project(name):
        fn = _holder_pick["fn"]
        if fn:
            fn(name)

    stat_card, reload_stat, clear_pick = _stat_card(
        page, model, title, amount_field, fallback_expr=fallback_expr,
        on_pick=_pick_project)

    def _after_save(rec, is_create):
        if on_after_save:
            on_after_save(rec, is_create)   # 先做业务处理（如算合计）
        reload_stat()                       # 再刷新统计

    def _after_delete(rec_id):
        reload_stat()

    view = crud_view(page, model=model, title=title, module=module,
                     fields=fields, order_by=order_by,
                     on_after_save=_after_save, on_after_delete=_after_delete,
                     custom_fields=True,
                     auto_complete=_AUTO_REIMBURSE,
                     compose=compose)
    # 统计卡点击"项目名称"行 → 关键字直接填入搜索框进行筛选；取消则清空
    _holder_pick["fn"] = (
        lambda name: view.filter_by(name) if name
        else view.clear_field_filter())

    outer = ft.Column([stat_card, view], expand=True, spacing=6)

    def _reset(e=None):
        clear_pick()      # 统计卡同步取消筛选态
        view.reset(e)

    def _refresh(e=None):
        reload_stat()     # 重算统计数字
        view.refresh(e)

    for _attr in ("refresh", "reset", "focus",
                  "filter_by", "clear_field_filter"):
        _fn = getattr(view, _attr, None)
        if callable(_fn):
            setattr(outer, _attr, _fn)
    outer.reset = _reset
    outer.refresh = _refresh
    return outer


def printing_view(page: ft.Page):
    """打印费用（合计=数量×单价，保存时自动计算）"""
    fields = [
        Field("expense_date", "日期", ftype="date", required=True),
        Field("project_name", "项目名称", required=True),
        Field("content", "内容", ftype="text"),
        Field("quantity", "数量", ftype="number", number_int=True),
        Field("unit_price", "单价", ftype="number"),
        Field("total", "合计", ftype="number"),
        Field("person", "负责人", default="谭枭雄"),
        _status_field(),
        _reimburse_time_field(),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return _view_with_stat(
        page, model=PrintingExpense, title="打印费用",
        module="printing_expense", fields=fields,
        order_by=[PrintingExpense.expense_date.desc(),
                  PrintingExpense.id.desc()],
        amount_field="total",
        fallback_expr=PrintingExpense.quantity * PrintingExpense.unit_price,
        on_after_save=_printing_after_save)


def print_factory_view(page: ft.Page):
    """印刷厂费用（金额字段=amount，无合计/兜底；编号自动填写见 compose）"""
    fields = [
        Field("expense_date", "日期", ftype="date", required=True),
        Field("project_name", "项目名称", required=True),
        Field("print_content", "印刷内容", ftype="multiline"),
        Field("quantity", "定做数量", ftype="number", number_int=True),
        Field("start_no", "开始编号"),
        Field("end_no", "结尾编号"),
        # 新增时预填默认要求/备注，用户可改；编辑记录保留原值
        Field("requirement", "要求", ftype="multiline", column=False,
              default="包装外面需贴名称及编号开始结束号"),
        Field("amount", "金额", ftype="number"),
        _status_field(),
        _reimburse_time_field(),
        Field("remark", "备注", ftype="multiline", column=False,
              default="三联  需要编号  位置 表左上"),
    ]
    return _view_with_stat(
        page, model=PrintFactoryExpense, title="印刷厂费用",
        module="print_factory_expense", fields=fields,
        order_by=[PrintFactoryExpense.expense_date.desc(),
                  PrintFactoryExpense.id.desc()],
        amount_field="amount",
        on_after_save=_print_factory_after_save,
        compose=_compose_print_factory)


def other_view(page: ft.Page):
    """其他费用（金额字段=amount，无合计/兜底）"""
    fields = [
        Field("expense_date", "日期", ftype="date", required=True),
        Field("project_name", "项目名称", required=True),
        Field("content", "报销内容", ftype="multiline"),
        Field("amount", "金额", ftype="number"),
        _status_field(),
        _reimburse_time_field(),
        Field("remark", "备注", ftype="multiline", column=False),
    ]
    return _view_with_stat(
        page, model=OtherExpense, title="其他费用",
        module="other_expense", fields=fields,
        order_by=[OtherExpense.expense_date.desc(),
                  OtherExpense.id.desc()],
        amount_field="amount")


def build(page: ft.Page):
    return make_tabs([
        ("打印费用", ft.Container(printing_view(page), expand=True)),
        ("印刷厂费用", ft.Container(print_factory_view(page), expand=True)),
        ("其他费用", ft.Container(other_view(page), expand=True)),
    ])
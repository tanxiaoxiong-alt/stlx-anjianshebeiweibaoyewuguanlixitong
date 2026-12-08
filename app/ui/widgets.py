"""通用 UI 组件：字段规格、表单对话框、确认框、附件对话框"""
import datetime
import os
import shutil
from dataclasses import dataclass, field as dc_field
from types import SimpleNamespace
from typing import Optional

import flet as ft
import flet_shadcn_ui as ftu

from app.models import Attachment, db
from app.paths import ATTACH_DIR


# ---------- 表单控件统一样式 ----------
FIELD_HEIGHT = 40                 # 所有单行输入框（含日期、可搜索下拉）高度
FIELD_RADIUS = 6
FIELD_TEXT_SIZE = 14
FIELD_PADDING = ft.Padding.symmetric(horizontal=10, vertical=6)
FIELD_BORDER_COLOR = ft.Colors.GREY_400
FIELD_FOCUS_COLOR = ft.Colors.INDIGO_400


def style_field(c, multiline: bool = False):
    """统一输入框外观：高度、边框、圆角、内边距、字号。

    多行文本不限制高度，其余单行控件（文本/数字/日期/下拉触发器）
    全部使用同一组数值，避免日期框、下拉框与文本框高低不一。
    """
    c.border_width = 1
    c.border_color = FIELD_BORDER_COLOR
    c.focused_border_width = 1
    c.focused_border_color = FIELD_FOCUS_COLOR
    c.border_radius = FIELD_RADIUS
    c.content_padding = FIELD_PADDING
    c.text_size = FIELD_TEXT_SIZE
    if not multiline:
        c.height = FIELD_HEIGHT
    return c


class SearchSelect:
    """shadcn/ui Combobox 模式的可搜索下拉（官方 Input + Popover 组合）。

    - 输入框内直接键入关键字，选项列表实时过滤
    - 点击输入框弹出全部选项，点选后回填并关闭
    - 与表单框架接口兼容：
      value：当前选中 key（str），赋值后自动回显
      options：ft.dropdown.Option 列表，可整体替换（联动刷新）
      on_change(e)：e.control 指向本实例，e.control.value 即所选 key
      update()：刷新显示
      control：实际 UI 控件（Popover），供布局容器使用
    """

    def __init__(self, page: ft.Page, label: str = "", hint_text: str = "",
                 options=None, value=None, width=None, on_change=None,
                 disabled: bool = False):
        self.page = page
        self.label = label
        self.hint_text = hint_text or "输入关键字筛选…"
        self.on_change = on_change
        self.disabled = disabled
        self._value = None
        self._options = []
        self._list = ft.Column([], spacing=2, scroll=ft.ScrollMode.AUTO,
                               height=260)
        # 触发器与表单其它输入框用同一个 TextField，保证边框/高度完全一致；
        # 弹层仍为 shadcn Popover（官方 Combobox = 输入框 + Popover 组合）
        self._input = style_field(ft.TextField(
            hint_text=self.hint_text, width=width,
            suffix=ft.Container(
                content=ft.Icon(ft.Icons.EXPAND_MORE, size=20,
                                color=ft.Colors.GREY_600),
                width=24, height=24, alignment=ft.Alignment.CENTER),
            disabled=disabled,
            on_change=self._on_input,
            on_click=self._open_popover, on_focus=self._open_popover))
        self.control = ftu.Popover(
            content=self._input,
            popover=ft.Container(self._list, width=300, padding=4,
                                 border_radius=8),
            close_on_tap_outside=True, on_dismiss=self._on_dismiss)
        # 反向引用（下划线属性不参与 msgpack 序列化，data 只能放可序列化值）
        self.control._search_select = self
        self.options = options or []
        self.value = value

    # ---------- 显示 ----------
    def _display_text(self):
        for o in self._options:
            if str(o.key) == str(self._value):
                return o.text or str(o.key)
        return ""

    def _refresh_display(self):
        if hasattr(self, "_input"):
            self._input.value = self._display_text()

    # ---------- 兼容接口 ----------
    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, v):
        self._value = v
        if hasattr(self, "_input"):
            self._refresh_display()

    @property
    def options(self):
        return self._options

    @options.setter
    def options(self, opts):
        self._options = list(opts or [])
        if hasattr(self, "_input"):
            keys = {str(o.key) for o in self._options}
            if self._value is not None and str(self._value) not in keys:
                self._value = None
            self._refresh_display()

    def update(self):
        self._refresh_display()
        try:
            self.control.update()
        except Exception:
            pass

    # ---------- 弹层与过滤 ----------
    def _open_popover(self, e=None):
        # on_click 与 on_focus 会先后触发，这里防重，避免输入中被清空
        if self.disabled or self.control.open:
            return
        self._input.value = ""          # 打开时清空，便于键入筛选
        self._fill_list("")
        self.control.open = True
        try:
            self.control.update()
        except Exception:
            pass

    def _on_input(self, e):
        kw = e.data if isinstance(e.data, str) else \
            (getattr(e.control, "value", None) or "")
        if not self.control.open:
            self.control.open = True
        self._fill_list(kw)
        try:
            self.control.update()
        except Exception:
            pass

    def _on_dismiss(self, e=None):
        self._refresh_display()         # 关闭后回显选中项
        try:
            self.control.update()
        except Exception:
            pass

    def _fill_list(self, kw):
        kw = (kw or "").strip().lower()
        items = []
        for o in self._options:
            t = o.text or str(o.key)
            if not kw or kw in t.lower() or kw in str(o.key).lower():
                checked = str(o.key) == str(self._value)
                row_items = ([ft.Icon(ftu.LucideIcons.CHECK, size=14,
                                      color=ft.Colors.INDIGO_500)]
                             if checked else []) + [ft.Text(t, size=13)]
                items.append(ft.Container(
                    content=ft.Row(row_items, spacing=6),
                    ink=True, border_radius=6,
                    padding=ft.Padding.symmetric(horizontal=8, vertical=6),
                    on_click=lambda e, k=str(o.key), tt=t:
                        self._select(k, tt)))
        if not items:
            items = [ft.Container(ft.Text("无匹配项", size=12,
                                          color=ft.Colors.GREY_500), padding=10)]
        self._list.controls = items
        try:
            self._list.update()
        except Exception:
            pass

    def _select(self, key, text):
        changed = str(self._value) != str(key)
        self._value = key
        self._refresh_display()
        self.control.open = False
        try:
            self.control.update()
        except Exception:
            pass
        if changed and self.on_change:
            self.on_change(SimpleNamespace(control=self, data=None, name="change"))


@dataclass
class Field:
    """字段规格：表单、表格、导入导出共用"""
    key: str
    label: str
    ftype: str = "text"          # text multiline number date datetime choice ref switch
    required: bool = False
    options: Optional[list] = None       # choice: [(value, label)]
    ref_model: Optional[type] = None     # ref: 模型类
    ref_active_only: bool = True         # ref: 仅取启用记录（需模型有 active()）
    ref_parent: Optional[str] = None     # ref: 联动父字段 key（如车站联动客户）
    ref_filter: Optional[callable] = None  # ref: (parent_id) -> 记录查询
    auto_fill: Optional[str] = None      # ref: 选择本字段后自动带出的字段 key
    default: object = None
    form: bool = True                    # 是否出现在表单
    column: bool = True                  # 是否出现在表格
    importable: bool = True              # 是否参与 Excel 导入
    no_default: bool = False             # choice: 新增时不预选第一项，要求用户主动选择
                                       # （避免默认值把记录存进错误的模块/分类）
    number_int: bool = False             # number: 是否整数
    width: int = 0                       # 表格列宽提示（暂未使用）
    formatter: Optional[callable] = None  # 表格显示格式化

    def __post_init__(self):
        # 带 options 的字段一律是选择字段，避免误渲染成纯文本框
        if self.options and self.ftype == "text":
            self.ftype = "choice"


def relax_auto_code(fields, auto_code):
    """启用自动编号时，编号字段不再强制手填（留空由 gen_code 生成）"""
    if not auto_code:
        return fields
    from dataclasses import replace
    return [replace(f, required=False) if f.key == "code" else f
            for f in fields]


def ref_options(f: Field, parent_id=None) -> list:
    if f.ref_filter:
        if parent_id is None:
            return []
        return [(r.id, str(r)) for r in f.ref_filter(parent_id)]
    q = f.ref_model.active() if f.ref_active_only and hasattr(f.ref_model, "active") \
        else f.ref_model.select()
    return [(r.id, str(r)) for r in q]


def build_control(page: ft.Page, f: Field, initial, initial_all: Optional[dict] = None):
    """根据字段规格构建输入控件，返回 control"""
    if f.ftype == "multiline":
        c = style_field(ft.TextField(
            label=f.label, multiline=True, min_lines=2, max_lines=4,
            value=("" if initial is None else str(initial))), multiline=True)
    elif f.ftype == "number":
        c = style_field(ft.TextField(
            label=f.label + ("*" if f.required else ""),
            keyboard_type=ft.KeyboardType.NUMBER,
            value="" if initial is None else str(initial)))
    elif f.ftype in ("date", "datetime"):
        is_datetime = f.ftype == "datetime"
        label = f.label + ("*" if f.required else "")
        if is_datetime:
            label += " (YYYY-MM-DD HH:MM)"
        # 未传值时默认当前日期/时间；no_default 字段不预填（保持为空，
        # 由状态变更时自动写入或用户手动填写）
        if initial is None and not getattr(f, "no_default", False):
            initial = datetime.datetime.now() if is_datetime else datetime.date.today()
        # initial 可能是回显用的字符串，也可能是 date/datetime 对象
        if initial is None:
            field_value = ""
        elif is_datetime:
            field_value = (initial if isinstance(initial, str) else
                           initial.strftime("%Y-%m-%d %H:%M"))
        else:
            field_value = (initial if isinstance(initial, str) else
                           initial.strftime("%Y-%m-%d"))
        # 用固定 24x24 的小图标容器，避免 IconButton 默认 48x48 把输入框撑高
        cal_icon = ft.Container(
            content=ft.Icon(ft.Icons.CALENDAR_MONTH, size=18,
                            color=ft.Colors.GREY_600),
            width=24, height=24, alignment=ft.Alignment.CENTER,
            on_click=lambda e: pick_date(page, f.label, c, with_time=is_datetime))
        c = style_field(ft.TextField(
            label=label,
            read_only=not is_datetime,
            value=field_value,
            suffix=cal_icon))
        c._field = f
    elif f.ftype == "choice":
        opts = f.options or []
        # 默认取第一个选项；标记 no_default 的字段（如自定义字段的所属模块）
        # 留空，强制用户主动选择，避免默认值把记录存进错误的模块
        if initial is not None:
            sel_value = initial
        else:
            sel_value = None if f.no_default else (opts[0][0] if opts else None)
        c = SearchSelect(page, label=f.label,
                         options=[ft.dropdown.Option(key=v, text=t) for v, t in opts],
                         value=sel_value)
    elif f.ftype == "multichoice":
        # 多选岗位：标签置顶，复选框横向排列（三个一行）
        opts = f.options or []
        selected = set(x for x in str(initial or "").split(",") if x)
        checkboxes = []
        box_map = {}
        for v, t in opts:
            cb = ft.Checkbox(label=t, value=(str(v) in selected))
            checkboxes.append(cb)
            box_map[str(v)] = cb
        c = ft.Column([
            ft.Text(f.label + ("*" if f.required else ""), size=12,
                    color=ft.Colors.GREY_700),
            ft.Row(checkboxes, spacing=16, vertical_alignment=ft.CrossAxisAlignment.START),
        ], spacing=8, tight=True)
        c.boxes = box_map
    elif f.ftype == "ref":
        parent_id = None
        if f.ref_parent and initial_all:
            pv = initial_all.get(f.ref_parent)
            parent_id = pv.id if hasattr(pv, "id") else pv
        opts = ref_options(f, parent_id)
        # 可搜索选择：点击弹出搜索框 + 过滤列表（shadcn Combobox 模式）
        c = SearchSelect(page, label=f.label,
                         options=[ft.dropdown.Option(key=str(i), text=t) for i, t in opts],
                         value=str(initial) if initial is not None else None)
    elif f.ftype == "switch":
        c = ft.Switch(label=f.label, value=bool(initial))
    else:
        c = style_field(ft.TextField(
            label=f.label + ("*" if f.required else ""),
            value="" if initial is None else str(initial)))
    c._field = f  # 控件关联字段规格（下划线属性不参与序列化）
    return c


def pick_date(page: ft.Page, label: str, target: ft.TextField, with_time: bool = False):
    MONTHS = [(m, f"{m}月") for m in range(1, 13)]
    years = [str(y) for y in range(2000, 2101)]

    now = datetime.datetime.now()
    cur_year = str(now.year)
    cur_month = str(now.month)
    cur_day = now.day

    year_dd = ft.Dropdown(options=[ft.dropdown.Option(y) for y in years],
                          value=cur_year, width=110, dense=True)
    month_dd = ft.Dropdown(options=[ft.dropdown.Option(str(m), f"{m}月") for m in range(1, 13)],
                           value=cur_month, width=100, dense=True)

    day_grid = ft.GridView(runs_count=7, max_extent=40, spacing=4, run_spacing=4)

    def build_days(y, m):
        import calendar
        cal = calendar.monthcalendar(y, m)
        day_grid.controls.clear()
        for wd in ["一", "二", "三", "四", "五", "六", "日"]:
            day_grid.controls.append(ft.Container(ft.Text(wd, size=12, weight=ft.FontWeight.BOLD),
                                                  alignment=ft.Alignment.CENTER, bgcolor=ft.Colors.GREY_200,
                                                  border_radius=4))
        for week in cal:
            for d in week:
                if d == 0:
                    day_grid.controls.append(ft.Container())
                else:
                    sel = (d == cur_day and str(y) == cur_year and str(m) == cur_month)
                    day_grid.controls.append(
                        ft.Container(
                            content=ft.Text(str(d), size=13,
                                            color=ft.Colors.WHITE if sel else ft.Colors.BLACK_87),
                            alignment=ft.Alignment.CENTER,
                            bgcolor=ft.Colors.BLUE_400 if sel else None,
                            border_radius=14,
                            on_click=(lambda dd: lambda e: select_day(dd))(d)))
        day_grid.update()

    def select_day(d):
        nonlocal cur_day
        cur_day = d
        y = int(year_dd.value); m = int(month_dd.value)
        target.value = f"{y:04d}-{m:02d}-{d:02d}" if not with_time \
            else f"{y:04d}-{m:02d}-{d:02d} {target.value.split(' ')[1] if ' ' in target.value else '09:00'}"
        target.update()
        page.pop_dialog()

    def on_year_change(e):
        nonlocal cur_year
        cur_year = year_dd.value
        build_days(int(cur_year), int(month_dd.value))

    def on_month_change(e):
        nonlocal cur_month
        cur_month = month_dd.value
        build_days(int(year_dd.value), int(cur_month))

    year_dd.on_change = on_year_change
    month_dd.on_change = on_month_change

    dlg = ft.AlertDialog(
        modal=True,
        title=ft.Text("选择日期"),
        content=ft.Column([
            ft.Row([ft.Text("年份：", size=13), year_dd,
                    ft.Text("月份：", size=13), month_dd],
                   alignment=ft.MainAxisAlignment.START, spacing=10),
            ft.Container(day_grid, height=260),
        ], tight=True, spacing=10),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("确定", on_click=lambda e: select_day(cur_day)),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.show_dialog(dlg)
    # 对话框已加到页面上，现在才能初始化日历网格
    build_days(int(cur_year), int(cur_month))


def control_value(f: Field, c) -> object:
    """从控件取值并转换类型（单选组通过 input_control 代理）"""
    if f.ftype == "multichoice":
        boxes = getattr(c, "boxes", {})
        return ",".join(v for v, cb in boxes.items() if cb.value)
    tc = getattr(c, "input_control", c)
    if f.ftype == "switch":
        return bool(tc.value)
    v = tc.value
    if f.ftype == "ref":
        return int(v) if v else None
    if f.ftype == "number":
        if not v:
            return None
        return int(float(v)) if f.number_int else float(v)
    if f.ftype in ("date", "datetime"):
        if not v:
            return None
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                d = datetime.datetime.strptime(v.strip(), fmt)
                return d if f.ftype == "datetime" else d.date()
            except ValueError:
                continue
        raise ValueError(f"{f.label} 格式错误，应为 YYYY-MM-DD{' HH:MM' if f.ftype=='datetime' else ''}")
    if v is None:
        return None
    s = str(v).strip()
    if s:
        return s
    # 文本类字段为空时存空串，避免 NOT NULL 约束报错
    return "" if f.ftype in ("text", "multiline") else None


def apply_ref_linkage(fields, controls):
    """为带 ref_parent 的字段设置父子下拉联动及反向带出（可复用于自定义表单）"""
    for f in fields:
        if not f.form or not f.ref_parent:
            continue
        parent_c = controls.get(f.ref_parent)
        child_c = controls.get(f.key)
        if parent_c is None or child_c is None:
            continue

        def on_parent_change(e, cf=f, cc=child_c):
            pid = int(e.control.value) if e.control.value else None
            opts = ref_options(cf, pid) if pid else []
            cc.options = [ft.dropdown.Option(key=str(i), text=t) for i, t in opts]
            cc.value = None
            try:
                cc.update()
            except Exception:
                pass

        parent_c.on_change = on_parent_change

        # 反向联动：选择子字段（如车站）后自动带出父字段（如客户）
        if f.auto_fill:
            fill_key = f.auto_fill

            def on_child_change(e, cf=f, fill=fill_key, pc=parent_c):
                if not e.control.value or pc.value:
                    return
                obj = cf.ref_model.get_by_id(int(e.control.value))
                fk = getattr(obj, f"{fill}_id", None)
                if fk:
                    pc.value = str(fk)
                    try:
                        pc.update()
                    except Exception:
                        pass

            child_c.on_change = on_child_change


def make_tabs(items, on_change=None):
    """flet 1.x Tabs 组合：items = [(label, content), ...]

    content 是带 refresh/reset/focus 的视图（如 crud_view 返回体，可能
    再包一层 Container）。这些方法代理到 Tabs 实例上，否则主界面
    _navigate_inner 的 hasattr(view, "refresh") 检查不到，切页不刷新：
    自定义字段定义增删后，tabs 里的业务界面不会重新加载字段。
    """
    bar = ft.TabBar(tabs=[ft.Tab(label=t) for t, _ in items])
    view = ft.TabBarView(expand=True, controls=[c for _, c in items])
    tabs = ft.Tabs(length=len(items), selected_index=0, expand=True,
                   content=ft.Column([bar, view], expand=True, spacing=0),
                   on_change=on_change)

    def _proxy(name):
        def call(*args, **kwargs):
            for c in view.controls:
                fn = getattr(c, name, None)
                if not callable(fn):
                    inner = getattr(c, "content", None)
                    fn = getattr(inner, name, None) \
                        if inner is not None else None
                if callable(fn):
                    try:
                        fn(*args, **kwargs)
                    except Exception:
                        pass
        return call
    tabs.refresh = _proxy("refresh")
    tabs.reset = _proxy("reset")
    tabs.focus = _proxy("focus")
    return tabs


def form_cell(f: Field, c):
    """统一表单单元格：等宽、等高、标签位置一致。

    - Dropdown 默认按内容取最小宽度，包 Row + expand 后与 TextField 同宽
    - 去掉控件自带的浮动 label，改用统一的上方文字标签，避免
      "有值字段 label 浮到框上、空字段 label 还在框内"的错位
    """
    full = f.ftype == "multiline"
    col = {"xs": 12} if full else {"xs": 12, "sm": 6, "md": 4}
    if f.ftype == "multichoice":
        # 复选框组自带上方标签，与统一风格一致；独占一行，不与其他字段并排
        c.expand = True
        col = {"xs": 12}
        return ft.Container(
            ft.Row([c], spacing=0,
                   vertical_alignment=ft.CrossAxisAlignment.CENTER), col=col)
    if isinstance(c, SearchSelect):
        ui = c.control          # 组合控件：实际 UI 树节点
        ui.expand = True
    else:
        if isinstance(c, (ft.TextField, ft.Dropdown, ft.Switch)):
            c.label = None
        c.expand = True
        ui = c
    row = ft.Row([ui], spacing=0,
                 vertical_alignment=ft.CrossAxisAlignment.CENTER)
    header = ft.Text(f.label + ("*" if f.required else ""), size=12,
                     color=ft.Colors.GREY_700)
    return ft.Container(ft.Column([header, row], spacing=2, tight=True),
                        col=col)


def dialog_title(page: ft.Page, title: str):
    """对话框标题行：标题 + 右上角关闭按钮（比只有底部按钮更直观、好看）"""
    return ft.Row([
        ft.Text(title, expand=True),
        ft.IconButton(ft.Icons.CLOSE, icon_size=18, tooltip="关闭",
                      on_click=lambda e: page.pop_dialog()),
    ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
       vertical_alignment=ft.CrossAxisAlignment.CENTER, tight=True)


def form_dialog(page: ft.Page, title: str, fields: list, initial: Optional[dict],
                on_save, width: int = 720, compose=None):
    """构建并打开表单对话框；initial 为 {key: value}；支持 ref 字段联动；
    compose(controls, set_values)：打开时及源字段变化时实时刷新派生字段"""
    initial = initial or {}
    controls = {}
    for f in fields:
        if f.form:
            controls[f.key] = build_control(page, f, initial.get(f.key, f.default),
                                            initial)
    apply_ref_linkage(fields, controls)

    err = ft.Text("", color=ft.Colors.RED, size=12, visible=False)

    def save(e):
        vals = {}
        try:
            for f in fields:
                if not f.form:
                    continue
                v = control_value(f, controls[f.key])
                if False and f.required and (v is None or v == "" or v is False and f.ftype != "switch"):
                    # 约束已放宽：必填项为空时允许保存，缺失值统一存为 null
                    raise ValueError(f"必填项未填写：{f.label}")
                vals[f.key] = v
        except ValueError as ex:
            err.value = str(ex)
            err.visible = True
            page.update()
            return
        try:
            on_save(vals)
        except Exception as ex:
            err.value = f"保存失败：{ex}"
            err.visible = True
            page.update()
            return
        page.pop_dialog()

    if compose:
        shown = {"v": False}

        def set_values(vals):
            for k, v in vals.items():
                c = controls.get(k)
                if c is not None and v is not None:
                    c.value = v
            if shown["v"]:
                page.update()

        compose(controls, set_values)

    rows = [form_cell(f, controls[f.key]) for f in fields if f.form]
    dlg = ft.AlertDialog(
        modal=True, title=dialog_title(page, title),
        content=ft.Container(ft.Column([ft.ResponsiveRow(rows), err], tight=True,
                                       scroll=ft.ScrollMode.AUTO), width=width),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("保存", on_click=save),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.show_dialog(dlg)
    if compose:
        shown["v"] = True


def confirm(page: ft.Page, message: str, on_yes):
    dlg = ft.AlertDialog(
        modal=True, title=ft.Text("确认操作"),
        content=ft.Text(message),
        actions=[
            ft.TextButton("取消", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("确定", on_click=lambda e: (page.pop_dialog(), on_yes(e))),
        ],
        actions_alignment=ft.MainAxisAlignment.END,
    )
    page.show_dialog(dlg)


def snack(page: ft.Page, msg: str, error: bool = False):
    """非阻塞提示条：保存流程中弹出后，表单对话框仍可正常 pop 关闭"""
    page.snack_bar = ft.SnackBar(
        content=ft.Text(msg),
        bgcolor=ft.Colors.RED_600 if error else None,
        duration=3000)
    page.snack_bar.open = True
    page.update()


# ---------- 附件 ----------
def attachment_dialog(page: ft.Page, biz_type: str, biz_id: int,
                      on_change=None):
    # on_change：附件新增/删除成功后回调（供外层列表实时刷新附件图标着色）
    # flet 1.x：pick_files 为 async 方法并直接返回文件列表，
    # on_result 回调不再触发，必须 await 返回值
    picker = ft.FilePicker()
    page.services.append(picker)

    def _confirm_delete_attachment(aid, file_path):
        # 删除附件前弹确认框，确认后再删库记录和磁盘文件，防止误删
        def _do_delete(e):
            Attachment.delete().where(Attachment.id == aid).execute()
            _try_remove(os.path.join(ATTACH_DIR, file_path))
            refresh_list()
            snack(page, "附件已删除")
            if on_change:
                on_change()
        confirm(page, "确定删除该附件？", _do_delete)

    def refresh_list():
        atts = Attachment.select().where(Attachment.biz_type == biz_type,
                                         Attachment.biz_id == biz_id)
        rows = []
        for a in atts:
            full = os.path.join(ATTACH_DIR, a.file_path)
            rows.append(ft.ListTile(
                leading=ft.Icon(ft.Icons.ATTACH_FILE),
                title=ft.Text(a.file_name),
                subtitle=ft.Text(f"{a.file_size/1024:.1f} KB · {a.created_at:%Y-%m-%d %H:%M}",
                                 size=11),
                trailing=ft.Row([
                    ft.IconButton(ft.Icons.OPEN_IN_NEW, tooltip="打开文件",
                                  on_click=lambda e, p=full, n=a.file_name:
                                  _open_attachment(p, n)),
                    ft.IconButton(ft.Icons.FOLDER_OPEN, tooltip="打开所在文件夹",
                                  on_click=lambda e, p=full:
                                  _open_attach_folder(p)),
                    ft.IconButton(ft.Icons.DELETE, tooltip="删除",
                                  on_click=lambda e, aid=a.id, fn=a.file_path:
                                  _confirm_delete_attachment(aid, fn)),
                ], tight=True),
            ))
        lst.controls = rows if rows else [ft.Text("暂无附件", color=ft.Colors.GREY_500)]
        dlg.update()

    def _try_remove(path):
        try:
            if os.path.exists(path):
                os.remove(path)
        except OSError:
            pass

    async def _open_attachment(full_path, file_name):
        # 网页版（浏览器）没有本地文件句柄：下载到用户机器后自行打开
        if bool(getattr(page, "web", False)):
            try:
                with open(full_path, "rb") as fh:
                    data = fh.read()
                await picker.save_file(file_name=file_name, src_bytes=data)
                snack(page, "附件已开始下载，下载后即可打开")
            except Exception:
                snack(page, "附件下载失败", error=True)
        else:
            try:
                os.startfile(full_path)
            except OSError:
                snack(page, "打开失败：文件可能已被移动", error=True)

    def _open_attach_folder(full_path):
        # 网页版无“所在文件夹”概念，提示改用下载
        if bool(getattr(page, "web", False)):
            snack(page, "网页版无本地文件夹，请点「打开文件」下载后查看")
            return
        try:
            os.startfile(os.path.dirname(full_path))
        except OSError:
            snack(page, "打开文件夹失败", error=True)

    async def upload_files(e):
        # with_data=True：网页模式下 path 为 None，文件内容随 bytes 返回
        files = await picker.pick_files(allow_multiple=False, with_data=True)
        if not files:
            return
        f = files[0]
        try:
            sub = os.path.join(biz_type, str(biz_id))
            os.makedirs(os.path.join(ATTACH_DIR, sub), exist_ok=True)
            rel = os.path.join(sub, f"{datetime.datetime.now():%Y%m%d%H%M%S%f}_{f.name}")
            dest = os.path.join(ATTACH_DIR, rel)
            if getattr(f, "bytes", None):
                with open(dest, "wb") as out:
                    out.write(f.bytes)
            elif f.path:
                shutil.copy(f.path, dest)
            else:
                snack(page, "上传失败：无法读取所选文件", error=True)
                return
            Attachment.create(biz_type=biz_type, biz_id=biz_id, file_name=f.name,
                              file_path=rel,
                              file_size=f.size or os.path.getsize(dest))
        except Exception as ex:
            snack(page, f"上传失败：{ex}")
            return
        refresh_list()
        snack(page, "附件已上传")
        if on_change:
            on_change()

    lst = ft.ListView(expand=True, spacing=2)
    dlg = ft.AlertDialog(
        modal=True, title=ft.Text("附件管理"),
        content=ft.Container(ft.Column([lst], tight=True), width=520, height=380),
        actions=[
            ft.TextButton("上传附件", on_click=upload_files),
            ft.TextButton("关闭", on_click=lambda e: page.pop_dialog()),
        ],
    )
    page.show_dialog(dlg)
    refresh_list()

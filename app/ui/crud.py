"""通用 CRUD 列表视图：搜索、新增、编辑、删除、Excel 导入导出、打印、附件"""
import datetime
import json
import os
import tempfile
import time

import flet as ft
import openpyxl
from functools import reduce
from operator import or_
from peewee import fn

from typing import Optional

from app.models import Attachment, CustomFieldDef, db
from app.services import helpers
from app.services.custom_fields import list_fields, parse_custom_data
from app.services.helpers import gen_code, log_op
from app.ui.widgets import (Field, attachment_dialog, confirm, form_dialog,
                            relax_auto_code, snack)


# 列宽分配策略（不写死像素）：把列表可用宽度按字段类型权重等比分配给每一列，
# 所有列都完整显示、总宽贴合容器，从根上不出现横向滚动条；
# 单元格内容超出列宽时省略号截断，悬停可查看完整内容
COL_WEIGHTS = {"text": 1.0, "multiline": 1.3, "choice": 0.72,
               "multichoice": 0.95, "ref": 1.0, "number": 0.6,
               "date": 0.78, "datetime": 1.15, "switch": 0.5}

# 操作列（编辑/附件/删除）固定预留宽度：3 个 34px 小按钮 + 间距 + 余量
ACTIONS_COL_W = 132
_COL_SPACING = 10

# 窗口边框、侧边导航、分隔线、页面与视图内边距的合计预留量
CHROME_W = 130

# 搜索框纳入的字段类型：布尔开关无搜索意义，其余列表内可见字段全部纳入
# （日期为 ISO 字符串、数字由 SQLite 隐式转换，均可做关键字包含匹配）
_SEARCHABLE = ("text", "multiline", "choice", "multichoice",
               "date", "datetime", "number")


def avail_width(page) -> int:
    """列表容器可用宽度 = 窗口宽 - 侧边栏/分隔线/内边距等固定占用"""
    w = 0
    try:
        w = int(getattr(page.window, "width", 0) or 0)
    except Exception:
        w = 0
    if w <= 0:
        w = 1280
    return max(320, w - CHROME_W)


def fit_widths(page, weights: list, reserved: int = 0) -> list:
    """把可用宽度按权重顺序分配给每一列，保证总宽不超出容器宽度"""
    if not weights:
        return []
    budget = max(160, avail_width(page) - reserved - 24)
    total = sum(weights)
    return [max(48, int(budget * w / total)) for w in weights]


def _cell(v, width: int, ftype: str = "text", on_tap=None) -> ft.Control:
    """数据单元格。on_tap 可选：挂到 DataCell 上实现「单击行高亮、双击打开
    编辑」——不能改用 DataRow.on_select_change，它会让每行前面长出 checkbox。"""
    txt = helpers.fmt_date(v) if v is not None else ""
    if not txt:
        txt = "-"
    return ft.DataCell(ft.Container(
        ft.Text(txt, size=13, no_wrap=True, max_lines=1,
                overflow=ft.TextOverflow.ELLIPSIS, tooltip=txt),
        width=width,
        clip_behavior=ft.ClipBehavior.HARD_EDGE),
        on_tap=on_tap)


# 列表行内附件图标：有附件时高亮为醒目的大红，无附件保持默认灰
ATTACH_ICON_ACTIVE = ft.Colors.RED_600


def row_icon_button(icon, tooltip, on_click, icon_color=None) -> ft.IconButton:
    """列表行内小图标按钮：压缩触摸区（默认 48px 会撑爆操作列），保证按钮完整显示"""
    return ft.IconButton(icon, icon_size=17, tooltip=tooltip, on_click=on_click,
                         icon_color=icon_color, width=34, height=34, padding=2)


def _parse_import_value(f: Field, raw) -> object:
    if raw is None or raw == "":
        return None
    s = str(raw).strip()
    if f.ftype == "choice":
        for v, label in f.options:
            if s in (str(v), label):
                return v
        raise ValueError(f"{f.label} 取值无效: {s}")
    if f.ftype == "multichoice":
        label_map = {label: str(v) for v, label in (f.options or [])}
        parts = [label_map.get(x.strip(), x.strip())
                 for x in s.split(",") if x.strip()]
        return ",".join(parts)
    if f.ftype == "ref":
        q = f.ref_model.select()
        for r in q:
            if str(r) == s or getattr(r, "name", "") == s or \
                    getattr(r, "code", "") == s or getattr(r, "emp_no", "") == s:
                return r.id
        raise ValueError(f"{f.label} 未找到档案记录: {s}")
    if f.ftype == "number":
        return int(float(s)) if f.number_int else float(s)
    if f.ftype in ("date", "datetime"):
        for fmt in ("%Y-%m-%d %H:%M", "%Y/%m/%d %H:%M", "%Y-%m-%d", "%Y/%m/%d"):
            try:
                d = datetime.datetime.strptime(s, fmt)
                return d if f.ftype == "datetime" else d.date()
            except ValueError:
                continue
        raise ValueError(f"{f.label} 日期格式错误: {s}")
    if f.ftype == "switch":
        return s in ("1", "是", "true", "True", "Y", "开")
    return s


def _export_value(rec, f: Field, cf_data: Optional[dict] = None) -> object:
    """导出/打印取值：与列表显示保持一致——choice/多选转中文标签、开关转是否、
    外键转名称、自定义字段从 custom_data 读取，避免 Excel 里出现英文 key"""
    cf_data = cf_data or {}
    if f.key.startswith("__cf__"):
        return cf_data.get(f.key, "")
    v = getattr(rec, f.key, "")
    if f.formatter:
        v = f.formatter(rec)
    elif f.ftype == "choice" and f.options:
        v = dict((str(k), lbl) for k, lbl in f.options).get(str(v), v)
    elif f.ftype == "multichoice" and f.options:
        _m = dict((str(k), lbl) for k, lbl in f.options)
        v = ",".join(_m.get(str(p).strip(), str(p).strip())
                     for p in str(v).split(",") if str(p).strip())
    elif f.ftype == "switch":
        v = "是" if v else "否"
    elif hasattr(v, "__str__") and not isinstance(v, (str, int, float, bool,
                                                      datetime.date,
                                                      datetime.datetime,
                                                      type(None))):
        v = str(v)
    return v


def crud_view(page: ft.Page, *, model, title: str, module: str, fields: list,
              order_by=None, auto_code: str = None,
              on_after_create=None, on_before_save=None, on_after_save=None,
              on_after_delete=None, extra_row_actions=None,
              form_width: int = 720, fixed_filter=None, form_builder=None,
              allow_add: bool = True, compose=None,
              custom_fields: bool = False, auto_complete: tuple = None):
    """构建通用增删改查视图，返回带 refresh() 的 Control

    custom_fields: 是否启用自定义扩展字段（从 CustomFieldDef 动态加载）
    auto_complete: (状态值, 时间字段key)，如 ("done", "completed_time")
        或 ("reimbursed", "reimburse_time")。状态变为该值且记录原本
        没有该时间时，自动写入当前时间；用户手动填写/修改/清空了表单
        里的时间则尊重用户（新增时用户填了就不覆盖）
    """

    fields = relax_auto_code(fields, auto_code)
    # 保存基础字段（不含自定义字段），用于重新加载时恢复
    _base_fields = list(fields)

    # 动态加载自定义字段定义，转换为 Field 对象追加到 fields 列表
    custom_field_defs: list = []
    if custom_fields:
        try:
            from app.ui.widgets import Field as _Field
            for fd in list_fields(module):
                custom_field_defs.append(fd)
                fields.append(_Field(
                    key=f"__cf__{fd.field_key}",
                    label=fd.field_label,
                    ftype=fd.field_type,
                    options=json.loads(fd.options) if fd.options else [],
                    required=fd.required,
                    column=fd.show_in_list,
                    form=True,
                ))
        except Exception:
            pass

    state = {"q": "", "status": None, "view": None, "highlight_id": None,
             "page": 0,
             "_custom_field_keys": [f"__cf__{fd.field_key}" for fd in custom_field_defs]}   # page：当前页码（从 0 开始），分页加载用

    def _reload_custom_fields():
        """重新加载自定义字段定义：移除旧的 __cf__ 字段，重新从数据库加载并追加。
        用于删除/修改自定义字段后，表格列和表单字段能动态刷新。"""
        nonlocal fields, custom_field_defs, _n_cols, _overhead
        if not custom_fields:
            return
        try:
            from app.ui.widgets import Field as _Field
            # 1. 移除所有已存在的 __cf__ 字段
            fields = [f for f in _base_fields if not f.key.startswith("__cf__")]
            # 2. 重新加载数据库定义
            custom_field_defs = list(list_fields(module))
            for fd in custom_field_defs:
                fields.append(_Field(
                    key=f"__cf__{fd.field_key}",
                    label=fd.field_label,
                    ftype=fd.field_type,
                    options=json.loads(fd.options) if fd.options else [],
                    required=fd.required,
                    column=fd.show_in_list,
                    form=True,
                ))
            # 3. 更新 state 中的字段键
            state["_custom_field_keys"] = [f"__cf__{fd.field_key}" for fd in custom_field_defs]
            # 4. 重新计算列数开销（列数可能变了）
            _n_cols = len([f for f in fields if f.column]) + 1
            _overhead = _COL_SPACING * _n_cols + 30
        except Exception:
            pass

    picker_import = ft.FilePicker()
    picker_export = ft.FilePicker()
    picker_att = ft.FilePicker()
    if not hasattr(page, "services") or page.services is None:
        page.services = []
    page.services.extend([picker_import, picker_export, picker_att])
    export_meta = {}

    def _fields_by_key():
        return {f.key: f for f in fields}

    # ---------- 查询 ----------
    def query():
        q = model.select()
        if fixed_filter:
            q = fixed_filter(q)
        if state["q"]:
            conds = []
            # 搜索框覆盖列表内所有可见字段：文本/多行/日期/日期时间/数字直接关键字匹配
            for f in fields:
                if f.column and f.ftype in _SEARCHABLE and hasattr(model, f.key):
                    conds.append(getattr(model, f.key).contains(state["q"]))
            # choice 字段额外按显示文本匹配（存储值是 key，用户输入的是中文标签）
            for f in fields:
                if f.column and f.ftype == "choice" and f.options \
                        and hasattr(model, f.key):
                    matched = [str(v) for v, lbl in f.options
                               if state["q"].lower() in str(lbl).lower()]
                    if matched:
                        conds.append(getattr(model, f.key).in_(matched))
            # ref 类型字段通过关联模型的 name 搜索（如车站、办事处、工程师）
            for f in fields:
                if f.column and f.ftype == "ref" and f.ref_model \
                        and hasattr(model, f.key) and hasattr(f.ref_model, "name"):
                    ref_ids = [r.id for r in f.ref_model.select().where(
                        f.ref_model.name.contains(state["q"]))]
                    if ref_ids:
                        # 兼容两种命名：常规外键列是 `{key}_id`；调派记录这类
                        # 直接以列名作 key 的（personnel_id 不关联 Personnel），
                        # field key 本身就是数据库列，禁止再拼一次 _id
                        fk_field = f.key if hasattr(model, f.key) \
                            else f"{f.key}_id"
                        if hasattr(model, fk_field):
                            conds.append(getattr(model, fk_field).in_(ref_ids))
            if conds:
                q = q.where(reduce(or_, conds))
        if state["status"] and hasattr(model, "status"):
            q = q.where(model.status == state["status"])
        return q.order_by(*(order_by or [model.id.desc()]))

    # ---------- 表格 ----------
    # 主列表行交互：单击高亮、双击打开编辑。
    # - 不用 DataRow.on_select_change：Flet 文档明确它会“给每行行首长出
    #   checkbox”，用户没勾选需求，不能引入这列。
    # - 用 DataCell.on_tap：每次单击都会上报；在回调里判断两次点击是否
    #   同一行且间隔 < _DBL_TAP_MS 来识别双击（不依赖 on_double_tap 的
    #   手势竞争，更稳）。
    # - 单击只改 row.selected 再 page.update()，不调 refresh()（重画列表
    #   会重建控件树，可能把手势判定打断）。
    _DBL_TAP_MS = 350
    row_map = {}   # {记录id: DataRow} 当前页行对象，供选中态即时更新
    _last_tap = {"id": None, "t": 0.0}

    def _select_row(rec_id):
        for rid, row in row_map.items():
            row.selected = (rid == rec_id)

    def _row_tap(rec, e=None):
        now = time.monotonic()
        is_double = (_last_tap["id"] == rec.id and
                     (now - _last_tap["t"]) * 1000 < _DBL_TAP_MS)
        _last_tap["id"] = rec.id
        _last_tap["t"] = now
        state["highlight_id"] = rec.id   # 高亮（翻页/重查后仍保持）
        _select_row(rec.id)
        try:
            page.update()
        except Exception:
            pass
        if is_double:
            open_edit(rec)

    def render_rows():
        # 分页加载：只按当前页取数（LIMIT/OFFSET），避免一次性把全部记录读进内存
        page_size = helpers.get_page_size()
        total = query().count()
        # 筛选变化/删除记录后页码越界时，自动回落到最后一页，避免出现空白页
        max_page = max(0, (total - 1) // page_size)
        if state["page"] > max_page:
            state["page"] = max_page
        recs = query().limit(page_size).offset(state["page"] * page_size)
        rows = []
        row_map.clear()   # 行对象与数据页一起重建，单击高亮只作用于当前页
        # 附件数按 biz_id 一次分组查完，供附件图标着色（有附件高亮为红色）
        attach_counts = {}
        rec_ids = [r.id for r in recs]
        if rec_ids:
            cnt = (Attachment
                   .select(Attachment.biz_id, fn.COUNT(Attachment.id).alias("n"))
                   .where((Attachment.biz_type == module) &
                          Attachment.biz_id.in_(rec_ids))
                   .group_by(Attachment.biz_id))
            attach_counts = {c.biz_id: c.n for c in cnt}
        custom_keys = state.get("_custom_field_keys", [])
        for r in recs:
            cells = []
            cf_data = parse_custom_data(r) if custom_keys else {}
            for f in fields:
                if not f.column:
                    continue
                # 自定义字段从 custom_data JSON 中读取
                if f.key in custom_keys:
                    v = cf_data.get(f.key, "")
                else:
                    try:
                        v = getattr(r, f.key, None)
                    except Exception:
                        v = None
                if hasattr(v, "__str__") and not isinstance(v, (str, int, float, bool,
                                                                datetime.date,
                                                                datetime.datetime, type(None))):
                    v = str(v)
                if f.formatter:
                    v = f.formatter(r)
                elif f.ftype == "choice" and f.options:
                    v = dict((str(k), lbl) for k, lbl in f.options).get(str(v), v)
                cells.append(_cell(v, col_w.get(f.key, 100), f.ftype,
                                   on_tap=lambda e, rec=r: _row_tap(rec)))
            n = attach_counts.get(r.id, 0)
            actions = [
                row_icon_button(ft.Icons.EDIT, "编辑",
                                lambda e, rec=r: open_edit(rec)),
                row_icon_button(ft.Icons.ATTACH_FILE,
                                f"附件（{n}个）" if n else "附件（无）",
                                lambda e, rec=r: attachment_dialog(
                                    page, module, rec.id, on_change=refresh),
                                icon_color=ATTACH_ICON_ACTIVE if n else None),
                row_icon_button(ft.Icons.DELETE, "删除",
                                lambda e, rec=r: on_row_delete(rec)),
            ]
            if extra_row_actions:
                actions = extra_row_actions(r, page, refresh) + actions
            row = ft.DataRow(
                selected=r.id == state.get("highlight_id"),
                cells=cells + [ft.DataCell(ft.Container(
                    ft.Row(actions, tight=True, spacing=4), width=_act_w,
                    clip_behavior=ft.ClipBehavior.HARD_EDGE))])
            row_map[r.id] = row   # 登记当前页行对象：单击时即时更新选中背景
            rows.append(row)
        return rows, total

    # 操作列固定预留（extra_row_actions 会追加按钮，多留一档）
    _act_w = ACTIONS_COL_W + (48 if extra_row_actions else 0)
    # 列间距/行边距也要计入可用宽度预算，否则合计会超出容器
    _n_cols = len([f for f in fields if f.column]) + 1
    _overhead = _COL_SPACING * _n_cols + 30   # 列间距 * 列数 + 左右边距

    col_w = {}   # {字段key: 列宽}，窗口大小变化时随 refresh 重算

    def _rebuild_columns():
        nonlocal col_w
        widths = fit_widths(page, [COL_WEIGHTS.get(f.ftype, 1.0)
                                   for f in fields if f.column],
                            reserved=_act_w + _overhead)
        col_w = dict(zip([f.key for f in fields if f.column], widths))
        cols = [ft.DataColumn(ft.Container(
                    ft.Text(f.label, weight=ft.FontWeight.BOLD, no_wrap=True,
                            max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                            tooltip=f.label),
                    width=col_w.get(f.key, 100),
                    clip_behavior=ft.ClipBehavior.HARD_EDGE))
                for f in fields if f.column]
        cols.append(ft.DataColumn(ft.Container(
            ft.Text("操作", weight=ft.FontWeight.BOLD), width=_act_w)))
        table.columns = cols

    table = ft.DataTable(columns=[], column_spacing=_COL_SPACING)
    table.expand = True  # 撑满容器宽度，避免表格内容居中留白
    _rebuild_columns()

    def refresh(e=None):
        _reload_custom_fields()   # 自定义字段可能已被增删改，重新加载定义
        _rebuild_columns()   # 窗口大小可能变化，列宽按最新可用宽度重算
        rows, total = render_rows()
        table.rows = rows
        _update_pager(total)
        try:
            state["view"].update()   # 控件未挂载页面时跳过（如构建期/无头场景）
        except Exception:
            pass

    def reset(e=None):
        """切换页面时重置搜索与状态，避免残留上次的查询条件"""
        state["q"] = ""
        state["status"] = None
        state["highlight_id"] = None
        state["page"] = 0
        search.value = ""
        if hasattr(model, "status"):
            try:
                status_dd.value = None
            except Exception:
                pass
        refresh()

    def filter_by(value):
        """外部筛选入口（如统计卡片点击"项目名称"行）：
        把关键字填入搜索框并触发搜索，与手动输入完全等价"""
        search.value = value or ""
        _on_search()

    def clear_field_filter(e=None):
        """清除外部筛选：清空搜索框"""
        search.value = ""
        _on_search()

    def _update_pager(total):
        """上下页禁用、页码显示；总数缓存"""
        state["_total"] = total
        count_txt.value = f"共 {total} 条"   # 搜索/筛选后同步总数
        page_size = helpers.get_page_size()
        cur = state["page"]
        max_page = max(0, (total - 1) // page_size)
        if cur > max_page:
            state["page"] = cur = max_page
        first_btn.disabled = cur <= 0
        prev_btn.disabled = cur <= 0
        next_btn.disabled = cur >= max_page
        page_txt.value = f"第 {cur + 1} 页 / 共 {max_page + 1} 页"
        for c in (first_btn, prev_btn, next_btn, page_txt):
            try:
                c.update()
            except Exception:
                pass

    # 待办跳转定位用：优先取编号/工号等唯一标识文本，保证搜索结果能命中目标行
    _ID_KEYS = ("code", "emp_no", "no", "name", "model", "title")

    def _identify_text(rec):
        by_key = {}
        for f in fields:
            if f.column and f.ftype in _SEARCHABLE and hasattr(rec, f.key):
                v = getattr(rec, f.key, None)
                if v is None:
                    continue
                if f.ftype == "choice" and f.options:
                    v = dict((str(k), lbl) for k, lbl in f.options).get(str(v), v)
                s = str(v).strip()
                if s:
                    by_key[f.key] = s
        for k in _ID_KEYS:
            if by_key.get(k):
                return by_key[k]
        for k, s in by_key.items():   # 兜底：node_no 等编号型字段
            if k.endswith("_no"):
                return s
        return next(iter(by_key.values()), "")

    def focus(payload=None):
        """待办跳转：直接打开指定记录的编辑界面，payload={"id": 记录id}"""
        if not payload:
            return
        rec = model.get_or_none(model.id == payload.get("id"))
        if not rec:
            return
        # 分页后目标记录可能不在当前页：用其标识文本做一次搜索，确保跳转到它所在页
        kw = _identify_text(rec)
        if kw:
            state["q"] = kw
            search.value = kw
        state["highlight_id"] = rec.id
        state["page"] = 0
        refresh()
        open_edit(rec)

    # ---------- 增删改 ----------
    def open_add(e=None):
        def on_save(vals):
            # 标记 no_default 的必选字段（如自定义字段的所属模块）不允许
            # 留空：choice 默认会预选第一个选项，这里要求用户必须主动选择，
            # 防止自定义字段误存到第一个模块（设备台账）里
            for f in fields:
                if f.form and f.required and getattr(f, "no_default", False) \
                        and not vals.get(f.key):
                    raise ValueError(f"请选择{f.label}")
            if auto_code:
                code_key = "code"
                if not vals.get(code_key):
                    vals[code_key] = gen_code(auto_code)
            # 新增时状态直接选为已完成/已报销：自动记录完成/报销时间；
            # 表单里已填写时间的，以用户填的为准
            if auto_complete and str(vals.get("status") or "") == auto_complete[0] \
                    and not vals.get(auto_complete[1]):
                vals[auto_complete[1]] = datetime.datetime.now()
            # 分离自定义字段值（key 以 __cf__ 开头），其余写入模型字段
            cf_vals = {k[len("__cf__"):]: v for k, v in vals.items()
                       if k.startswith("__cf__")}
            model_vals = {k: v for k, v in vals.items()
                          if not k.startswith("__cf__") and v is not None}
            with db.atomic():
                rec = model.create(**model_vals)
                if cf_vals:
                    rec.custom_data = json.dumps(cf_vals, ensure_ascii=False)
                    rec.save()
            log_op(module, "create", module, rec.id)
            if on_after_create:
                on_after_create(rec)
            if on_after_save:
                on_after_save(rec, True)
            refresh()
            snack(page, "新增成功")
            return rec
        if form_builder:
            form_builder(page, f"新增{title}", None, on_save)
        else:
            form_dialog(page, f"新增{title}", fields, None, on_save, width=form_width,
                        compose=compose)

    def open_edit(rec):
        initial = {f.key: getattr(rec, f.key, None) for f in fields if f.form}
        for k, v in initial.items():
            if hasattr(v, "id"):
                initial[k] = v.id
        # 自定义字段初始值从 custom_data 中读取（未启用自定义字段时跳过，
        # 避免对没有 custom_data 字段的模型（如 CustomFieldDef）误访问）
        cf_data = parse_custom_data(rec) if state.get("_custom_field_keys") else {}
        for fd_key in state.get("_custom_field_keys", []):
            orig_key = fd_key[len("__cf__"):]
            if fd_key not in initial:
                initial[fd_key] = cf_data.get(orig_key, "")

        def on_save(vals):
            # 保存前回调：此时记录尚未修改，可供留痕等场景捕获旧值
            if on_before_save:
                on_before_save(rec, False)
            # 状态变为已完成/已报销且记录原本没有完成时间的，自动记录当前时间；
            # 表单里用户手动改过时间（含清空）则尊重用户：vals 有值不改、
            # rec 已有值不清空（用户清空后 vals 为 None 也会正常写空）
            if auto_complete and str(vals.get("status") or "") == auto_complete[0] \
                    and not vals.get(auto_complete[1]) \
                    and not getattr(rec, auto_complete[1], None):
                vals[auto_complete[1]] = datetime.datetime.now()
            if auto_code and not vals.get("code"):
                vals.pop("code", None)
            # 分离自定义字段值
            cf_vals = {k[len("__cf__"):]: v for k, v in vals.items()
                       if k.startswith("__cf__")}
            model_vals = {k: v for k, v in vals.items()
                          if not k.startswith("__cf__")}
            # None 仅允许写入可空字段（引用/日期），其余保持原值
            nullable = {f.key for f in fields
                        if f.ftype in ("ref", "date", "datetime")}
            with db.atomic():
                for k, v in model_vals.items():
                    if v is None and k not in nullable:
                        continue
                    setattr(rec, k, v)
                if cf_vals:
                    cur = parse_custom_data(rec)
                    cur.update(cf_vals)
                    rec.custom_data = json.dumps(cur, ensure_ascii=False)
                rec.save()
            log_op(module, "update", module, rec.id)
            if on_after_save:
                on_after_save(rec, False)
            refresh()
            snack(page, "保存成功")
            return rec
        if form_builder:
            form_builder(page, f"编辑{title}", rec, on_save)
        else:
            form_dialog(page, f"编辑{title}", fields, initial, on_save, width=form_width,
                        compose=compose)

    def on_row_delete(rec):
        # 有无附件统一走确认弹窗；有附件时仅提示：需先在附件管理中删除全部附件
        n_att = Attachment.select().where(
            Attachment.biz_type == module,
            Attachment.biz_id == rec.id).count()
        if n_att:
            confirm(page, f"删除失败：该记录带有 {n_att} 个附件，"
                          "请先点击附件按钮删除全部附件后再删除记录",
                    lambda e: None)
            return
        confirm(page, "确定删除该记录？（可能会影响已关联数据）",
                lambda e, rec=rec: do_delete(rec))

    def do_delete(rec):
        try:
            model_class = type(rec)
            rec_id = getattr(rec, "id", None)
            with db.atomic():
                model_class.delete().where(model_class.id == rec_id).execute()
            log_op(module, "delete", module, rec_id)
            if on_after_delete:
                on_after_delete(rec_id)
            refresh()
            snack(page, "已删除")
        except Exception as ex:
            snack(page, f"删除失败：{ex}", error=True)

    # ---------- 导入导出打印 ----------
    col_fields = [f for f in fields if f.column]
    imp_fields = [f for f in fields if f.form and f.importable and
                  not (auto_code and f.key == "code")]

    def _export_row(rec, field_list) -> list:
        """整行导出取值；自定义字段值按记录解析一次，供该行所有字段共用"""
        cf_data = parse_custom_data(rec) if state.get("_custom_field_keys") else {}
        return [_export_value(rec, f, cf_data) for f in field_list]

    async def do_export(e):
        export_meta["mode"] = "excel"
        _web = bool(getattr(page, "web", False))
        try:
            recs = query()
            headers = [f.label for f in fields]
            rows = [_export_row(r, fields) for r in recs]
            data = helpers.export_excel_bytes(headers, rows)
            fname = f"{title}_{datetime.datetime.now():%Y%m%d_%H%M%S}.xlsx"
            if _web:
                # 网页版：save_file 不返回本地路径，直接把字节流交给浏览器下载
                await picker_export.save_file(file_name=fname, src_bytes=data)
            else:
                result = await picker_export.save_file("xlsx", file_name=fname)
                if not result:      # 用户在对话框中取消
                    return
                with open(result, "wb") as f:
                    f.write(data)
            log_op(module, "export", detail=f"导出{title} {len(rows)}条")
            snack(page, f"已导出 {len(rows)} 条记录")
        except Exception as ex:
            snack(page, f"导出失败：{ex}")

    async def do_print(e):
        recs = query()
        headers = [f.label for f in col_fields]
        rows = [_export_row(r, col_fields) for r in recs]
        if bool(getattr(page, "web", False)):
            # 网页版：下载 HTML 文件，下载后在浏览器打开即可打印/另存 PDF
            data = helpers.export_print_html_bytes(title, headers, rows)
            fname = f"{title}_{datetime.datetime.now():%Y%m%d_%H%M%S}.html"
            try:
                await picker_export.save_file(file_name=fname, src_bytes=data)
                snack(page, "打印文件已开始下载，下载后在浏览器打开即可打印/另存 PDF")
            except Exception as ex:
                snack(page, f"打印失败：{ex}")
        else:
            helpers.export_print_html(title, headers, rows)
            snack(page, "已生成打印页面（浏览器中可另存为 PDF）")

    def do_import(path):
        wb = openpyxl.load_workbook(path)
        ws = wb.active
        header_map = {}
        label_map = {f.label: f for f in imp_fields}
        for cell in ws[1]:
            if cell.value and str(cell.value).strip() in label_map:
                header_map[cell.column - 1] = label_map[str(cell.value).strip()]
        ok, fail, errors = 0, 0, []
        for row in ws.iter_rows(min_row=2):
            if all(c.value in (None, "") for c in row):
                continue
            vals = {}
            try:
                for idx, f in header_map.items():
                    v = _parse_import_value(f, row[idx].value if idx < len(row) else None)
                    if v is not None:
                        vals[f.key] = v
                missing = [f.label for f in imp_fields if f.required and vals.get(f.key) is None]
                if missing:
                    raise ValueError("缺少必填项: " + "、".join(missing))
                if auto_code and not vals.get("code"):
                    vals["code"] = gen_code(auto_code)
                with db.atomic():
                    rec = model.create(**vals)
                log_op(module, "import", module, rec.id)
                ok += 1
            except Exception as ex:
                fail += 1
                errors.append(f"第{row[0].row if row else '?'}行：{ex}")
        refresh()
        log_op(module, "import", detail=f"导入{title} 成功{ok} 失败{fail}")
        msg = [ft.Text(f"成功 {ok} 条，失败 {fail} 条",
                       color=ft.Colors.GREEN_700 if fail == 0 else ft.Colors.ORANGE_700)]
        if errors:
            msg.append(ft.Text("失败明细（前20条）：", size=12))
            msg += [ft.Text(x, size=11, color=ft.Colors.RED_400) for x in errors[:20]]
        dlg = ft.AlertDialog(title=ft.Text("导入结果"),
                             content=ft.Container(ft.Column(msg, scroll=ft.ScrollMode.AUTO),
                                                  width=480, height=300),
                             actions=[ft.TextButton("关闭",
                                     on_click=lambda ev: page.pop_dialog())])
        page.show_dialog(dlg)

    async def pick_import(e):
        # flet 1.x：await pick_files 直接返回所选文件，on_result 回调已失效
        # with_data=True：网页模式下 path 为 None，文件内容随 bytes 一并返回
        files = await picker_import.pick_files(
            file_type=ft.FilePickerFileType.CUSTOM,
            allowed_extensions=["xlsx"], allow_multiple=False, with_data=True)
        if not files:
            return
        f = files[0]
        try:
            if getattr(f, "bytes", None):
                # 网页版：字节流落盘为临时文件，复用与桌面版同一套导入逻辑
                tmp = os.path.join(tempfile.gettempdir(),
                                   f"vms_import_{datetime.datetime.now():%Y%m%d%H%M%S}.xlsx")
                with open(tmp, "wb") as out:
                    out.write(f.bytes)
                try:
                    do_import(tmp)
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
            elif f.path:
                do_import(f.path)
            else:
                snack(page, "导入失败：无法读取所选文件", error=True)
        except Exception as ex:
            snack(page, f"导入失败：{ex}")

    # ---------- 工具栏 ----------
    _TOOLBAR_HEIGHT = 30
    search = ft.TextField(label="搜索", width=260, dense=True, height=_TOOLBAR_HEIGHT,
                          content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                          on_submit=refresh)
    count_txt = ft.Text("", size=12, color=ft.Colors.GREY_600)
    page_txt = ft.Text(f"第 1 页 / 共 1 页", size=12, color=ft.Colors.GREY_600)
    page_size = helpers.get_page_size()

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
    toolbar_children = [
        search,
    ]
    if allow_add:
        toolbar_children += [
            ft.FilledButton("新增", icon=ft.Icons.ADD, on_click=open_add,
                            height=_TOOLBAR_HEIGHT),
            ft.OutlinedButton("导入Excel", icon=ft.Icons.UPLOAD_FILE,
                              height=_TOOLBAR_HEIGHT, on_click=pick_import),
        ]
    toolbar_children += [
        ft.OutlinedButton("导出Excel", icon=ft.Icons.DOWNLOAD, height=_TOOLBAR_HEIGHT,
                          on_click=do_export),
        ft.OutlinedButton("打印/PDF", icon=ft.Icons.PRINT, height=_TOOLBAR_HEIGHT,
                          on_click=do_print),
    ]
    if hasattr(model, "status"):
        status_opts = model.STATUS_LABELS if hasattr(model, "STATUS_LABELS") else \
            {"active": "启用", "disabled": "停用"}
        state["status"] = None
        status_dd = ft.Dropdown(label="状态", width=140, dense=True, value=None,
                                height=_TOOLBAR_HEIGHT,
                                content_padding=ft.Padding(left=12, top=8, right=12, bottom=8),
                                options=[ft.dropdown.Option(key="", text="全部")] +
                                        [ft.dropdown.Option(key=k, text=v)
                                         for k, v in status_opts.items()],
                                on_select=lambda e: (state.__setitem__("status",
                                                                        e.control.value or None),
                                                     state.__setitem__("page", 0),
                                                     refresh()))
        toolbar_children.append(status_dd)

    toolbar = ft.Row(toolbar_children, spacing=10,
                     height=56, scroll=ft.ScrollMode.AUTO,
                     vertical_alignment=ft.CrossAxisAlignment.CENTER)

    pager_row = ft.Row([
        first_btn, prev_btn, page_txt, next_btn,
        ft.Text(f"每页 {page_size} 条", size=11, color=ft.Colors.GREY_600),
        count_txt,
    ], spacing=10, alignment=ft.MainAxisAlignment.END, expand=True)

    def _on_search(e=None):
        state["q"] = search.value or ""
        state["highlight_id"] = None  # 用户主动搜索时取消高亮，避免干扰
        state["page"] = 0   # 搜索条件变化时回到第一页
        refresh()

    search.on_change = _on_search
    search.on_blur = _on_search
    search.on_submit = _on_search

    table_container = ft.Container(
        # 表格区独立垂直滚动：记录多时不出界、可翻看全部行
        # （列头会随内容一起滚动，列宽已按容器宽度分配，不会出现横向滚动）
        ft.Column([table], expand=True, spacing=0,
                  scroll=ft.ScrollMode.AUTO),
        expand=True, border=ft.Border.all(0.5, ft.Colors.GREY_300),
        border_radius=6, padding=8)

    # 分页条放在表格正下方，与列表同宽并靠右对齐；不覆盖表格内容，不挡住最后一行
    pager_bar = ft.Container(
        pager_row,
        alignment=ft.Alignment(1, 0),   # 右对齐，垂直居中
        padding=ft.Padding(0, 8, 8, 0))

    body = ft.Column([
        toolbar,
        table_container,
        pager_bar,
    ], expand=True, spacing=5)

    state["view"] = body
    body.refresh = refresh
    body.reset = reset
    body.focus = focus
    # 外部筛选入口（供统计卡片点击项目名称等场景调用）：填入搜索框即可
    body.filter_by = filter_by
    body.clear_field_filter = clear_field_filter
    # 构建阶段只填充数据，不调用 update（控件尚未挂载到页面）
    rows, total = render_rows()
    table.rows = rows
    count_txt.value = f"共 {total} 条"
    _update_pager(total)   # 首次打开即显示正确页码与禁用状态

    # 窗口大小变化时重算列宽，让表格随窗口缩放（不再固定宽度）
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

    return body

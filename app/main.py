"""主程序：登录、导航、全局搜索、提醒、托盘"""
import asyncio
import datetime
import os
import threading
import time

import flet as ft

from app.models import SysConfig, init_db, OperationLog
from app.services import backup, search as search_svc
from app.services.helpers import APP_VERSION, decrypt_secret, hash_password, verify_totp, avail_width, set_setting, export_excel
from app.services.reminder import ReminderService, _beep
from app.ui import (anomalies, contracts, customers, equipment, logistics,
                    offices, personnel, reimbursement, settings as settings_ui,
                    tasks, todo_center)
from app.ui.widgets import make_tabs, snack

NAV_ITEMS = [
    ("todo", "待办中心", ft.Icons.CHECKLIST),
    ("contracts", "合同管理", ft.Icons.ASSIGNMENT),
    ("customers", "客户管理", ft.Icons.BUSINESS),
    ("equipment", "设备台账", ft.Icons.PRECISION_MANUFACTURING),
    ("org", "组织与人员", ft.Icons.GROUPS),
    ("anomalies", "异常管理", ft.Icons.REPORT_PROBLEM),
    ("tasks", "任务管理", ft.Icons.TASK),
    ("reimbursement", "报销管理", ft.Icons.RECEIPT_LONG),
    ("logistics", "快运管理", ft.Icons.LOCAL_SHIPPING),
    ("logs", "操作日志", ft.Icons.HISTORY),
    ("settings", "系统设置", ft.Icons.SETTINGS),
]

# ---------- 应用图标（项目根目录 logo.ico） ----------
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGO_ICO = os.path.join(_ROOT_DIR, "logo.ico")
LOGO_PNG = os.path.join(_ROOT_DIR, "logo.png")


# ---------- 自动登录（免验证令牌） ----------
# 令牌 = SysConfig["app.auto_login_until"] 存的截止时间戳（秒）；
# 有效期天数 = SysConfig["app.auto_login_days"]，在 系统设置-通用设置 里改
AUTO_LOGIN_KEY = "app.auto_login_until"
AUTO_DAYS_KEY = "app.auto_login_days"


def _is_web(page) -> bool:
    """网页版判定：Flet Web 模式下页面运行在浏览器中（run_web.py 启动）"""
    return bool(getattr(page, "web", False))


def _auto_login_days(default=1):
    """自动登录有效期天数（1~7，异常值回退默认）"""
    try:
        days = int(SysConfig.get_value(AUTO_DAYS_KEY, str(default)) or default)
    except (TypeError, ValueError):
        days = default
    return max(1, min(days, 7))


def _auto_login_remaining():
    """剩余免验证秒数；0 表示无有效令牌（已过期的顺手清除）"""
    try:
        until = int(SysConfig.get_value(AUTO_LOGIN_KEY, "0") or 0)
    except (TypeError, ValueError):
        until = 0
    remain = until - int(time.time())
    if remain > 0:
        return remain
    if until:                # 令牌已过期：清除，下次登录按新设置重新签发
        set_setting(AUTO_LOGIN_KEY, "")
    return 0


def _grant_auto_login(checked: bool, days: int):
    """登录验证成功时调用：勾选自动登录 → 写入截止时间戳；未勾选 → 清除"""
    if checked:
        set_setting(AUTO_LOGIN_KEY,
                    str(int(time.time()) + max(1, days) * 86400),
                    "自动登录免验证截止时间戳")
    else:
        set_setting(AUTO_LOGIN_KEY, "")




def main(page: ft.Page):
    init_db()

    # 尽早启动托盘，确保登录页也能最小化到托盘，避免关闭后无图标可恢复
    # 网页版（浏览器）无托盘概念，跳过；两者可同时运行，互不影响
    def _show_from_tray():
        page.window.visible = True
        page.update()
    if not _is_web(page):
        setup_tray(page, _show_from_tray)

    # 注册窗口关闭事件：有托盘时隐藏到托盘，无托盘时退出程序
    # Flet 1.x：必须开启 prevent_close 拦截原生关闭，再由 window.on_event 处理
    # 网页版无原生窗口，关闭拦截交给浏览器标签页，不注册
    if not _is_web(page):
        page.window.prevent_close = True
        page.window.on_event = lambda e: on_window_event(page, e)

    try:
        page.locale = ft.Locale("zh", "CN")
    except Exception:
        pass
    page.title = f"安检设备维保业务管理系统 {APP_VERSION}"
    # 窗口图标（标题栏、任务栏、Alt+Tab）
    try:
        if os.path.exists(LOGO_PNG):
            page.window.icon = LOGO_PNG
    except Exception:
        pass
    try:
        page.window.width = 1280
        page.window.height = 820
        # 同步居中：1.x 的 center() 是协程且会挂起，用 alignment 更稳
        page.window.alignment = ft.Alignment.CENTER
    except Exception:
        pass
    page.padding = 0

    state = {"authed": False, "views": {}, "reminder": None, "nav": None,
             "content": None, "login": None}

    def apply_theme(mode: str):
        if mode == "dark":
            page.theme_mode = ft.ThemeMode.DARK
        elif mode == "light":
            page.theme_mode = ft.ThemeMode.LIGHT
        else:
            page.theme_mode = ft.ThemeMode.SYSTEM
        page.update()

    apply_theme(SysConfig.get_value("app.theme", "system"))

    # ---------- 提醒 ----------
    def on_alert(title, content):
        # 提示音仅在桌面端播放；网页版跑在服务器上，响的也是服务器的喇叭
        if not _is_web(page):
            _beep()
        dlg = ft.AlertDialog(modal=True, title=ft.Row([
            ft.Icon(ft.Icons.NOTIFICATIONS_ACTIVE, color=ft.Colors.ORANGE_400),
            ft.Text(title)]),
            content=ft.Container(ft.Text(content), width=360),
            actions=[ft.FilledButton("知道了", on_click=lambda e: page.pop_dialog())])
        page.show_dialog(dlg)

    def start_services():
        if state["reminder"] is None:
            state["reminder"] = ReminderService(page, on_alert)
        if backup.auto_backup_due():
            threading.Thread(target=backup.do_backup, daemon=True).start()

    # ---------- 视图构建 ----------
    def build_view(name):
        if name == "todo":
            return todo_center.build(page, navigate)
        if name == "contracts":
            return contracts.build(page)
        if name == "customers":
            return customers.build(page)
        if name == "equipment":
            return equipment.build(page)
        if name == "org":
            # 人员（档案/调派）+ 组织（办事处/区域）四个标签页，人员档案置首位
            transfer_tab = personnel.transfer_view(page)
            return make_tabs([
                ("人员档案", ft.Container(
                    personnel.personnel_view(page,
                                             transfer_refresh=transfer_tab.refresh),
                    expand=True)),
                ("办事处", ft.Container(offices.office_view(page), expand=True)),
                ("区域", ft.Container(offices.region_view(page), expand=True)),
                ("调派记录", ft.Container(transfer_tab, expand=True)),
            ])
        if name == "anomalies":
            return anomalies.build(page)
        if name == "tasks":
            return tasks.build(page)
        if name == "reimbursement":
            return reimbursement.build(page)
        if name == "logistics":
            return logistics.build(page)
        if name == "settings":
            return settings_ui.build(page, apply_theme)
        if name == "logs":
            return logs_view()
        return ft.Text("")

    def logs_view():
        picker_export = ft.FilePicker()
        page.services.append(picker_export)

        _COL_WEIGHTS = [1.2, 0.9, 0.9, 2.5, 1.0]
        _COL_LABELS = ["时间", "模块", "动作", "内容", "操作人"]
        _COL_SPACING = 14
        table = ft.DataTable(columns=[], column_spacing=_COL_SPACING)
        table.expand = True
        col_w = {}

        def _rebuild_columns():
            nonlocal col_w
            avail = avail_width(page)
            spacing_total = _COL_SPACING * (len(_COL_LABELS) - 1)
            budget = max(160, avail - spacing_total - 24)
            total_w = sum(_COL_WEIGHTS)
            min_w = 48
            base = [max(min_w, budget * w / total_w) for w in _COL_WEIGHTS]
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
                    width=col_w.get(i, 100),
                    clip_behavior=ft.ClipBehavior.HARD_EDGE)))
            table.columns = cols

        def cell(ctrl, idx):
            w = col_w.get(idx, 100)
            return ft.DataCell(ft.Container(ctrl, width=w, height=32))

        def load():
            table.rows.clear()
            for log in OperationLog.select().order_by(OperationLog.id.desc()).limit(300):
                table.rows.append(ft.DataRow(cells=[
                    cell(ft.Text(f"{log.created_at:%Y-%m-%d %H:%M:%S}", size=12), 0),
                    cell(ft.Text(log.module, size=12), 1),
                    cell(ft.Text(log.action, size=12), 2),
                    cell(ft.Text(log.detail or "", size=12,
                                 no_wrap=True, max_lines=1,
                                 overflow=ft.TextOverflow.ELLIPSIS,
                                 tooltip=log.detail or ""), 3),
                    cell(ft.Text(log.operator, size=12), 4),
                ]))

        async def do_export(e):
            result = await picker_export.save_file("xlsx",
                file_name=f"操作日志_{datetime.datetime.now():%Y%m%d_%H%M%S}.xlsx")
            if not result:
                return
            try:
                headers = ["时间", "模块", "动作", "内容", "操作人"]
                rows = []
                for log in OperationLog.select().order_by(OperationLog.id.desc()).limit(300):
                    rows.append([
                        f"{log.created_at:%Y-%m-%d %H:%M:%S}",
                        log.module,
                        log.action,
                        log.detail or "",
                        log.operator,
                    ])
                print(f"[EXPORT] path={result}, headers={headers}, rows={len(rows)}")
                export_excel(result, headers, rows)
                size = os.path.getsize(result)
                snack(page, f"已导出 {len(rows)} 条日志（{size} 字节）")
            except Exception as ex:
                print(f"[EXPORT] error={ex}")
                snack(page, f"导出失败：{ex}")

        _rebuild_columns()
        load()

        # 窗口大小变化时重算列宽并刷新
        _orig_resize = getattr(page, "on_resize", None)
        def _on_resize(e=None):
            try:
                if callable(_orig_resize):
                    _orig_resize(e)
            except Exception:
                pass
            try:
                _rebuild_columns()
                load()
                table.update()
            except Exception:
                pass
        page.on_resize = _on_resize

        return ft.Column([
            ft.Row([
                ft.Text("操作日志（最近300条）", size=16, weight=ft.FontWeight.BOLD),
                ft.OutlinedButton("导出Excel", icon=ft.Icons.DOWNLOAD, on_click=do_export),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Container(
                # 表格区独立垂直滚动（滚动只挂一层，挂 Row 上会变成横向滚动）
                ft.Column([table], expand=True, spacing=0,
                          scroll=ft.ScrollMode.AUTO),
                expand=True, border=ft.Border.all(0.5, ft.Colors.GREY_300),
                border_radius=6, padding=8),
        ], expand=True, spacing=10)

    def navigate(name, payload=None):
        try:
            _navigate_inner(name)
            if payload:
                view = state["views"].get(name)
                if view is not None and hasattr(view, "focus"):
                    view.focus(payload)
        except Exception:
            import traceback
            from app.paths import DATA_DIR
            log_path = os.path.join(DATA_DIR, "ui_errors.log")
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(f"\n===== {datetime.datetime.now()} navigate({name}) =====\n")
                traceback.print_exc(file=f)
            snack(page, "页面打开出错，详情见 data/ui_errors.log")

    def _navigate_inner(name):
        cached = name in state["views"]
        if not cached:
            state["views"][name] = build_view(name)
        view = state["views"][name]
        state["content"].content = view
        state["nav"].selected_index = [k for k, _t, _i in NAV_ITEMS].index(name)
        page.update()
        # 非首次进入该页面时，先重置搜索与状态，避免残留上次的查询条件
        if cached and hasattr(view, "reset"):
            try:
                view.reset()
            except Exception:
                pass
        # 挂载后再刷新数据
        if hasattr(view, "refresh"):
            try:
                view.refresh()
            except Exception:
                pass

    # ---------- 全局搜索 ----------
    def do_search(e):
        results = search_svc.global_search(e.control.value)
        rows = []
        for group, items in results.items():
            rows.append(ft.Text(group, weight=ft.FontWeight.BOLD,
                                color=ft.Colors.INDIGO_400))
            rows += [ft.Text("　" + x, size=13) for x in items[:10]]
        dlg = ft.AlertDialog(title=ft.Text("全局搜索"),
                             content=ft.Container(
                                 ft.Column(rows or [ft.Text("无匹配结果",
                                                            color=ft.Colors.GREY_500)],
                                           scroll=ft.ScrollMode.AUTO),
                                 width=520, height=380),
                             actions=[ft.TextButton("关闭",
                                                    on_click=lambda ev: page.pop_dialog())])
        page.show_dialog(dlg)

    search_box = ft.TextField(
        hint_text="全局搜索：合同/客户/设备/人员/异常/任务/报销/物流",
        width=340, dense=True, prefix_icon=ft.Icons.SEARCH,
        on_submit=do_search)

    # ---------- 主界面 ----------
    def show_main():
        state["nav"] = ft.NavigationRail(
            selected_index=0,
            destinations=[ft.NavigationRailDestination(
                icon=icon, selected_icon=icon, label=label)
                for _k, label, icon in NAV_ITEMS],
            on_change=lambda e: navigate(
                NAV_ITEMS[e.control.selected_index][0]),
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=90, leading=ft.Icon(ft.Icons.SECURITY, size=28),
        )
        state["content"] = ft.Container(expand=True, padding=16,
                                        content=build_view("todo"))
        page.controls.clear()
        page.controls.append(
            ft.Row([
                state["nav"],
                ft.VerticalDivider(width=1),
                state["content"],
            ], expand=True, spacing=0))
        page.update()
        start_services()

    # ---------- 登录（6 位 2FA 动态验证码）----------
    otp_fields: list = []

    def _make_otp_field(index: int, autofocus: bool = False):
        async def on_change(e):
            val = (e.control.value or "")[:1]  # 只保留 1 位，避免粘贴多字符
            if val and not val.isdigit():
                e.control.value = ""
                page.update()
                return
            e.control.value = val
            if val and index < 5:
                await otp_fields[index + 1].focus()
            elif index == 5 and val:
                # 第 6 位输入完，自动验证登录
                await do_login(None)
            page.update()
        tf = ft.TextField(
            width=56, height=56,
            text_align=ft.TextAlign.CENTER,
            autofocus=autofocus,
            on_change=on_change,
            border=ft.InputBorder.NONE,
            content_padding=0,
            text_size=22,
        )
        otp_fields.append(tf)
        return ft.Container(
            content=tf,
            alignment=ft.Alignment(0, 0),
            border_radius=10,
            border=ft.Border(
                left=ft.BorderSide(1.5, ft.Colors.OUTLINE),
                right=ft.BorderSide(1.5, ft.Colors.OUTLINE),
                top=ft.BorderSide(1.5, ft.Colors.OUTLINE),
                bottom=ft.BorderSide(1.5, ft.Colors.OUTLINE),
            ),
            bgcolor=ft.Colors.SURFACE,
        )

    otp_row = ft.Row(
        [_make_otp_field(i, autofocus=(i == 0)) for i in range(6)],
        alignment=ft.MainAxisAlignment.CENTER, spacing=12)

    async def do_login(e):
        code = "".join((f.value or "") for f in otp_fields)
        if len(code) != 6 or not code.isdigit():
            login_err.value = "请输入完整的 6 位动态验证码"
            login_err.visible = True
            page.update()
            return
        encrypted_secret = SysConfig.get_value("app.login_secret", "")
        ok = False
        if encrypted_secret:
            # 先解密，再验证 TOTP
            secret = decrypt_secret(encrypted_secret)
            ok = verify_totp(secret, code)
        else:
            # 旧数据库兼容：验证密码哈希
            ok = hash_password(code) == SysConfig.get_value("app.login_password", "")
        if ok:
            state["authed"] = True
            # 勾选自动登录 → 按通用设置的有效期签发免验证令牌
            _grant_auto_login(auto_sw.value, _auto_days)
            show_main()
        else:
            login_err.value = "动态验证码错误，请重试"
            login_err.visible = True
            for f in otp_fields:
                f.value = ""
            await otp_fields[0].focus()
            page.update()

    login_err = ft.Text("", color=ft.Colors.RED_400, visible=False)
    # 登录页 Logo（优先项目根目录 logo_login.png；文件缺失时盾牌图标兜底）
    logo_login = os.path.join(_ROOT_DIR, "logo.png")
    if os.path.exists(logo_login):
        login_logo = ft.Image(src=logo_login, width=96, height=96,
                              fit=ft.BoxFit.CONTAIN)
    else:
        login_logo = ft.Icon(ft.Icons.SECURITY, size=64,
                             color=ft.Colors.INDIGO_400)

    # 自动登录开关：勾选并验证成功后，有效期内启动软件免验证
    _auto_days = _auto_login_days()
    auto_sw = ft.Switch(value=True)
    auto_tip = ft.Text(f"自动登录：验证成功后 {_auto_days} 天内免验证",
                       size=11.5, color=ft.Colors.GREY_600)

    login_view = ft.Container(
        content=ft.Column([
            login_logo,
            ft.Text(f"安检设备维保业务管理系统 {APP_VERSION} ", size=22, weight=ft.FontWeight.BOLD),
            ft.Text("请输入验证码", size=14, color=ft.Colors.GREY_600),
            otp_row,
            login_err,
            ft.Row([auto_sw, auto_tip], spacing=8,
                   alignment=ft.MainAxisAlignment.CENTER),
            ft.FilledButton("登 录", width=300, on_click=do_login),
        ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
           alignment=ft.MainAxisAlignment.CENTER, tight=True, spacing=14),
        alignment=ft.Alignment.CENTER, expand=True)

    def show_login():
        page.controls.clear()
        page.controls.append(login_view)
        page.update()

    # 启动时自动登录：令牌未过期直接进主界面；已过期清除令牌并回到登录页
    if _auto_login_remaining() > 0:
        state["authed"] = True
        show_main()
    else:
        show_login()


# ---------- 托盘常驻（可选，pystray 未安装或失败时忽略） ----------
_tray_icon_ref = None  # 防止被 GC


# ---------- 托盘图标扩展：pystray 原生窗口类未开启 CS_DBLCLKS，收不到双击消息 ----------
# 子类化 Windows 后端：窗口类样式加 CS_DBLCLKS(0x0008) 并处理 WM_LBUTTONDBLCLK，
# 否则 Windows 不会向托盘窗口发送双击消息
try:
    from pystray import _win32 as _pystray_win32

    class _DoubleClickTrayIcon(_pystray_win32.Icon):
        """Windows 托盘图标：在 pystray 基础上支持「双击图标显示窗口」。

        构造参数与 pystray.Icon 相同，另支持关键字参数 double_click=回调。
        """

        def __init__(self, *args, **kwargs):
            self._double_click_cb = kwargs.pop("double_click", None)
            super().__init__(*args, **kwargs)

        def _register_class(self):
            # 与 pystray 原实现相同，仅把窗口类样式改为 CS_DBLCLKS(0x0008)，
            # 否则系统不发送 WM_LBUTTONDBLCLK 双击消息
            import ctypes
            from pystray._util import win32
            return win32.RegisterClassEx(win32.WNDCLASSEX(
                cbSize=ctypes.sizeof(win32.WNDCLASSEX),
                style=0x0008,  # CS_DBLCLKS
                lpfnWndProc=_pystray_win32._dispatcher,
                cbClsExtra=0,
                cbWndExtra=0,
                hInstance=win32.GetModuleHandle(None),
                hIcon=None,
                hCursor=None,
                hbrBackground=win32.COLOR_WINDOW + 1,
                lpszMenuName=None,
                lpszClassName='%s%dSystemTrayIcon' % (self.name, id(self)),
                hIconSm=None))

        def _on_notify(self, wparam, lparam):
            if lparam == 0x0203:  # WM_LBUTTONDBLCLK：双击托盘图标
                try:
                    if self._double_click_cb is not None:
                        self._double_click_cb()
                except Exception:
                    pass
            else:
                super()._on_notify(wparam, lparam)
except Exception:
    _DoubleClickTrayIcon = None


# ---------- 窗口操作辅助（在 Flet 事件循环线程中执行，保证线程安全） ----------
async def _hide_window(page):
    """隐藏窗口到托盘"""
    page.window.visible = False
    page.window.minimized = True
    page.update()


async def _restore_window(page):
    """恢复显示窗口"""
    page.window.visible = True
    page.window.minimized = False
    page.update()


async def _toggle_window(page):
    """切换窗口显示/隐藏"""
    try:
        currently_visible = bool(page.window.visible)
    except Exception:
        currently_visible = True
    if currently_visible:
        page.window.visible = False
        page.window.minimized = True
    else:
        page.window.visible = True
        page.window.minimized = False
    page.update()


async def _graceful_exit(page):
    """优雅关闭：通知 Flutter 客户端销毁窗口，再退出进程。

    直接 os._exit(0) 只会杀掉 Python 进程，Flet 客户端窗口会残留
    "Working..."界面；先 destroy 让客户端自己关闭窗口才能彻底退出。
    """
    try:
        await page.window.destroy()
    except Exception:
        pass
    finally:
        # 等待 destroy 指令送达客户端后再退出，避免 Flutter 窗口残留
        await asyncio.sleep(0.3)
        os._exit(0)


def setup_tray(page, show_window):
    global _tray_icon_ref
    if SysConfig.get_value("app.tray", "1") != "1":
        return
    try:
        import threading
        from PIL import Image
        import pystray

        # 使用与窗口一致的 ICO 图标
        ico_path = os.path.join(os.path.dirname(__file__), "..", "logo.ico")
        ico_path = os.path.abspath(ico_path)
        if os.path.exists(ico_path):
            img = Image.open(ico_path)
            # pystray 需要单帧图像，取最大尺寸帧
            if hasattr(img, 'n_frames') and img.n_frames > 1:
                frames = []
                for i in range(img.n_frames):
                    img.seek(i)
                    frames.append(img.copy())
                img = max(frames, key=lambda im: im.width * im.height)
        else:
            # 兜底：简易图标
            from PIL import ImageDraw
            img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
            d = ImageDraw.Draw(img)
            d.ellipse([8, 8, 56, 56], fill=(63, 81, 177, 255))
            d.polygon([(32, 16), (48, 36), (32, 48), (16, 36)], fill=(255, 255, 255, 255))

        def on_show(icon, item):
            # 切换显示/隐藏窗口（run_task 保证在事件循环线程中执行）
            try:
                page.run_task(_toggle_window, page)
            except Exception:
                pass

        def on_quit(icon, item):
            global _tray_icon_ref
            _tray_icon_ref = None
            try:
                icon.stop()
            except Exception:
                pass
            # 优雅关闭：让 Flutter 客户端窗口真正关闭，而不是残留 "Working..."
            try:
                page.run_task(_graceful_exit, page)
            except Exception:
                pass
            # 兜底：延迟强杀进程，确保即使 destroy 失败程序也一定退出
            time.sleep(1.0)
            os._exit(0)

        def on_double_click(*args):
            # 双击托盘图标：显示窗口（run_task 保证在 Flet 事件循环线程执行）
            try:
                page.run_task(_restore_window, page)
            except Exception:
                pass

        menu = pystray.Menu(
            pystray.MenuItem("显示/隐藏窗口", on_show, default=True),
            pystray.MenuItem("退出软件", on_quit))
        if _DoubleClickTrayIcon is not None:
            icon = _DoubleClickTrayIcon(
                "vms", img, "安检维保业务管理系统", menu,
                double_click=on_double_click)
        else:
            icon = pystray.Icon("vms", img, "安检维保业务管理系统", menu)
        _tray_icon_ref = icon
        threading.Thread(target=icon.run, daemon=True).start()
    except Exception:
        pass


def on_window_event(page, e):
    # Flet 1.x：e.type 为 WindowEventType.CLOSE 表示用户点击了窗口关闭按钮
    evt_type = getattr(e, "type", e)
    type_str = str(getattr(evt_type, "value", evt_type) or "").lower()
    if type_str == "close":
        # 从系统设置判断是否启用托盘：启用则隐藏窗口到托盘，未启用则退出程序
        tray_enabled = SysConfig.get_value("app.tray", "1") == "1"
        if tray_enabled:
            try:
                page.run_task(_hide_window, page)
            except Exception:
                os._exit(0)
        else:
            try:
                page.run_task(_graceful_exit, page)
            except Exception:
                os._exit(0)

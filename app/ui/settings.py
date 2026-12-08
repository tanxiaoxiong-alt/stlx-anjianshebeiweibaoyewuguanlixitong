"""软件设置视图：简洁紧凑布局，内容合理分布，不留大片空白"""
import datetime
import os

import flet as ft
import pyotp

from app.models import CustomFieldDef, OperationLog, SysConfig
from app.paths import BACKUP_DIR_DEFAULT
from app.services import backup
from app.services.helpers import (APP_VERSION, current_totp, decrypt_secret,
                                  encrypt_secret, gen_random_totp_secret,
                                  gen_totp_qr, verify_totp, log_op, set_setting)
from app.ui.crud import crud_view
from app.ui.widgets import Field, confirm, snack, style_field
from app.utils.autostart import set_autostart


def _msg(page, msg: str):
    confirm(page, msg, lambda e: None)


# ---------- 颜色 ----------
PRIMARY = ft.Colors.INDIGO_400
MUTED = ft.Colors.GREY_600
BG = ft.Colors.with_opacity(0.04, ft.Colors.GREY_500)
BORDER = ft.Colors.with_opacity(0.16, ft.Colors.GREY_500)


def _tf(value="", *, hint="", password=False, reveal=False, number=False,
        max_length=None, expand=False, width=None, height=None):
    f = style_field(ft.TextField(
        value=value, hint_text=hint or None,
        password=password, can_reveal_password=reveal,
        keyboard_type=ft.KeyboardType.NUMBER if number else None,
        max_length=max_length, width=width, expand=expand))
    if height is not None:
        f.height = height      # 不传则用全场统一高度（widgets.FIELD_HEIGHT=40）
    return f


def _dd(value, options, on_select=None, expand=False, width=None):
    return style_field(ft.Dropdown(
        value=value, options=options, on_select=on_select, dense=True,
        width=width, expand=expand))


def _field(label, control, expand_control=False, width=None):
    """上方标签 + 输入控件，控件可自适应宽度"""
    cell = ft.Column([
        ft.Text(label, size=12, color=MUTED, weight=ft.FontWeight.W_500),
        ft.Container(control, padding=ft.Padding.only(bottom=6)),
    ], spacing=4, tight=True)
    return ft.Container(cell, expand=expand_control)


def _switch_tile(title, desc, sw):
    """开关设置项：左侧标题+说明，右侧开关"""
    sw.label = None
    return ft.Container(
        content=ft.Row([
            ft.Container(width=4, height=28, border_radius=2,
                         bgcolor=ft.Colors.with_opacity(0.7, PRIMARY)),
            ft.Column([
                ft.Text(title, size=14, weight=ft.FontWeight.W_500),
                ft.Text(desc, size=11.5, color=MUTED, max_lines=None),
            ], spacing=2, tight=True),
            sw,
        ], spacing=12, vertical_alignment=ft.CrossAxisAlignment.CENTER,
           alignment=ft.MainAxisAlignment.START),
        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        border_radius=10,
        bgcolor=BG,
        border=ft.Border.all(1, BORDER))



def _btn(text, on_click, icon=None, primary=True):
    cls = ft.FilledButton if primary else ft.OutlinedButton
    return cls(text, icon=icon, on_click=on_click, height=40)


def _actions(*buttons, align="end"):
    return ft.Row(list(buttons), spacing=10, wrap=True,
                  alignment=ft.MainAxisAlignment.END if align == "end"
                  else ft.MainAxisAlignment.CENTER)


def build(page: ft.Page, apply_theme):
    # ================= 通用设置 =================
    # 网页版（浏览器）没有托盘和开机自启概念，两项仅桌面版可用
    _web = bool(getattr(page, "web", False))

    def _autostart_change(e):
        if _web:  # 双保险：即使绕过禁用态也不写注册表
            snack(page, "网页版不支持开机自启", error=True)
            return
        set_setting("app.autostart", "1" if e.control.value else "0")
        set_autostart(e.control.value)
        log_op("settings", "update", detail="开机启动切换")
        _msg(page, "已保存")

    autostart_sw = ft.Switch(
        value=SysConfig.get_value("app.autostart", "0") == "1",
        disabled=_web,
        tooltip="网页版不支持开机自启" if _web else None,
        on_change=_autostart_change)
    tray_sw = ft.Switch(
        value=SysConfig.get_value("app.tray", "1") == "1",
        disabled=_web,
        tooltip="网页版不支持托盘常驻" if _web else None,
        on_change=lambda e: (
            set_setting("app.tray", "1" if e.control.value else "0"),
            _msg(page, "已保存，重启软件后生效")))
    theme = _dd(SysConfig.get_value("app.theme", "system"),
                [ft.dropdown.Option(key="light", text="浅色"),
                 ft.dropdown.Option(key="dark", text="深色"),
                 ft.dropdown.Option(key="system", text="跟随系统")],
                on_select=lambda e: (
                    set_setting("app.theme", e.control.value),
                    apply_theme(e.control.value),
                    _msg(page, "主题已切换")),
                width=260)
    page_size = _dd(SysConfig.get_value("list.page_size", "50"),
                    [ft.dropdown.Option(key="5", text="5 条"),
                     ft.dropdown.Option(key="10", text="10 条"),
                     ft.dropdown.Option(key="20", text="20 条"),
                     ft.dropdown.Option(key="50", text="50 条"),
                     ft.dropdown.Option(key="100", text="100 条"),
                     ft.dropdown.Option(key="200", text="200 条")],
                    on_select=lambda e: (
                        set_setting("list.page_size", e.control.value),
                        log_op("settings", "update", detail="列表每页条数"),
                        _msg(page, "列表每页显示条数已设置（重新打开列表生效）")),
                    width=260)
    auto_login_days = _dd(SysConfig.get_value("app.auto_login_days", "1"),
                          [ft.dropdown.Option(key="1", text="1 天"),
                           ft.dropdown.Option(key="3", text="3 天"),
                           ft.dropdown.Option(key="5", text="5 天"),
                           ft.dropdown.Option(key="7", text="7 天")],
                          on_select=lambda e: (
                              set_setting("app.auto_login_days",
                                          e.control.value),
                              log_op("settings", "update",
                                     detail="自动登录有效期"),
                              _msg(page, "自动登录有效期已设置（下次登录生效）")),
                          width=200)
    # 每本印刷数量：印刷厂费用新增时 结尾编号 = 开始编号 + 定做数量 × 每本数量 - 1
    pages_per_book = _tf(SysConfig.get_value("app.print_pages_per_book", "30"),
                         hint="印刷每本的数量", number=True, width=150)

    def save_pages_per_book(e=None):
        try:
            v = int((pages_per_book.value or "").strip())
        except (TypeError, ValueError):
            v = 30
        if v <= 0:
            v = 30
        pages_per_book.value = str(v)
        set_setting("app.print_pages_per_book", str(v))
        log_op("settings", "update", detail="每本印刷数量")
        _msg(page, "每本印刷数量已保存（新建印刷厂记录时生效）")

    pages_per_book.on_submit = save_pages_per_book
    pages_per_book.on_blur = save_pages_per_book
    pages_per_book_tip = ft.Text(
        "印刷每本的数量：印刷厂费用新增时，结尾编号 = 开始编号 + 定做数量 × 每本数量 - 1",
        size=11.5, color=MUTED, max_lines=None)

    # ---------- 操作日志清理 ----------
    log_count_txt = ft.Text(str(OperationLog.select().count()), size=20,
                            weight=ft.FontWeight.BOLD)

    def _refresh_log_count():
        log_count_txt.value = str(OperationLog.select().count())
        log_count_txt.update()

    log_days = _dd("30",
                   [ft.dropdown.Option(key="7", text="保留最近 7 天"),
                    ft.dropdown.Option(key="30", text="保留最近 30 天"),
                    ft.dropdown.Option(key="90", text="保留最近 90 天"),
                    ft.dropdown.Option(key="0", text="清空全部日志")],
                   width=200)

    def do_clean_logs(e):
        days = int(log_days.value or "30")
        if days > 0:
            cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
            n_del = (OperationLog.select()
                     .where(OperationLog.created_at < cutoff).count())
            scope = f"{days} 天前"
        else:
            n_del = OperationLog.select().count()
            scope = "全部"
        if not n_del:
            _msg(page, "没有需要清理的日志")
            return
        confirm(page, f"确定删除{scope}的操作日志吗？共 {n_del} 条，删除后不可恢复。",
                lambda e: _do_clean_confirm(days))

    def _do_clean_confirm(days):
        if days > 0:
            cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
            n = (OperationLog.delete()
                 .where(OperationLog.created_at < cutoff).execute())
        else:
            n = OperationLog.delete().execute()
        log_op("settings", "delete",
               detail=f"清理操作日志 {n} 条（保留 {days or '全部'} 天）")
        _refresh_log_count()
        _msg(page, f"已清理 {n} 条操作日志")

    log_clean_tile = ft.Container(
        content=ft.Row([
            ft.Container(width=4, height=28, border_radius=2,
                         bgcolor=ft.Colors.with_opacity(0.7, PRIMARY)),
            ft.Column([
                ft.Text("操作日志清理", size=14, weight=ft.FontWeight.W_500),
                ft.Text("只清理历史记录，不影响任何业务数据", size=11.5,
                        color=MUTED, max_lines=None),
            ], spacing=2, tight=True),
            ft.Container(expand=True),
            ft.Text("当前共", size=12, color=MUTED),
            log_count_txt,
            ft.Text("条", size=12, color=MUTED),
            log_days,
            _btn("清理", do_clean_logs, icon=ft.Icons.DELETE_SWEEP),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding.symmetric(horizontal=16, vertical=10),
        border_radius=10,
        bgcolor=BG,
        border=ft.Border.all(1, BORDER))

    auto_login_tip = ft.Text(
        "登录页勾选“自动登录”并通过验证后，在设定天数内启动软件免输入验证码",
        size=11.5, color=MUTED, max_lines=None)

    general_body = ft.Column([
        _switch_tile("开机自动启动", "随 Windows 启动并最小化到托盘", autostart_sw),
        _switch_tile("托盘常驻", "关闭窗口时最小化到托盘，不退出程序", tray_sw),
        _field("主题风格", theme),
        _field("自动登录有效期", auto_login_days),
        auto_login_tip,
        _field("每本印刷数量", pages_per_book),
        pages_per_book_tip,
        _field("列表每页显示条数", page_size),
        log_clean_tile,
    ], spacing=14)

    # ================= Authenticator 动态密钥 =================
    _stored_secret = SysConfig.get_value("app.login_secret", "")
    _raw_secret = decrypt_secret(_stored_secret)
    if _stored_secret and _stored_secret == _raw_secret:
        SysConfig.set_value("app.login_secret", encrypt_secret(_raw_secret))
        log_op("settings", "migrate_secret", detail="登录密钥明文转加密存储")
    verify_code = _tf(hint="6 位动态验证码", number=True,
                      max_length=6,height=55, width=150)
    verify_err = ft.Text("", color=ft.Colors.RED_400, size=12, visible=False)
    new_secret = _tf(hint="输入新的 Authenticator 密钥（基础32编码）")
    new_code = _tf(hint="新 6 位动态验证码", number=True,
                   max_length=6,height=55, width=150)
    new_err = ft.Text("", color=ft.Colors.RED_400, size=12, visible=False)

    qr_container = ft.Container(
        width=180, height=180,
        alignment=ft.Alignment(0, 0),
        border_radius=12,
        border=ft.Border.all(1, ft.Colors.OUTLINE_VARIANT),
        bgcolor=ft.Colors.SURFACE,
    )

    def _set_otp_err(err, msg):
        err.value = msg
        err.visible = bool(msg)
        page.update()

    def _update_qr_display():
        display_secret = (new_secret.value or "").strip().upper().replace(" ", "")
        if not display_secret:
            qr_container.content = ft.Column([
                ft.Icon(ft.Icons.QR_CODE, size=48,
                        color=ft.Colors.GREY_400),
                ft.Text("尚未生成新密钥", size=12, color=MUTED),
            ], horizontal_alignment=ft.CrossAxisAlignment.CENTER,
               spacing=6)
        else:
            qr_container.content = ft.Image(
                src=gen_totp_qr(display_secret), width=180, height=180,
                fit=ft.BoxFit.CONTAIN)

    _update_qr_display()

    def gen_random_secret(e=None):
        new_secret.value = gen_random_totp_secret()
        _update_qr_display()
        page.update()

    def refresh_qr(e=None):
        _update_qr_display()
        page.update()

    def do_verify_current(e):
        """验证当前密钥，通过后解锁修改界面"""
        if not _raw_secret:
            return
        code = (verify_code.value or "").strip()
        if len(code) != 6 or not code.isdigit():
            _set_otp_err(verify_err, "请输入 6 位动态验证码")
            return
        if not verify_totp(_raw_secret, code):
            _set_otp_err(verify_err, "动态验证码错误，请重新输入")
            return
        verify_code.value = ""
        _set_otp_err(verify_err, "")
        _render_security(editing=True)
        page.update()

    def lock_again(e=None):
        """重新锁定，放弃本次修改"""
        new_secret.value = ""
        new_code.value = ""
        _set_otp_err(new_err, "")
        _update_qr_display()
        _render_security(editing=False)
        page.update()

    def save_new_secret(e):
        nonlocal _raw_secret
        target = (new_secret.value or "").strip().upper().replace(" ", "")
        if not target:
            _set_otp_err(new_err, "请点击“随机生成密钥”或手动输入新密钥")
            return
        try:
            pyotp.TOTP(target).now()
        except Exception:
            _set_otp_err(new_err, "密钥格式不正确，请输入有效的基础32编码密钥")
            return
        code = (new_code.value or "").strip()
        if len(code) != 6 or not code.isdigit():
            _set_otp_err(new_err, "请输入新密钥在 App 中的 6 位动态验证码")
            return
        if not verify_totp(target, code):
            _set_otp_err(new_err, "请用 App 扫描新二维码，再输入新密钥当前的动态码")
            return
        SysConfig.set_value("app.login_secret", encrypt_secret(target))
        log_op("settings", "bind_authenticator",
               detail="重新绑定 Authenticator 动态密钥（加密存储）")
        _raw_secret = target
        new_secret.value = ""
        new_code.value = ""
        _set_otp_err(new_err, "")
        _update_qr_display()
        _render_security(editing=False)
        _msg(page, "新密钥已保存，修改已重新锁定")

    def _render_security(editing: bool):
        """已绑定但未验证=验证视图；已验证/未绑定=编辑视图"""
        if _raw_secret and not editing:
            content = ft.Column([
                ft.Text("修改密钥前需要验证身份：",  color=MUTED),
                _field("", verify_code, expand_control=True),
                verify_err,
                _actions(_btn("验证并解锁修改", do_verify_current,
                              icon=ft.Icons.LOCK_OPEN)),
            ], spacing=14)
        else:
            hint = ("已通过验证，请生成或输入新密钥并保存"
                    if _raw_secret else
                    "尚未绑定密钥，请生成新密钥，用 App 扫码后输入动态码保存")
            btns = [_btn("保存新密钥", save_new_secret, icon=ft.Icons.LOCK)]
            if _raw_secret:
                btns.append(_btn("重新锁定", lock_again, icon=ft.Icons.LOCK,
                                 primary=False))
            content = ft.Column([
                ft.Text(hint, size=12, color=MUTED),
                _field("新密钥", new_secret, expand_control=True),
                ft.Row([ft.Container(width=40), qr_container],
                       alignment=ft.MainAxisAlignment.START),
                ft.Row([
                    _btn("随机生成密钥", gen_random_secret, icon=ft.Icons.KEY,
                         primary=False),
                    _btn("重新生成二维码", refresh_qr, icon=ft.Icons.REFRESH,
                         primary=False),
                ], alignment=ft.MainAxisAlignment.START, spacing=10),
                _field("新密钥动态码", new_code, expand_control=True),
                new_err,
                _actions(*btns),
            ], spacing=14)
        security_panel.content = content

    security_panel = ft.Container(expand=True)
    _render_security(editing=False)

    # ================= 待办与提醒 =================
    threshold = _tf(SysConfig.get_value("todo.threshold_days", "3"),
                    hint="到期前多少天进入待办", number=True, width=150)
    advance = _tf(SysConfig.get_value("node.default_advance", "3"),
                  hint="新建履约节点的默认提醒天数", number=True, width=150)
    alarm_sw = ft.Switch(value=SysConfig.get_value("alarm.enabled", "1") == "1")

    def save_todo(e):
        set_setting("todo.threshold_days", threshold.value or "3")
        set_setting("node.default_advance", advance.value or "3")
        set_setting("alarm.enabled", "1" if alarm_sw.value else "0")
        log_op("settings", "update", detail="待办与提醒设置")
        _msg(page, "待办与提醒设置已保存")

    todo_body = ft.Column([
        ft.Row([
            _field("合同待办阈值（天）", threshold),
            _field("默认提前提醒天数", advance),
        ], spacing=20),
        _switch_tile("闹铃提醒总开关", "关闭后所有到期提醒不再弹窗或响铃", alarm_sw),
        _actions(_btn("保存设置", save_todo, icon=ft.Icons.CHECK_CIRCLE)),
    ], spacing=16)

    def _info_row(label, value):
        return ft.Row([
            ft.Text(label, size=12.5, color=MUTED, width=100),
            ft.Text(value, size=13),
        ], spacing=10)

    # ================= 关于软件 =================
    about_body = ft.Column([
        _info_row("软件版本", f"安检设备维保业务管理系统 {APP_VERSION}"),
        _info_row("当前时间", f"{datetime.datetime.now():%Y-%m-%d %H:%M}"),
        _info_row("技术栈", "Python + Flet + Peewee + SQLite"),
        _info_row("开发者", "谭枭雄"),
    ], spacing=14)

    # ================= 自定义字段 =================
    custom_fields_body = crud_view(
        page, model=CustomFieldDef, title="自定义字段", module="custom_fields",
        fields=[
            Field("module", "所属模块", ftype="choice", required=True,
                  no_default=True,
                  options=[["equipment", "设备台账"],
                           ["customer", "客户单位"],
                           ["station", "车站"],
                           ["contract", "合同管理"],
                           ["anomaly", "异常记录"],
                           ["task", "任务管理"],
                           ["personnel", "人员档案"],
                           ["region", "区域"],
                           ["office", "办事处"],
                           ["printing_expense", "打印费用"],
                           ["print_factory_expense", "印刷厂费用"],
                           ["other_expense", "其他费用"],
                           ["logistics", "物流快递"],
                           ["transfer", "调派记录"]],
                  column=True, form=True),
            Field("field_key", "字段键名", ftype="text", column=True, form=True),
            Field("field_label", "字段标签", ftype="text", column=True, form=True),
            Field("field_type", "字段类型", ftype="choice",
                  options=[["text", "单行文本"], ["number", "数字"],
                           ["date", "日期"], ["choice", "下拉选择"],
                           ["switch", "开关"]],
                  column=True, form=True),
            Field("options", "选项(JSON)", ftype="text", column=False, form=True),
            Field("required", "必填", ftype="switch", column=True, form=True),
            Field("show_in_list", "列表显示", ftype="switch", column=True, form=True),
            Field("sort_order", "排序", ftype="number", column=True, form=True),
            Field("remark", "备注", ftype="text", column=False, form=True),
        ],
        custom_fields=False,
        form_width=900,
    )

    # ================= WebDAV 自动备份 =================
    webdav_addr = _tf(SysConfig.get_value("webdav.addr", ""),
                      hint="例如 https://dav.example.com/remote.php/dav/files/user/")
    webdav_user = _tf(SysConfig.get_value("webdav.user", ""), width=200)
    webdav_pwd = _tf(SysConfig.get_value("webdav.pwd", ""),
                     password=True, reveal=True, width=200)
    webdav_folder = _tf(SysConfig.get_value("webdav.folder", "/备份"),
                        hint="远程端保存路径")
    webdav_cycle = _dd(SysConfig.get_value("webdav.cycle", "daily"),
                       [ft.dropdown.Option(key="daily", text="每日"),
                        ft.dropdown.Option(key="weekly", text="每周"),
                        ft.dropdown.Option(key="monthly", text="每月")],
                       width=180)
    backup_pwd = _tf(SysConfig.get_value("app.db_password", ""),
                     hint="留空则不加密备份文件", password=True, reveal=True,
                     )
    webdav_enabled = ft.Switch(
        value=SysConfig.get_value("webdav.enabled", "0") == "1")

    def save_webdav(e):
        set_setting("webdav.addr", webdav_addr.value or "")
        set_setting("webdav.user", webdav_user.value or "")
        set_setting("webdav.pwd", webdav_pwd.value or "")
        set_setting("webdav.folder", webdav_folder.value or "")
        set_setting("webdav.cycle", webdav_cycle.value or "daily")
        set_setting("webdav.enabled", "1" if webdav_enabled.value else "0")
        set_setting("app.db_password", backup_pwd.value or "")
        log_op("settings", "update", detail="WebDAV 设置")
        _msg(page, "WebDAV 设置已保存")

    def test_webdav(e):
        if not webdav_addr.value or not webdav_user.value:
            _msg(page, "请先填写地址和帐号")
            return
        try:
            msg = backup.webdav_test(webdav_addr.value, webdav_user.value,
                                     webdav_pwd.value)
            _msg(page, msg)
        except Exception as ex:
            _msg(page, f"连接失败：{ex}")

    def do_webdav_backup(e):
        if not webdav_addr.value or not webdav_user.value:
            _msg(page, "请先填写 WebDAV 地址和帐号")
            return
        try:
            local_path = backup.do_backup()
            remote_name = os.path.basename(local_path)
            backup.webdav_upload(local_path, webdav_addr.value, webdav_user.value,
                                 webdav_pwd.value, webdav_folder.value, remote_name)
            SysConfig.set_value("webdav.last_upload",
                                datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
            log_op("settings", "webdav_upload", detail=f"手动上传 {remote_name}")
            _msg(page, f"已备份并上传到 WebDAV：{remote_name}")
        except Exception as ex:
            _msg(page, f"备份上传失败：{ex}")
            return
        try:
            refresh_webdav_list()
        except Exception:
            pass

    webdav_list_col = ft.Column([], spacing=6, scroll=ft.ScrollMode.AUTO)

    def refresh_webdav_list(e=None, silent=False):
        items = []
        if not (webdav_addr.value or "").strip() or \
                not (webdav_user.value or "").strip():
            names = []
            if not silent:
                _msg(page, "请先填写 WebDAV 地址和帐号")
        else:
            try:
                names = backup.webdav_list(
                    webdav_addr.value or "", webdav_user.value or "",
                    webdav_pwd.value or "", webdav_folder.value or "/备份")
                # 列表只保留备份压缩包（.zip），隐藏 .exe/.gitignore 等无关文件
                names = [n for n in names if n.lower().endswith(".zip")]
            except Exception as ex:
                names = []
                if not silent:
                    _msg(page, f"获取远程列表失败：{ex}")
        if names:
            for n in names:
                items.append(ft.Row([
                    ft.Icon(ft.Icons.CLOUD_DOWNLOAD, size=16, color=PRIMARY),
                    ft.Text(n, size=12, expand=True),
                    ft.TextButton("下载恢复",
                                  on_click=lambda e, fn=n: do_webdav_restore(fn)),
                ], spacing=8))
        else:
            items = [ft.Text("暂无远程备份文件", size=12, color=MUTED)]
        webdav_list_col.controls = items
        try:
            webdav_list_container.update()
        except (AssertionError, RuntimeError):
            pass

    def do_webdav_restore(remote_name: str):
        def _do_restore(e):
            try:
                local_zip = os.path.join(BACKUP_DIR_DEFAULT, f"restore_{remote_name}")
                os.makedirs(BACKUP_DIR_DEFAULT, exist_ok=True)
                backup.webdav_download(webdav_addr.value, webdav_user.value,
                                       webdav_pwd.value, webdav_folder.value,
                                       remote_name, local_zip)
                backup.restore_backup_from_path(local_zip)
                _msg(page, f"已从 WebDAV 恢复：{remote_name}")
                page.pop_dialog()
            except Exception as ex:
                _msg(page, f"恢复失败：{ex}")
        confirm(page, f"确定从 WebDAV 下载并恢复备份「{remote_name}」？"
                      f"当前数据将被覆盖（重启软件后生效）。", _do_restore)

    webdav_list_container = ft.Container(
        content=ft.Column([
            ft.Row([
                ft.Text("远程备份列表", size=13, weight=ft.FontWeight.W_500),
                ft.IconButton(ft.Icons.REFRESH, icon_size=18, tooltip="刷新列表",
                              on_click=refresh_webdav_list),
            ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN),
            ft.Container(webdav_list_col, height=150, expand=True),
        ], spacing=6, tight=True),
        padding=12, border_radius=10,
        bgcolor=BG,
        border=ft.Border.all(1, BORDER),
        expand=True)

    webdav_body = ft.Column([
        _field("WebDAV 地址", webdav_addr, expand_control=True),
        ft.Row([
            _field("帐号", webdav_user),
            _field("密码", webdav_pwd),
        ], spacing=16),
        ft.Row([
            _field("保存文件夹", webdav_folder, expand_control=True),

        ], spacing=16),
        ft.Row([
         _field("自动上传周期", webdav_cycle),
        ], spacing=16),
        ft.Row([
        _field("备份加密密码", backup_pwd, expand_control=True),
        ], spacing=16),
        _switch_tile("启用自动上传", "按设定周期自动备份并上传到 WebDAV 远程文件夹",
                     webdav_enabled),
        _actions(
            _btn("保存设置", save_webdav, icon=ft.Icons.CHECK_CIRCLE),
            _btn("立即备份上传", do_webdav_backup, icon=ft.Icons.CLOUD_UPLOAD,
                 primary=False),
            _btn("测试连接", test_webdav, icon=ft.Icons.CHECK_CIRCLE,
                 primary=False)),
        webdav_list_container,
    ], spacing=16)

    # ================= 页面组装 =================
    header = ft.Container(
        content=ft.Row([
            ft.Column([
                ft.Text("系统设置", size=24, weight=ft.FontWeight.BOLD),
                ft.Text("管理应用运行偏好、账号安全与自动备份", size=13, color=MUTED),
            ], spacing=4, tight=True),
            ft.Container(
                content=ft.Text(APP_VERSION, size=12, color=PRIMARY),
                padding=ft.Padding.symmetric(horizontal=14, vertical=7),
                border_radius=20,
                bgcolor=ft.Colors.with_opacity(0.1, PRIMARY)),
        ], alignment=ft.MainAxisAlignment.SPACE_BETWEEN,
           vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding.symmetric(horizontal=0, vertical=8))

    tab_pages = [
        ("通用设置", ft.Icons.SETTINGS, general_body),
        ("登录密码", ft.Icons.LOCK, security_panel),
        ("待办与提醒", ft.Icons.NOTIFICATIONS_ACTIVE, todo_body),
        ("WebDAV 自动备份", ft.Icons.CLOUD, webdav_body),
        ("自定义字段", ft.Icons.TUNE, custom_fields_body),
        ("关于软件", ft.Icons.INFO, about_body),
    ]

    tab_bar = ft.TabBar(
        tabs=[
            ft.Tab(label=lbl, icon=ic)
            for lbl, ic, _ in tab_pages
        ],
    )

    # 每个标签页内容撑满可用宽度，不再固定宽度居中
    tab_views = ft.TabBarView(
        expand=True,
        controls=[
            ft.Container(
                content=body,
                padding=20,
                expand=True,
            )
            for _, _, body in tab_pages
        ],
    )

    tabs = ft.Tabs(
        selected_index=0,
        animation_duration=300,
        length=len(tab_pages),
        content=ft.Column([
            tab_bar,
            tab_views,
        ], expand=True, spacing=0),
        expand=True,
    )

    view = ft.Column([header, tabs], spacing=16,
                     scroll=ft.ScrollMode.AUTO, expand=True)

    def _refresh_settings(e=None):
        cf_refresh = getattr(custom_fields_body, "refresh", None)
        if callable(cf_refresh):
            try:
                cf_refresh()
            except Exception:
                pass
        refresh_webdav_list(silent=True)

    view.refresh = _refresh_settings
    refresh_webdav_list(silent=True)
    return view

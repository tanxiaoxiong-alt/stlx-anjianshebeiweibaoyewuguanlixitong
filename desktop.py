"""桌面模式启动：内置 FastAPI 服务 + 系统 WebView 窗口 + 系统托盘。

依赖：pip install pywebview pystray pillow
打包：build.bat（PyInstaller 按 build.spec 生成 dist\\安检维保业务管理系统.exe）

单实例：
    启动时先抢占本目录专属的控制端口。抢不到说明同一份程序已经在运行，
    就把 "SHOW" 发给它、让它把窗口显示出来并置前，当前进程直接退出，
    不会再开第二个窗口，也不会重复启动后端服务。

其他行为：
    - 关闭窗口 → 收进托盘，服务继续运行
    - 托盘菜单：显示主窗口 / 在浏览器中打开 / 打开数据目录 / 退出

注意：PyInstaller 无控制台（console=False）打包后 sys.stdout / sys.stderr
为 None，uvicorn 初始化日志时会抛 AttributeError，且异常发生在后台线程里
看不到任何提示。这里统一把输出重定向到 logs/desktop.log，并在服务起不来
时弹窗告知，避免"双击没反应"。
"""
import os
import socket
import sys
import threading
import time
import traceback

PORT = 8600
APP_TITLE = "安检维保业务管理系统"
# 单实例控制端口：按程序所在目录派生，不同目录的副本互不干扰
CTRL_PORT_BASE = 8611


def _base_dir() -> str:
    """数据/日志根目录：打包后为 exe 所在目录，源码运行时为项目根"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _res_dir() -> str:
    """打包进 exe 的只读资源目录（PyInstaller 的 _internal / _MEIPASS）"""
    return getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))


def _icon_path() -> str:
    for name in ("logo.ico", "logo.png"):
        path = os.path.join(_res_dir(), name)
        if os.path.exists(path):
            return path
    return ""


def _ctrl_port() -> int:
    """按数据目录生成稳定的控制端口（同目录 = 同一实例）"""
    import zlib
    key = os.path.normcase(os.path.abspath(_base_dir())).encode("utf-8")
    return CTRL_PORT_BASE + (zlib.crc32(key) % 80)


def _ensure_streams() -> str:
    """把 None 的标准流重定向到日志文件，返回日志路径"""
    log_dir = os.path.join(_base_dir(), "logs")
    try:
        os.makedirs(log_dir, exist_ok=True)
        path = os.path.join(log_dir, "desktop.log")
        log = open(path, "a", encoding="utf-8", buffering=1)
    except OSError:
        return ""
    if sys.stdout is None:
        sys.stdout = log
    if sys.stderr is None:
        sys.stderr = log
    return path


def _fatal(message: str) -> None:
    """启动失败时用系统弹窗提示（无控制台时唯一的可见反馈）"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(0, message, APP_TITLE, 0x10)
    except Exception:
        pass


def _enable_context_menu():
    """让文本框支持右键菜单（全选/复制/剪切/粘贴）。

    pywebview 的 Edge 后端把右键菜单和浏览器快捷键都绑定在 debug 上，
    非 debug 模式下文本框无法右键、也无法用快捷键复制粘贴。这里在
    WebView2 初始化后单独打开这两个开关，不开启 debug（避免弹出 DevTools）。
    """
    try:
        import webview.platforms.edgechromium as edge
        original = edge.EdgeChrome.on_webview_ready

        def patched(self, sender, args):
            result = original(self, sender, args)
            try:
                settings = sender.CoreWebView2.Settings
                settings.AreDefaultContextMenusEnabled = True
                settings.AreBrowserAcceleratorKeysEnabled = True
            except Exception:
                pass
            return result

        edge.EdgeChrome.on_webview_ready = patched
    except Exception:
        traceback.print_exc()


def _port_open() -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def _serve() -> None:
    try:
        import uvicorn
        # 直接传应用对象：uvicorn 的字符串导入在 PyInstaller 冻结环境下
        # 依赖 importlib，容易报 ModuleNotFoundError: No module named 'server'；
        # 这里用静态 import，打包时能被分析到。
        from server.main import app as fastapi_app
        uvicorn.run(fastapi_app, host="127.0.0.1", port=PORT,
                    log_level="info", access_log=False)
    except Exception:
        traceback.print_exc()


# ---------- 单实例 ----------
_MUTEX_HANDLE = None


def _mutex_running() -> bool:
    """命名互斥体判断是否已有实例（Windows 上最可靠，不依赖端口）"""
    global _MUTEX_HANDLE
    if not sys.platform.startswith("win"):
        return False
    try:
        import ctypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        name = f"Local\\VMS_Desktop_{_ctrl_port()}"
        handle = kernel32.CreateMutexW(None, False, name)
        if ctypes.get_last_error() == 183:      # ERROR_ALREADY_EXISTS
            if handle:
                kernel32.CloseHandle(handle)
            return True
        _MUTEX_HANDLE = handle                  # 进程存活期间一直持有
        return False
    except Exception:
        traceback.print_exc()
        return False


def _send_show(port: int, retries: int = 12) -> bool:
    """请求已有实例把窗口显示到最前。

    只以「连接 + 发送成功」为准，不等对端确认：已有实例可能刚启动、
    监听还没就绪，所以带短暂重试；发出去就算完成，发出后函数立即返回。
    """
    for _ in range(retries):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
                c.sendall(b"SHOW")
            print("已有实例在运行，已请求它显示窗口", flush=True)
            return True
        except OSError:
            time.sleep(0.3)
    print("检测到已有实例，但无法与其通信", flush=True)
    return False


def _claim_instance():
    """抢占单实例锁。

    返回监听 socket 表示本进程是唯一实例；返回 None 表示已有实例在运行，
    并已通知它把窗口显示到最前。
    """
    port = _ctrl_port()

    if _mutex_running():
        _send_show(port)
        return None

    srv = socket.socket()
    # Windows 的 SO_REUSEADDR 允许多个进程绑同一端口，这里必须用独占模式
    if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    else:
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        srv.bind(("127.0.0.1", port))
        srv.listen(5)
        return srv
    except OSError:
        srv.close()
        _send_show(port)
        return None


def _bring_to_front(window) -> None:
    """显示窗口并置前（托盘被隐藏时也能恢复）"""
    try:
        window.show()
    except Exception:
        traceback.print_exc()
    try:
        window.restore()
    except Exception:
        pass
    # on_top 开关一次会把窗口带到所有窗口之上，再取消置顶
    try:
        window.on_top = True
        window.on_top = False
    except Exception:
        pass
    # pywebview 的显示操作不一定抢得到焦点，再用 Win32 兜一层
    try:
        import ctypes
        user32 = ctypes.windll.user32
        hwnd = user32.FindWindowW(None, APP_TITLE)
        if hwnd:
            user32.ShowWindow(hwnd, 9)          # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def _watch_control(srv, window) -> None:
    """接收其它实例的唤起请求"""
    while True:
        try:
            conn, _ = srv.accept()
        except socket.timeout:
            continue
        except OSError:
            return
        try:
            with conn:
                conn.settimeout(0.5)
                msg = conn.recv(32)
                if msg.strip().upper() == b"SHOW":
                    print("收到唤起请求，显示主窗口", flush=True)
                    _bring_to_front(window)
                    try:
                        conn.sendall(b"OK")
                    except OSError:
                        pass
        except OSError:
            pass


# ---------- 系统托盘 ----------
def _open_path(path: str) -> None:
    """用系统默认方式打开路径（文件或文件夹）"""
    if not path or not os.path.exists(path):
        return
    if sys.platform.startswith("win"):
        os.startfile(path)                      # noqa: S606
    elif sys.platform == "darwin":
        os.system(f'open "{path}"')
    else:
        os.system(f'xdg-open "{path}"')


def _create_tray(window):
    """创建并启动托盘图标，失败返回 None（不影响主窗口使用）"""
    try:
        import pystray
        from PIL import Image

        icon_file = _icon_path()
        image = (Image.open(icon_file) if icon_file
                 else Image.new("RGBA", (64, 64), (30, 90, 160, 255)))

        def show_window(icon=None, item=None):
            _bring_to_front(window)

        def open_browser(icon=None, item=None):
            import webbrowser
            webbrowser.open(f"http://127.0.0.1:{PORT}")

        def open_data_dir(icon=None, item=None):
            path = os.path.join(_base_dir(), "data")
            try:
                os.makedirs(path, exist_ok=True)
            except OSError:
                pass
            _open_path(path)

        def quit_app(icon=None, item=None):
            # 菜单回调跑在 pystray 的消息线程上：
            #   icon.stop() 会去 join 这个线程 -> 自己等自己，死锁，退不掉；
            #   window.destroy() 需要跨线程操作 WinForms，也可能卡住。
            # 所以这里不做任何清理，直接结束整个进程（SQLite 已逐条提交，不丢数据，
            # 托盘图标会随进程消失被系统回收）。
            print("托盘退出，结束进程", flush=True)
            try:
                sys.stdout.flush()
            except Exception:
                pass
            os._exit(0)

        menu = pystray.Menu(
            pystray.MenuItem("显示主窗口", show_window, default=True),
            pystray.MenuItem("在浏览器中打开", open_browser),
            pystray.MenuItem("打开数据目录", open_data_dir),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出", quit_app),
        )
        icon = pystray.Icon("vms", image, APP_TITLE, menu)
        # icon.run() 会阻塞并建立消息循环，放后台线程；主线程留给 webview
        threading.Thread(target=icon.run, daemon=True, name="vms-tray").start()
        print("托盘已启动", flush=True)
        return icon
    except Exception:
        traceback.print_exc()
        print("托盘启动失败，关闭窗口将直接退出", flush=True)
        return None


def main() -> None:
    log_path = _ensure_streams()

    # 单实例检测要在最前面：第二个实例只负责唤起已有窗口，然后立刻退出
    ctrl = _claim_instance()
    if ctrl is None:
        return

    print(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')} 启动桌面版 ===", flush=True)

    # 同目录的第二个实例已在 _claim_instance() 阶段被拦下（它只负责唤起旧窗口）。
    # 走到这里若 8600 已被占用，说明是「另一个目录里的程序」在跑。此时绝不能
    # 静默复用它——那样新 exe 会连到旧版本的后端/前端，看起来就是"打包没更新"。
    if _port_open():
        ctrl.close()
        _fatal("检测到另一个程序实例正在运行（占用 127.0.0.1:%d）。\n\n"
               "这通常是旧版本的程序还开在系统托盘里。\n"
               "请先在托盘图标上右键退出它，再启动当前程序。\n\n"
               "（若需要同时运行多份，请把它们放在不同目录——但每个目录只应启动一个。）"
               % PORT)
        return

    threading.Thread(target=_serve, daemon=True, name="vms-server").start()
    for _ in range(150):          # 最多等 30 秒
        if _port_open():
            break
        time.sleep(0.2)

    if not _port_open():
        ctrl.close()
        _fatal("内置服务启动失败：127.0.0.1:%d 未监听。\n\n"
               "日志：%s\n\n"
               "常见原因：\n"
               "1. 端口被占用（先关掉其它实例）\n"
               "2. 依赖缺失（pip install -r requirements.txt）"
               % (PORT, log_path or "（无法写入日志）"))
        return

    try:
        import webview
    except Exception as ex:            # noqa: BLE001
        ctrl.close()
        _fatal(f"缺少 pywebview，无法创建桌面窗口：{ex}\n"
               "请执行：pip install pywebview")
        return

    _enable_context_menu()
    window = webview.create_window(APP_TITLE,
                                   f"http://127.0.0.1:{PORT}",
                                   width=1480, height=920,
                                   min_size=(1200, 760))

    # 窗口就绪后开始接收其它实例的唤起请求
    threading.Thread(target=_watch_control, args=(ctrl, window),
                     daemon=True, name="vms-ctrl").start()

    tray = _create_tray(window)
    if tray is not None:
        def on_closing():
            """点击窗口关闭按钮 → 收进托盘，不退出服务"""
            window.hide()
            return False               # 取消默认关闭行为

        window.events.closing += on_closing

    try:
        webview.start()
    finally:
        try:
            ctrl.close()
        except OSError:
            pass


if __name__ == "__main__":
    main()

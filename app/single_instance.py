"""单实例守卫：禁止重复打开软件。

检测到程序已在运行时，把已有窗口恢复到前台显示，然后退出当前进程，
不启动第二个实例。

实现方式：Windows 命名互斥体（Mutex）判重 + EnumWindows 找窗口恢复置顶。
互斥体与窗口操作都是进程级的，无需 IPC 通道。
"""
import ctypes
import ctypes.wintypes as _wt
import sys
import time

# 互斥体名称（全局唯一即可，与 EXE/源码运行方式无关，两者互相排斥）
MUTEX_NAME = "安检维保业务管理系统_SingleInstance_v1"
# 窗口标题前缀：与 main.py 中 page.title 一致（标题含版本号，按前缀匹配）
TITLE_PREFIX = "安检维保业务管理系统"

ERROR_ALREADY_EXISTS = 183   # GetLastError(): 同名互斥体已存在
SW_RESTORE = 9               # ShowWindow: 恢复最小化前的状态
SW_SHOW = 5                  # ShowWindow: 显示（处理隐藏到托盘的情况）
MB_ICONINFORMATION = 0x40

_mutex_handle = None         # 持有引用，防止被 GC；进程退出时系统自动释放


def _find_windows_by_title_prefix(prefix: str) -> list:
    """枚举所有顶层窗口，返回标题以 prefix 开头的 hwnd 列表。

    刻意不过滤可见性：隐藏到托盘（page.window.visible=False）的窗口
    也要能找回，否则重复启动时无法把它恢复出来。
    """
    user32 = ctypes.windll.user32
    EnumWindowsProc = ctypes.WINFUNCTYPE(_wt.BOOL, _wt.HWND, _wt.LPARAM)
    found = []

    @EnumWindowsProc
    def _cb(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if buf.value.startswith(prefix):
            found.append(hwnd)
        return True

    user32.EnumWindows(_cb, 0)
    return found


def _activate_window(hwnd: int) -> None:
    """恢复并置顶窗口：先 RESTORE 解决最小化，再 SHOW 解决隐藏到托盘。"""
    user32 = ctypes.windll.user32
    user32.ShowWindow(hwnd, SW_RESTORE)
    user32.ShowWindow(hwnd, SW_SHOW)
    try:
        user32.SetForegroundWindow(hwnd)
    except Exception:
        # 系统可能限制跨进程置顶（前台锁），此时窗口至少已恢复显示
        pass


def _wait_and_activate() -> bool:
    """找已有窗口并激活；刚启动的实例标题可能还没建好，短轮询等待。

    找到并激活返回 True；找不到返回 False（调用方给用户提示）。
    """
    for _ in range(10):                      # 最多等 3 秒
        hwnds = _find_windows_by_title_prefix(TITLE_PREFIX)
        if hwnds:
            _activate_window(hwnds[0])
            return True
        time.sleep(0.3)
    return False


def ensure_single_instance() -> None:
    """单实例检测入口。

    - 首个实例：创建命名互斥体并返回（句柄保存在模块级变量）。
    - 已有实例：激活其窗口（找到则恢复到前台；找不到则弹提示），
      然后 sys.exit(0) 退出当前进程，不重复运行。
    - 非 Windows 平台：直接放行。
    """
    global _mutex_handle
    if sys.platform != "win32":
        return

    kernel32 = ctypes.windll.kernel32
    _mutex_handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
    if kernel32.GetLastError() != ERROR_ALREADY_EXISTS:
        return                          # 首个实例，正常放行

    if _wait_and_activate():
        # 已有窗口已恢复到前台，静默退出（不弹窗打扰）
        sys.exit(0)

    # 极端情况：互斥体被占用但找不到窗口（如首个实例刚拉起、标题未建）
    ctypes.windll.user32.MessageBoxW(
        None,
        "程序已经在运行中。\n请从任务栏或系统托盘图标（双击托盘图标可显示窗口）找到它。",
        "安检维保业务管理系统", MB_ICONINFORMATION)
    sys.exit(0)
"""网页版入口：浏览器/手机访问（与 Win 桌面版并存，共用同一套代码与数据）

用法：
    python run_web.py                      # 默认 0.0.0.0:8550，局域网可访问
    set VMS_WEB_PORT=9000 && python run_web.py   # 自定义端口
    set VMS_APP_ROOT=C:\\...\\dist\\安检维保业务管理系统 && python run_web.py
                                            # 与打包后的 exe 共用同一份数据

与桌面版（run.py）的区别：
    - 无单实例 Mutex（网页服务允许多会话；端口被占用会明确报错）
    - 无托盘/开机自启/窗口关闭拦截（见 app/main.py 的 _is_web 守卫）
    - 数据库启用 WAL + busy_timeout，桌面版同时运行不会锁库
"""
import os
import socket
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app.main import main


def _lan_ip() -> str:
    """取本机局域网 IP（用于给同事展示访问地址）"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    import flet as ft

    host = os.environ.get("VMS_WEB_HOST", "0.0.0.0")
    port = int(os.environ.get("VMS_WEB_PORT", "8550"))
    lan = _lan_ip()
    root = __import__("app.paths", fromlist=["app_root"]).app_root()
    print("=" * 52)
    print("  安检维保业务管理系统 · 网页版")
    print(f"  本机访问 : http://127.0.0.1:{port}")
    print(f"  局域网访问: http://{lan}:{port}")
    print(f"  数据目录 : {os.path.join(root, 'data')}")
    print("  停止服务 : 关闭本窗口 或 Ctrl+C")
    print("=" * 52)
    # 默认 0.0.0.0 监听所有网卡（局域网/公网均可达），lan 仅用于打印提示地址
    ft.run(main, view=ft.AppView.WEB_BROWSER, host=lan, port=port)
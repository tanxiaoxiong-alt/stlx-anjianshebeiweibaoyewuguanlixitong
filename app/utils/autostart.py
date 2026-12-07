"""Windows 开机自启动（注册表 HKCU Run 键）"""
import sys

KEY_NAME = "SecurityMaintenanceVMS"


def set_autostart(enabled: bool):
    try:
        import winreg
    except ImportError:
        return False
    target = f'"{sys.executable}"'
    if getattr(sys, "frozen", False):
        target = f'"{sys.executable}"'
    try:
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Run",
            0, winreg.KEY_SET_VALUE)
        if enabled:
            if getattr(sys, "frozen", False):
                winreg.SetValueEx(key, KEY_NAME, 0, winreg.REG_SZ, target)
            else:
                import os
                runpy = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
                    os.path.abspath(__file__)))), "run.py")
                winreg.SetValueEx(key, KEY_NAME, 0, winreg.REG_SZ,
                                  f'"{sys.executable}" "{runpy}"')
        else:
            try:
                winreg.DeleteValue(key, KEY_NAME)
            except FileNotFoundError:
                pass
        winreg.CloseKey(key)
        return True
    except OSError:
        return False

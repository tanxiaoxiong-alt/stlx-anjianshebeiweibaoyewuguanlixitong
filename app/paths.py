"""数据库路径与初始化"""
import os
import sys

def app_root() -> str:
    if getattr(sys, "frozen", False):  # PyInstaller 打包后
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(app_root(), "data")
ATTACH_DIR = os.path.join(app_root(), "attachments")
BACKUP_DIR_DEFAULT = os.path.join(app_root(), "backups")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(ATTACH_DIR, exist_ok=True)

DB_PATH = os.path.join(DATA_DIR, "vms.db")

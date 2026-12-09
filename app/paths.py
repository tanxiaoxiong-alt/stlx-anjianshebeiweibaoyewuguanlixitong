"""数据库路径与初始化"""
import os
import sys


def app_root() -> str:
    # VMS_APP_ROOT：网页版可通过该环境变量把数据根指向别的目录
    # （典型场景：网页服务与打包后的 exe 共用 dist 目录下的 data/attachments）
    env_root = os.environ.get("VMS_APP_ROOT")
    if env_root:
        return os.path.abspath(env_root)
    if getattr(sys, "frozen", False):  # PyInstaller 打包后
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

DATA_DIR = os.path.join(app_root(), "data")
ATTACH_DIR = os.path.join(app_root(), "attachments")
BACKUP_DIR_DEFAULT = os.path.join(app_root(), "backups")

os.makedirs(DATA_DIR, exist_ok=True)
os.makedirs(ATTACH_DIR, exist_ok=True)

DB_PATH = os.path.join(DATA_DIR, "vms.db")

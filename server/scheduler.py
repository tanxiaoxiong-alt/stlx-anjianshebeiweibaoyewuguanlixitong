"""后台调度：WebDAV 周期自动备份上传（对应旧版定时上传）。"""
import datetime
import os
import threading
import time

from app.models import SysConfig
from app.services import backup
from app.services.helpers import log_op


def _get(key: str, default: str = "") -> str:
    return SysConfig.get_value(key, default)


def _due(cycle: str, last: str) -> bool:
    if not last:
        return True
    try:
        last_dt = datetime.datetime.strptime(last, "%Y-%m-%d %H:%M")
    except ValueError:
        return True
    now = datetime.datetime.now()
    if cycle == "weekly":
        return (now - last_dt).days >= 7
    if cycle == "monthly":
        return (now.year, now.month) != (last_dt.year, last_dt.month)
    return last_dt.date() < now.date()


def _run_once():
    if _get("webdav.enabled", "0") != "1":
        return
    addr = _get("webdav.addr")
    user = _get("webdav.user")
    if not addr or not user:
        return
    last = _get("webdav.last_auto", "")
    if not _due(_get("webdav.cycle", "daily"), last):
        return
    path = backup.do_backup()
    backup.webdav_upload(path, addr, user, _get("webdav.pwd"),
                         _get("webdav.folder", "/备份"),
                         os.path.basename(path))
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    SysConfig.set_value("webdav.last_auto", stamp)
    log_op("settings", "webdav_auto", detail=f"自动备份上传成功（{stamp}）")


def _loop():
    # 启动后稍等，避免与初始化/登录抢 IO
    time.sleep(90)
    while True:
        try:
            _run_once()
        except Exception as ex:  # 网络/凭证问题不应终止调度
            try:
                log_op("settings", "webdav_auto_fail", detail=str(ex)[:200])
            except Exception:
                pass
        time.sleep(1800)


def start():
    threading.Thread(target=_loop, daemon=True, name="vms-webdav").start()

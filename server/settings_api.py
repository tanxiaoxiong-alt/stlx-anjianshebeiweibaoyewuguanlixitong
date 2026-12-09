"""系统设置接口：通用设置、登录密钥、待办提醒、WebDAV 备份、日志清理、关于。"""
import base64
import datetime
import os

import pyotp
from fastapi import APIRouter, Body, Depends, HTTPException

from app.models import OperationLog, SysConfig
from app.paths import BACKUP_DIR_DEFAULT
from app.services import backup
from app.services.helpers import (APP_VERSION, decrypt_secret, encrypt_secret,
                                  gen_random_totp_secret, gen_totp_qr, log_op,
                                  set_setting, verify_totp)
from server.common import db_session

router = APIRouter(prefix="/api/settings", dependencies=[Depends(db_session)])

WEBDAV_KEYS = ("webdav.addr", "webdav.user", "webdav.pwd", "webdav.folder",
               "webdav.cycle", "webdav.enabled", "app.db_password")


def _get(key: str, default: str = "") -> str:
    return SysConfig.get_value(key, default)


# ---------- 读取全部设置 ----------
@router.get("/all")
def all_settings():
    return {
        "general": {
            "autostart": _get("app.autostart", "0"),
            "tray": _get("app.tray", "1"),
            "theme": _get("app.theme", "system"),
            "auto_login_days": _get("app.auto_login_days", "1"),
            "print_pages_per_book": _get("app.print_pages_per_book", "30"),
            "page_size": _get("list.page_size", "50"),
            "log_count": OperationLog.select().count(),
        },
        "todo": {
            "threshold_days": _get("todo.threshold_days", "3"),
            "advance_days": _get("node.default_advance", "3"),
            "alarm": _get("alarm.enabled", "1"),
        },
        "security": {
            "bound": bool(_get("app.login_secret", "")),
        },
        "webdav": {
            "addr": _get("webdav.addr", ""),
            "user": _get("webdav.user", ""),
            "pwd": _get("webdav.pwd", ""),
            "folder": _get("webdav.folder", "/备份"),
            "cycle": _get("webdav.cycle", "daily"),
            "enabled": _get("webdav.enabled", "0"),
            "db_password": _get("app.db_password", ""),
            "last_upload": _get("webdav.last_upload", ""),
        },
        "about": {
            "version": APP_VERSION,
            "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "stack": "Python + FastAPI + Vue3 + Element Plus + AG Grid + SQLite",
            "developer": "谭枭雄",
        },
    }


# ---------- 通用设置 ----------
@router.post("/general")
def save_general(payload: dict = Body(...)):
    mapping = {
        "autostart": "app.autostart",
        "tray": "app.tray",
        "theme": "app.theme",
        "auto_login_days": "app.auto_login_days",
        "print_pages_per_book": "app.print_pages_per_book",
        "page_size": "list.page_size",
    }
    note = ""
    for key, cfg_key in mapping.items():
        if key not in payload:
            continue
        value = payload[key]
        if key == "print_pages_per_book":
            try:
                value = max(1, int(value))
            except (TypeError, ValueError):
                value = 30
        set_setting(cfg_key, str(value))

    # 开机自启需要写系统注册表（仅桌面模式有意义）
    if "autostart" in payload:
        try:
            from app.utils.autostart import set_autostart
            set_autostart(str(payload["autostart"]) == "1")
        except Exception:
            note = "开机自启设置已保存，但当前环境不支持写入系统启动项"
    log_op("settings", "update", detail="通用设置更新")
    return {"ok": True, "note": note}


# ---------- 待办与提醒 ----------
@router.post("/todo")
def save_todo(payload: dict = Body(...)):
    for key, cfg_key in (("threshold_days", "todo.threshold_days"),
                         ("advance_days", "node.default_advance"),
                         ("alarm", "alarm.enabled")):
        if key in payload:
            set_setting(cfg_key, str(payload[key]))
    log_op("settings", "update", detail="待办与提醒设置")
    return {"ok": True}


# ---------- 登录密钥（Authenticator） ----------
@router.post("/security/verify")
def verify_current(payload: dict = Body(...)):
    stored = _get("app.login_secret", "")
    if not stored:
        return {"ok": True, "bound": False}
    code = str(payload.get("code") or "").strip()
    if len(code) != 6 or not code.isdigit():
        raise HTTPException(400, "请输入 6 位动态验证码")
    if not verify_totp(decrypt_secret(stored), code):
        raise HTTPException(400, "动态验证码错误，请重新输入")
    return {"ok": True}


@router.post("/security/generate")
def generate_secret():
    secret = gen_random_totp_secret()
    try:
        with open(gen_totp_qr(secret), "rb") as f:
            data = base64.b64encode(f.read()).decode("ascii")
        qr = f"data:image/png;base64,{data}"
    except Exception:
        qr = ""
    return {"secret": secret, "qr": qr}


@router.post("/security/save")
def save_secret(payload: dict = Body(...)):
    target = (payload.get("secret") or "").strip().upper().replace(" ", "")
    if not target:
        raise HTTPException(400, "请先生成或输入新密钥")
    try:
        pyotp.TOTP(target).now()
    except Exception:
        raise HTTPException(400, "密钥格式不正确，请输入有效的 base32 密钥")
    code = str(payload.get("code") or "").strip()
    if len(code) != 6 or not code.isdigit():
        raise HTTPException(400, "请输入新密钥的 6 位动态验证码")
    if not verify_totp(target, code):
        raise HTTPException(400, "验证码不匹配，请确认 App 已扫描新二维码")
    SysConfig.set_value("app.login_secret", encrypt_secret(target))
    log_op("settings", "bind_authenticator",
           detail="重新绑定 Authenticator 动态密钥（加密存储）")
    return {"ok": True}


# ---------- 操作日志清理 ----------
@router.post("/logs/clean")
def clean_logs(payload: dict = Body(...)):
    try:
        days = int(payload.get("days") or 0)
    except (TypeError, ValueError):
        days = 0
    if days > 0:
        cutoff = datetime.datetime.now() - datetime.timedelta(days=days)
        n = (OperationLog.delete()
             .where(OperationLog.created_at < cutoff).execute())
        scope = f"{days} 天前"
    else:
        n = OperationLog.delete().execute()
        scope = "全部"
    log_op("settings", "delete", detail=f"清理操作日志 {n} 条（{scope}）")
    return {"ok": True, "count": n,
            "message": f"已清理 {n} 条操作日志" if n else "没有需要清理的日志"}


# ---------- WebDAV 自动备份 ----------
@router.get("/webdav")
def webdav_info():
    cfg = all_settings()["webdav"]
    names, error = [], ""
    if cfg["addr"] and cfg["user"]:
        try:
            names = [n for n in backup.webdav_list(
                cfg["addr"], cfg["user"], cfg["pwd"], cfg["folder"])
                if str(n).lower().endswith(".zip")]
        except Exception as ex:
            error = str(ex)
    return {"config": cfg, "files": names, "error": error}


@router.post("/webdav")
def save_webdav(payload: dict = Body(...)):
    mapping = {"addr": "webdav.addr", "user": "webdav.user",
               "pwd": "webdav.pwd", "folder": "webdav.folder",
               "cycle": "webdav.cycle", "enabled": "webdav.enabled",
               "db_password": "app.db_password"}
    for key, cfg_key in mapping.items():
        if key in payload:
            set_setting(cfg_key, str(payload[key]))
    log_op("settings", "update", detail="WebDAV 设置")
    return {"ok": True}


@router.post("/webdav/test")
def test_webdav(payload: dict = Body(...)):
    addr = payload.get("addr") or ""
    user = payload.get("user") or ""
    if not addr or not user:
        raise HTTPException(400, "请先填写 WebDAV 地址和帐号")
    try:
        msg = backup.webdav_test(addr, user, payload.get("pwd") or "")
        return {"ok": True, "message": msg}
    except Exception as ex:
        raise HTTPException(400, f"连接失败：{ex}")


@router.post("/webdav/backup")
def webdav_backup(payload: dict = Body(...)):
    addr = payload.get("addr") or ""
    user = payload.get("user") or ""
    if not addr or not user:
        raise HTTPException(400, "请先填写 WebDAV 地址和帐号")
    try:
        local_path = backup.do_backup()
        remote_name = os.path.basename(local_path)
        backup.webdav_upload(local_path, addr, user, payload.get("pwd") or "",
                             payload.get("folder") or "/备份", remote_name)
        SysConfig.set_value("webdav.last_upload",
                            datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))
        log_op("settings", "webdav_upload", detail=f"手动上传 {remote_name}")
        return {"ok": True, "message": f"已备份并上传：{remote_name}",
                "name": remote_name}
    except Exception as ex:
        raise HTTPException(400, f"备份上传失败：{ex}")


@router.post("/webdav/restore")
def webdav_restore(payload: dict = Body(...)):
    name = payload.get("name") or ""
    if not name:
        raise HTTPException(400, "缺少远程备份文件名")
    try:
        os.makedirs(BACKUP_DIR_DEFAULT, exist_ok=True)
        local_zip = os.path.join(BACKUP_DIR_DEFAULT, f"restore_{name}")
        backup.webdav_download(payload.get("addr") or "",
                               payload.get("user") or "",
                               payload.get("pwd") or "",
                               payload.get("folder") or "/备份",
                               name, local_zip)
        backup.restore_backup_from_path(local_zip)
        log_op("settings", "webdav_restore", detail=f"从 WebDAV 恢复 {name}")
        return {"ok": True, "message": f"已从 WebDAV 恢复：{name}（请重启后生效）"}
    except Exception as ex:
        raise HTTPException(400, f"恢复失败：{ex}")

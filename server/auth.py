"""登录：6 位 TOTP 动态验证码（沿用原系统密钥），会话 cookie + 自动登录。"""
import os
import secrets
import time

from fastapi import APIRouter, Body, HTTPException, Request, Response

from app.models import SysConfig
from app.services.helpers import decrypt_secret, hash_password, set_setting, verify_totp

AUTO_LOGIN_KEY = "app.auto_login_until"
AUTO_DAYS_KEY = "app.auto_login_days"
COOKIE = "vms_token"
# 访客固定口令：永久有效、只读。管理员仍用动态验证码 / 登录密码。
GUEST_PASSWORD = "654321"
GUEST_MAX_AGE = 3650 * 86400          # 10 年，基本等同于"永久"登录
# token -> {"exp": 过期时间, "role": "admin" | "guest"}
SESSIONS: dict[str, dict] = {}


def _session(request: Request) -> dict | None:
    token = request.cookies.get(COOKIE, "")
    if not token:
        return None
    info = SESSIONS.get(token)
    if info and info.get("exp", 0) > time.time():
        return info
    return None


def current_role(request: Request) -> str:
    """已登录返回 admin / guest，未登录返回空串。"""
    if os.environ.get("VMS_NO_AUTH") == "1":
        return "admin"
    info = _session(request)
    if info:
        return info.get("role") or "admin"
    # 自动登录令牌（与 Flet 版共用同一配置）：视为管理员
    try:
        until = int(SysConfig.get_value(AUTO_LOGIN_KEY, "0") or 0)
    except ValueError:
        until = 0
    if until > time.time():
        return "admin"
    return ""


def is_guest(request: Request) -> bool:
    return current_role(request) == "guest"


def require_auth(request: Request):
    if os.environ.get("VMS_NO_AUTH") == "1":
        return
    if current_role(request):
        return
    raise HTTPException(401, "未登录")


def _auto_days(default: int = 1) -> int:
    try:
        return max(1, min(int(SysConfig.get_value(AUTO_DAYS_KEY, str(default))
                              or default), 7))
    except ValueError:
        return default


router = APIRouter(prefix="/api/auth")


@router.get("/me")
def me(request: Request):
    role = current_role(request)
    return {"authed": bool(role), "role": role or "",
            "readonly": role == "guest"}


@router.get("/theme")
def theme():
    """登录页未鉴权时也能取到主题与自动登录天数。"""
    return {
        "theme": SysConfig.get_value("app.theme", "system"),
        "auto_login_days": _auto_days(),
        "bound": bool(SysConfig.get_value("app.login_secret", "")),
    }


def _issue_session(response: Response, role: str, max_age: int) -> None:
    token = secrets.token_urlsafe(24)
    SESSIONS[token] = {"exp": time.time() + max_age, "role": role}
    if len(SESSIONS) > 200:   # 简单清理，避免长跑内存膨胀
        now = time.time()
        for k in [k for k, v in SESSIONS.items() if v.get("exp", 0) < now]:
            SESSIONS.pop(k, None)
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax",
                        max_age=max_age)


@router.post("/login")
def login(payload: dict = Body(...), response: Response = None):
    code = str(payload.get("code", "")).strip()
    if len(code) != 6 or not code.isdigit():
        raise HTTPException(400, "请输入完整的 6 位动态验证码")

    # 访客口令优先判定：永久有效、只读，且绝不写入自动登录配置，
    # 避免"访客登录一次后全机免验证（等价管理员）"。
    if code == GUEST_PASSWORD:
        _issue_session(response, "guest", GUEST_MAX_AGE)
        return {"ok": True, "role": "guest", "readonly": True}

    # 自动登录有效期内直接放行（与 Flet 版保持一致）
    try:
        until = int(SysConfig.get_value(AUTO_LOGIN_KEY, "0") or 0)
    except ValueError:
        until = 0
    if until <= time.time():
        encrypted = SysConfig.get_value("app.login_secret", "")
        ok = False
        if encrypted:
            ok = verify_totp(decrypt_secret(encrypted), code)
        else:
            ok = hash_password(code) == SysConfig.get_value(
                "app.login_password", hash_password("123456"))
        if not ok:
            raise HTTPException(401, "动态验证码错误，请重试" if encrypted
                                else "密码错误，请重试")

        days = max(1, min(int(payload.get("days") or _auto_days()), 7))
        if payload.get("remember", True):
            set_setting(AUTO_LOGIN_KEY, str(int(time.time()) + days * 86400))
        else:
            set_setting(AUTO_LOGIN_KEY, "")

    _issue_session(response, "admin", 7 * 86400)
    return {"ok": True, "role": "admin", "readonly": False}


@router.post("/logout")
def logout(request: Request, response: Response = None):
    token = request.cookies.get(COOKIE, "")
    info = SESSIONS.pop(token, None)
    # 只有管理员退出才清自动登录；访客退出不应影响管理员的免验证状态
    if not info or info.get("role") != "guest":
        set_setting(AUTO_LOGIN_KEY, "")
    response.delete_cookie(COOKIE)
    return {"ok": True}

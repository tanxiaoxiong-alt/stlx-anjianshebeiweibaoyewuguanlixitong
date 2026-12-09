"""FastAPI 应用入口：API + 前端静态资源托管。"""
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.models import init_db
from server import api, auth, business, features, scheduler, settings_api

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB_DIST = os.path.join(ROOT, "web", "dist")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    scheduler.start()
    yield


app = FastAPI(title="安检维保业务管理系统", lifespan=lifespan)


# 访客（只读）允许的写方法接口：查看附件用的是 POST（用本机程序打开/定位文件），
# 不产生数据变更，其余 POST/PUT/PATCH/DELETE 一律拒绝。
GUEST_WRITE_ALLOW = (
    "/api/attachment/launch/",
    "/api/attachment/reveal/",
)
# 访客整段禁用的路径前缀（设置、备份、日志清理等系统级操作）
GUEST_BLOCK_PREFIX = (
    "/api/settings",
    "/api/backup",
)


@app.middleware("http")
async def auth_guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and not path.startswith("/api/auth/"):
        try:
            auth.require_auth(request)
        except HTTPException as ex:
            return JSONResponse({"detail": ex.detail}, status_code=ex.status_code)

        if auth.is_guest(request):
            if path.startswith(GUEST_BLOCK_PREFIX):
                return JSONResponse({"detail": "访客账号仅可查看数据，无权访问该功能"},
                                    status_code=403)
            if request.method in ("POST", "PUT", "PATCH", "DELETE") \
                    and not path.startswith(GUEST_WRITE_ALLOW):
                return JSONResponse({"detail": "访客账号为只读权限，无法修改数据"},
                                    status_code=403)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(api.router)
app.include_router(features.router)
app.include_router(business.router)
app.include_router(settings_api.router)


@app.get("/api/health")
def health():
    return {"ok": True}


if os.path.isdir(WEB_DIST):
    assets = os.path.join(WEB_DIST, "assets")
    if os.path.isdir(assets):
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = os.path.join(WEB_DIST, full_path)
        if full_path and os.path.isfile(candidate):
            return FileResponse(candidate)
        # index.html 引用的是带 hash 的 assets，必须每次重新校验，
        # 否则 WebView2 会沿用缓存的旧 index.html，看起来像"打包没更新前端"。
        return FileResponse(os.path.join(WEB_DIST, "index.html"),
                            headers={"Cache-Control": "no-cache, no-store, must-revalidate",
                                     "Pragma": "no-cache", "Expires": "0"})

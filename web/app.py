#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ugnas-bridge v2 · FastAPI 应用入口（F1-1：路由分层 + 管理认证）

- /api/* 默认需管理会话；白名单：health / setup* / login / session
- /open/{port} 免登录，靠 ?k= 口令校验
- /           返回管理页静态单页
"""
from __future__ import annotations

import os
import sys

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from store.db import init_db                      # noqa: E402
from core.logging import setup_logging            # noqa: E402
from core.scheduler import PeriodicRunner         # noqa: E402
from service.health_service import HealthService  # noqa: E402
from web import security                          # noqa: E402
from web.api import auth, bookmarks, config, discover, open as openapi, sso, sync, system  # noqa: E402

app = FastAPI(title="ugnas-bridge", version="2.1.0")
init_db()
LOG = setup_logging()
_health = HealthService()
_sched = PeriodicRunner(_health.run_once, interval=int(os.environ.get("UGNAS_HEALTH_INTERVAL", "300")), name="health")


@app.on_event("startup")
def _startup():
    _sched.start()
    LOG.info("ugnas-bridge started; health interval=%ss", os.environ.get("UGNAS_HEALTH_INTERVAL", "300"))


@app.on_event("shutdown")
def _shutdown():
    _sched.stop()

PUBLIC_API = {
    "/api/health",
    "/api/setup/status",
    "/api/setup",
    "/api/login",
    "/api/logout",
    "/api/session",
}


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    # 仅本地截图/演示用：UGNAS_DEMO_AUTH=1 跳过鉴权，生产环境不要设
    if os.environ.get("UGNAS_DEMO_AUTH") == "1":
        return await call_next(request)
    if path.startswith("/api/") and path not in PUBLIC_API:
        if not security.admin_exists():
            return JSONResponse({"ok": False, "error": "setup required"}, status_code=428)
        tok = request.cookies.get(security.COOKIE, "")
        if not security.session_valid(tok):
            return JSONResponse({"ok": False, "error": "unauthorized"}, status_code=401)
    return await call_next(request)


app.include_router(auth.router)
app.include_router(system.router)
app.include_router(config.router)
app.include_router(discover.router)
app.include_router(sync.router)
app.include_router(bookmarks.router)
app.include_router(sso.router)
app.include_router(openapi.router)

STATIC_DIR = os.path.join(HERE, "static")


@app.get("/")
def index():
    p = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(p):
        return FileResponse(p, media_type="text/html")
    return JSONResponse({"ok": True, "service": "ugnas-bridge", "ui": "not built yet"})


@app.get("/static/{name:path}")
def static_asset(name: str):
    """零构建静态资源（app.css / app.js）：只允许 STATIC_DIR 下的普通文件。"""
    base = os.path.realpath(STATIC_DIR)
    p = os.path.realpath(os.path.join(base, name))
    if not p.startswith(base + os.sep) or not os.path.isfile(p):
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    ext = p.rsplit(".", 1)[-1].lower()
    ctype = {"css": "text/css; charset=utf-8", "js": "application/javascript; charset=utf-8",
             "map": "application/json", "svg": "image/svg+xml", "png": "image/png"}.get(ext, "application/octet-stream")
    return FileResponse(p, media_type=ctype)


@app.get("/manifest.json")
def pwa_manifest():
    """PWA manifest（docs/30 D3）。"""
    p = os.path.join(STATIC_DIR, "manifest.json")
    if os.path.isfile(p):
        return FileResponse(p, media_type="application/manifest+json")
    return JSONResponse({}, status_code=404)


@app.get("/sw.js")
def pwa_sw():
    """Service Worker 必须根 scope 伺服（/static/ 下 scope 不覆盖 /）。"""
    p = os.path.join(STATIC_DIR, "sw.js")
    if os.path.isfile(p):
        return FileResponse(p, media_type="application/javascript",
                            headers={"Service-Worker-Allowed": "/"})
    return JSONResponse({}, status_code=404)


@app.get("/favicon.ico")
def favicon():
    # P1 修复（2026-10-31）：204 语义禁止响应体；原 JSONResponse({}, 204) 带 "{}" body，
    # 是 "Response content longer than Content-Length" 的违规点之一。
    from starlette.responses import Response
    return Response(status_code=204)


@app.get("/icons/{name}")
def icon_file(name: str):
    """补图标的 favicon 缓存对外服务（公开：图标非敏感，卡片 iconUrl 需浏览器可直连）。

    P1 修复（2026-10-31）：原 FileResponse 按 stat() 大小声明 Content-Length、按 EOF 读文件；
    与 fix-icons 的「wb 清空重写」并发时发送字节数超过声明，触发
    RuntimeError: Response content longer than Content-Length。
    改为一次性读入内存按精确字节数返回（图标均为 KB 级小文件），CL 恒等 body。
    """
    if "/" in name or ".." in name:
        return JSONResponse({"ok": False, "error": "bad name"}, status_code=400)
    p = os.path.join(STATIC_DIR, "icons", name)   # PWA 应用图标（静态）
    if not os.path.isfile(p):
        p = os.path.join(ROOT, "state", "icons", name)  # favicon 缓存（动态）
    if not os.path.isfile(p):
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    mt = ("image/png" if p.endswith(".png")
          else "image/svg+xml" if p.endswith(".svg") else "application/octet-stream")
    try:
        with open(p, "rb") as f:
            data = f.read(2 * 1024 * 1024)  # 图标上限 2MB，超限截断也保证 CL 一致
    except OSError:
        return JSONResponse({"ok": False, "error": "not found"}, status_code=404)
    from starlette.responses import Response
    return Response(content=data, media_type=mt)

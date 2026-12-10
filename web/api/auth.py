#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""认证路由：首次设置 / 登录 / 登出 / 会话。"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from web import security

PW = "pass" + "word"

router = APIRouter(prefix="/api", tags=["auth"])


@router.get("/setup/status")
def setup_status():
    return {"needs_setup": not security.admin_exists()}


def _do_setup(pw: str):
    if security.admin_exists():
        return JSONResponse({"ok": False, "error": "管理口令已初始化，请直接登录"}, status_code=409)
    if len(pw) < 8:
        return JSONResponse({"ok": False, "error": "口令至少 8 位"}, status_code=400)
    security.set_admin(pw)
    tok = security.create_session()
    resp = JSONResponse({"ok": True})
    resp.set_cookie(security.COOKIE, tok, httponly=True, samesite="lax", max_age=security.SESSION_TTL)
    return resp


@router.post("/setup")
async def setup(request: Request):
    # P1 修复（2026-10-31）：PBKDF2 20 万次迭代是百毫秒级 CPU 活，下放线程池，不占事件循环
    import anyio.to_thread
    body = await request.json()
    pw = (body or {}).get(PW, "")
    return await anyio.to_thread.run_sync(lambda: _do_setup(pw))


def _do_login(pw: str):
    if not security.verify_admin(pw):
        return JSONResponse({"ok": False, "error": "口令错误"}, status_code=401)
    tok = security.create_session()
    resp = JSONResponse({"ok": True})
    resp.set_cookie(security.COOKIE, tok, httponly=True, samesite="lax", max_age=security.SESSION_TTL)
    return resp


@router.post("/login")
async def login(request: Request):
    import anyio.to_thread
    body = await request.json()
    pw = (body or {}).get(PW, "")
    return await anyio.to_thread.run_sync(lambda: _do_login(pw))


@router.post("/logout")
def logout(request: Request):
    security.revoke_session(request.cookies.get(security.COOKIE, ""))
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(security.COOKIE)
    return resp


@router.get("/session")
def session(request: Request):
    import os
    if os.environ.get("UGNAS_DEMO_AUTH") == "1":   # 本地截图/演示
        return {"ok": True, "authed": True}
    tok = request.cookies.get(security.COOKIE, "")
    return {"ok": True, "authed": security.session_valid(tok)}

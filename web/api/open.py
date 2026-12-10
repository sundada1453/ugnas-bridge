#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""免登录跳转：/open/{port}?k=<KEY> → dockerToken → 302。

QA37 P1-3：dockerToken 对多端口 host 容器存在「子域未注册回退首个已注册端口」的
窗口期（首访约 2 分钟自愈）。拿到 redirect_url 后校验其 host 含 `app-{port}-` 子域
前缀；不符等待 3s 重试一次，仍不符返回 502「隧道注册中」，绝不把错域 302 给用户。
"""
from __future__ import annotations

import os
import time
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from ugreen.client import UgosClient
from web.api.config import get_cfg

router = APIRouter(tags=["open"])

REDIRECT_RETRY_DELAY = 3.0        # 首次校验不符后的重试间隔（秒）
REDIRECT_RETRY_HINT = "隧道注册中，请 30 秒后重试"


# R3（SSO 部署）：28190 是网关内 tinyauth 回环端口，仅容器内可达；
# 对它发票只会产生无效票，且在 R1 删 IP allow 后构成绕过面 → 显式拒绝
SSO_INTERNAL_PORTS = {28190}
SSO_GATEWAY_PORTS = {28081, 28082}


def _sso_enabled() -> bool:
    from web.api.config import get_cfg
    v = get_cfg("sso_gateway")
    return bool(v and str((v or {}).get("enabled", "")).lower() in ("1", "true", "yes"))


def _tunnel_host_ok(redirect_url: str, port: int) -> bool:
    """redirect_url 的 host 应为该端口的 UGOS 隧道子域（app-{port}-*）。"""
    try:
        host = (urlparse(redirect_url).hostname or "").lower()
    except Exception:  # noqa: BLE001
        return False
    return bool(host) and host.startswith(f"app-{port}-")


def _fetch_redirect(client: UgosClient, port: int, login: dict) -> str:
    j = client.docker_token_v2(port, login["token"], login["token_id"], login["public_key"])
    ru = ((j.get("data") or {}) if isinstance(j, dict) else {}).get("redirect_url")
    return str(ru or "")


@router.get("/open/{port}")
def open_port(port: int, request: Request):
    if port in SSO_INTERNAL_PORTS:
        raise HTTPException(404, "not found")
    # 回退开关（docs/36 §5）：sso_gateway.enabled=false → 网关端口不发票（卡片此时
    # 也应已回退原端口；此处兜底防误点迁移态卡）
    if port in SSO_GATEWAY_PORTS and not _sso_enabled():
        raise HTTPException(404, "not found")
    ug = get_cfg("ugreen")
    if not ug:
        raise HTTPException(502, "ugreen not configured")
    key_expected = os.environ.get("UGNAS_BRIDGE_KEY", "")
    if key_expected and request.query_params.get("k") != key_expected:
        # v2.1a：已登录管理台的有效会话视为可信，免 k 直达（供仪表盘/应用卡「直达」按钮）
        from web import security
        if not security.session_valid(request.cookies.get(security.COOKIE, "")):
            raise HTTPException(401, "invalid key")
    try:
        c = UgosClient(ug["base"])
        d = c.login(ug["user"], ug["cred"])
        ru = _fetch_redirect(c, port, d)
    except HTTPException:
        raise
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"bridge upstream failed: {str(e)[:120]}")
    if not ru:
        raise HTTPException(502, "dockerToken failed")
    if not _tunnel_host_ok(ru, port):
        # P1-3：疑似 UGOS 子域未注册回退（错端口/异常 host），等注册完成再取一次
        time.sleep(REDIRECT_RETRY_DELAY)
        try:
            ru2 = _fetch_redirect(c, port, d)
        except Exception as e:  # noqa: BLE001
            raise HTTPException(502, f"bridge upstream failed: {str(e)[:120]}")
        if not (ru2 and _tunnel_host_ok(ru2, port)):
            raise HTTPException(502, REDIRECT_RETRY_HINT)
        ru = ru2
    return RedirectResponse(ru, status_code=302)

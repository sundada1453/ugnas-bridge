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
from fastapi.responses import HTMLResponse, RedirectResponse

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


# 应用落地路径（2026-12-11 实测补充）：有些应用的根路径是 API，真正的界面在子路径。
# 例：clash/mihomo 根路径返回 {"hello":"mihomo"}，控制台在 /ui。
# 卡片 URL 也可带 ?p=/xxx 覆盖这里的默认值。
ENTRY_PATHS = {
    9090: "/ui",      # clash / mihomo 控制台
    7890: "/ui",      # clash 混合端口（同一控制台）
    5678: "/web/",    # tvbox-aggregator 根是 JSON 配置，界面在 /web/
}

_HOP = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>正在进入应用…</title>
<style>body{{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
font-family:system-ui,-apple-system,"PingFang SC",sans-serif;background:#fff;color:#333}}
.box{{text-align:center}}.t{{font-size:15px;margin-bottom:14px}}.m{{font-size:12px;color:#888}}
a{{display:inline-block;margin-top:12px;padding:8px 16px;border:1px solid #ddd;border-radius:8px;color:#333;text-decoration:none}}
</style></head><body><div class="box">
<div class="t">正在进入 <b>{name}</b>…</div>
<div class="m">首次进入会先完成绿联通道授权，通常 1 秒</div>
<a href="{target}" id="go">没反应？点这里</a></div>
<script>
var target = {target_js};
try {{ var f = document.createElement('iframe'); f.style.display='none'; f.src = {auth_js}; document.body.appendChild(f); }} catch(e) {{}}
setTimeout(function () {{ location.replace(target); }}, 1200);
setTimeout(function () {{ var g=document.getElementById('go'); if(g) g.textContent='仍在加载…点这里直接进入'; }}, 4000);
</script></body></html>"""


def _entry_path(port: int, request: Request) -> str:
    """取该应用的落地路径：?p= 优先，其次内置表；只接受以 / 开头的站内路径。"""
    p = (request.query_params.get("p") or "").strip()
    if not p:
        p = ENTRY_PATHS.get(port, "") or ""
    if p and (not p.startswith("/") or p.startswith("//") or "://" in p):
        p = ""
    return p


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
    path = _entry_path(port, request)
    if path:
        u = urlparse(ru)
        origin = f"{u.scheme}://{u.netloc}"
        target = origin + path
        name = f"端口 {port}"
        try:
            from store.db import connect
            c2 = connect()
            try:
                row = c2.execute("SELECT title FROM cards WHERE port=? LIMIT 1", (port,)).fetchone()
                if row and row["title"]:
                    name = row["title"]
            finally:
                c2.close()
        except Exception:  # noqa: BLE001
            pass
        import json as _json
        html = _HOP.format(name=name, target=target,
                           target_js=_json.dumps(target), auth_js=_json.dumps(ru))
        return HTMLResponse(html, status_code=200,
                            headers={"Cache-Control": "no-store"})
    return RedirectResponse(ru, status_code=302)

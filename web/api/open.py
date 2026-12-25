#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""免登录跳转：/open/{port}?k=<KEY> → dockerToken → 302。

2026-12-11 公网化：三类认证（管理会话 / dsb_open 访问票 / 旧式 ?k= 口令），
并限端口（只对已发现或已纳管端口发票），每次成功发票写 audit。

QA37 P1-3：dockerToken 对多端口 host 容器存在「子域未注册回退首个已注册端口」的
窗口期（首访约 2 分钟自愈）。拿到 redirect_url 后校验其 host 含 `app-{port}-` 子域
前缀；不符等待 3s 重试一次，仍不符返回 502「隧道注册中」，绝不把错域 302 给用户。
"""
from __future__ import annotations

import json
import os
import time
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ugreen.client import UgosClient
from store.db import audit, connect
from web.api.config import get_cfg
from web import security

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


# ---------------- 公网化安全层（2026-12-11） ----------------


def _https(request: Request) -> bool:
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return proto == "https" or request.url.scheme == "https"


def _client_ip(request: Request) -> str:
    xf = (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
    return xf or (request.client.host if request.client else "")


def _wants_html(request: Request) -> bool:
    return "text/html" in (request.headers.get("accept") or "").lower()


def _auth_ok(request: Request) -> bool:
    """已登录管理台 / 已有访问票 / 旧式 ?k= 口令（兼容存量卡片）。"""
    if security.session_valid(request.cookies.get(security.COOKIE, "")):
        return True
    if security.open_token_valid(request.cookies.get(security.COOKIE_OPEN, "")):
        return True
    k = os.environ.get("UGNAS_BRIDGE_KEY", "")
    return bool(k) and request.query_params.get("k") == k


def _code_ok(code: str) -> bool:
    """访问码：config.net.open_code（pbkdf2）优先，否则用管理口令。"""
    if not code:
        return False
    want = str((get_cfg("net") or {}).get("open_code") or "")
    if want:
        return security.verify_pw(code, want)
    return security.verify_admin(code)


_FAILS: dict[str, list[float]] = {}
_FAIL_MAX = 8
_FAIL_WINDOW = 600.0


def _throttled(ip: str) -> bool:
    now = time.time()
    hits = [t for t in _FAILS.get(ip, []) if now - t < _FAIL_WINDOW]
    if hits:
        _FAILS[ip] = hits
    else:
        _FAILS.pop(ip, None)
    return len(hits) >= _FAIL_MAX


def _note_fail(ip: str) -> None:
    _FAILS.setdefault(ip, []).append(time.time())


def _safe_next(u: str) -> str:
    u = (u or "").strip()
    if not u.startswith("/open/") or u.startswith("//") or "://" in u:
        return "/"
    return u


_PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>需要访问码</title>
<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:#f7f7f8;color:#1a1a1a;font-family:system-ui,-apple-system,"PingFang SC",sans-serif}
.card{background:#fff;border:1px solid #ececee;border-radius:14px;padding:28px 26px;
width:min(360px,86vw);box-shadow:0 6px 24px rgba(0,0,0,.05)}
h1{font-size:16px;margin:0 0 8px}p{font-size:12px;color:#8a8a90;margin:0 0 18px;line-height:1.6}
input{width:100%;box-sizing:border-box;padding:11px 12px;border:1px solid #e2e2e6;border-radius:9px;
font-size:14px;outline:none}input:focus{border-color:#1a1a1a}
button{margin-top:14px;width:100%;padding:11px;border:0;border-radius:9px;background:#1a1a1a;
color:#fff;font-size:14px;cursor:pointer}.err{color:#c0392b;font-size:12px;margin:12px 0 0}
</style></head><body><form class="card" method="post" action="/open/auth">
<h1>需要访问码</h1><p>这是应用直达入口。输入一次访问码，本机 30 天内免输。</p>
<input name="code" type="password" autocomplete="current-password" placeholder="访问码" required autofocus>
<input type="hidden" name="next" value="__NEXT__">
<button type="submit">进入</button>__ERR__</form></body></html>"""


def _page(next_path: str, err: str = "") -> str:
    e = f'<p class="err">{err}</p>' if err else ""
    return _PAGE.replace("__NEXT__", next_path.replace('"', "&quot;")).replace("__ERR__", e)


def _allowed_ports() -> set[int]:
    """可发票端口 = 已纳管卡片 + 已发现应用 - 用户忽略名单。"""
    ports: set[int] = set()
    ignored: set[int] = set()
    c = connect()
    try:
        for r in c.execute("SELECT port FROM cards WHERE port IS NOT NULL"):
            try:
                ports.add(int(r["port"]))
            except Exception:  # noqa: BLE001
                pass
        for r in c.execute("SELECT ports FROM apps"):
            try:
                ports.update(int(p) for p in json.loads(r["ports"] or "[]"))
            except Exception:  # noqa: BLE001
                pass
        for r in c.execute("SELECT port FROM ignored_candidates"):
            try:
                ignored.add(int(r["port"]))
            except Exception:  # noqa: BLE001
                pass
    except Exception:  # noqa: BLE001
        return set()
    finally:
        c.close()
    return ports - ignored


@router.get("/open/auth")
def open_auth_form(next: str = "/"):
    return HTMLResponse(_page(_safe_next(next)), headers={"Cache-Control": "no-store"})


@router.post("/open/auth")
async def open_auth(request: Request):
    # 容器里没有 python-multipart，直接解 application/x-www-form-urlencoded
    from urllib.parse import parse_qs
    try:
        raw = (await request.body()).decode("utf-8", "ignore")
        form = parse_qs(raw)
    except Exception:  # noqa: BLE001
        form = {}
    code = str((form.get("code") or [""])[0])
    nxt = _safe_next(str((form.get("next") or [""])[0]))
    ip = _client_ip(request)
    if _throttled(ip):
        return HTMLResponse(_page(nxt, "尝试过于频繁，请 10 分钟后再试"), status_code=429)
    if not _code_ok(code):
        _note_fail(ip)
        audit("open_login", ip, "denied", actor="open")
        return HTMLResponse(_page(nxt, "访问码不正确"), status_code=401,
                            headers={"Cache-Control": "no-store"})
    _FAILS.pop(ip, None)
    resp = RedirectResponse(nxt, status_code=303)
    resp.set_cookie(security.COOKIE_OPEN, security.open_token(), httponly=True,
                    samesite="lax", path="/open", max_age=security.OPEN_TTL,
                    secure=_https(request))
    audit("open_login", ip, "ok", actor="open")
    return resp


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
    # 公网化安全层：1) 先认证（会话 / 访问票 / 旧式 ?k=）2) 再限端口
    if not _auth_ok(request):
        if _wants_html(request):
            return HTMLResponse(_page(f"/open/{port}"), status_code=200,
                                headers={"Cache-Control": "no-store"})
        raise HTTPException(401, "invalid key")
    allowed = _allowed_ports()
    # 空库（首次部署）不做限制；有数据时只对已发现/已纳管端口发票
    if allowed and port not in allowed:
        audit("open", f"port:{port}", "blocked", actor=_client_ip(request))
        raise HTTPException(404, "not found")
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
    audit("open", f"port:{port}", "ok", actor=_client_ip(request))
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

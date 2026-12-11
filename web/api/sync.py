#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同步路由（F3-2/F3-4）：预览四态、执行、回滚、补图标。

2026-10-31 归属判定重构（撤掉 v1 遗产保护池）：
- 归属 = URL 签名（sunpanel/ownership.py）：URL 指向本实例 /open/<port> 才 managed；
  其余（含 v1 卡之外的用户原生卡 gb-*、无 onlyName 卡）一律 unmanaged，不进四态、不删不动。
- 删除 _legacy_ports() 及 legacy_protected 字段——按卡名前缀拉白名单的机制整体移除。
- 四态证据语义收紧（sunpanel/diff.py）：expired 需要「三层端口证据全死 + 发现层确认应用不存在」，
  证据不足给 unknown（默认跳过、UI 标黄），绝不静默判死。
- 新增 POST /api/sync/fix-icons：对 managed 卡批量补图标（dashboard-icons → favicon 缓存），
  只写 iconUrl 字段；未命中的返回清单留待人工处理。

历史 QA 修复保留：
- P0-3：_load_cards() 返回数据源标注；面板枚举失败时 apply 409 拒绝（防重复建卡）。
- P0-1：删除走管理员内部接口 PanelInternal.delete_items_by_names()。
- 响应包络改用 success 字段。
"""
from __future__ import annotations

import json
import time
import os

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from store.db import connect
from sunpanel.diff import Card, DiscoveredApp, Evidence, diff, summarize
from sunpanel.ownership import classify_items
from sunpanel.client import SunPanelClient
from service.sync_service import SyncService
from web.api.sso import MIGRATE_PORT_MAP
from web.api.open import _sso_enabled as _sso_enabled_flag
from web.api.config import get_cfg

router = APIRouter(prefix="/api/sync", tags=["sync"])

RUNNING_STATES = {"running"}


def _bridge_identity() -> tuple:
    return os.environ.get("UGNAS_BRIDGE_BASE", ""), os.environ.get("UGNAS_BRIDGE_KEY", "")


def _sso_migrate_filter(apps: list, cards: list, sso_enabled: bool) -> list:
    """SSO 迁移态过滤（1202 事故修复）。

    返回给 diff 的发现应用列表：源端口（5244/8097）的条目，若其映射网关端口已有
    卡片（cards.port=网关端口）且 SSO 开启，则抑制（防止重复建卡 new）。
    网关端口 28xxx 本身由 _load_apps 的 ugnas-sso-gateway 跳过逻辑排除。
    """
    if not sso_enabled:
        return apps
    card_ports = {c.port for c in cards}
    out = []
    for a in apps:
        gw = MIGRATE_PORT_MAP.get(a.port)
        if gw and gw in card_ports:
            continue  # 迁移态：源端口发现条目抑制（卡已存在网关端口形态）
        out.append(a)
    return out


def _load_apps():
    """apps 表 → (running 发现应用, 手动绑定端口集, 发现层死亡确认端口集)。

    - source=manual：人工绑定池，永远视为活证据（不判 expired）。
    - state 非 running 且 ports 含该端口：发现层正向死亡证据（dead_confirmed）。
    - 其余 running 行：L1 活证据。
    """
    c = connect()
    try:
        rows = c.execute("SELECT name,ports,source,state FROM apps").fetchall()
    finally:
        c.close()
    apps: list = []
    manual: set = set()
    dead_confirmed: set = set()
    for r in rows:
        ports = json.loads(r["ports"] or "[]")
        try:
            ports = [int(p) for p in ports]
        except (TypeError, ValueError):
            ports = []
        if r["source"] == "manual":
            manual.update(ports)
            continue
        # SSO 网关自身端口（28xxx 预留段）不进四态：网关是基础设施不是业务应用，
        # 否则它会与迁移态业务卡（28081/28082）撞端口误判 update（改卡名事故根因）
        if r["name"] == "ugnas-sso-gateway":
            continue
        state = str(r["state"] or "").strip().lower()
        if state in RUNNING_STATES:
            for p in ports:
                apps.append(DiscoveredApp(r["name"], p, source=r["source"]))
        elif state and ports:
            # 非 running（exited/stopped/…）且仍登记这些端口：发现层确认应用不存在
            dead_confirmed.update(ports)
    return apps, manual, dead_confirmed


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _live_ports(force: bool = False):
    """四态判定 L2/L3 活证据：宿主 TCP 探测 + health up=1 端口。返回 (ports, meta)。

    P1-3（2026-10-31）：force=True 时绕过 host_probe 120s 缓存强制刷新。
    调用方规则：存在发现层死亡确认（dead_confirmed 非空）时必须强刷——
    旧缓存的活端口不得压制 expired 判定；缓存只加速「无死亡证据」路径。
    """
    ports = set()
    meta = {}
    try:
        from discover.host_probe import host_listening_ports
        hp = host_listening_ports(force=force)
        meta["host_probe"] = {"ok": hp.get("ok", False), "count": len(hp.get("ports") or []),
                              "container": hp.get("container", ""), "error": hp.get("error", ""),
                              "checked_at": hp.get("checked_at", 0),
                              "forced": bool(force)}
        if hp.get("ok"):
            ports.update(int(p) for p in (hp.get("ports") or []))
    except Exception as e:  # noqa: BLE001
        meta["host_probe"] = {"ok": False, "count": 0, "error": str(e)[:160]}
    try:
        c = connect()
        try:
            rows = c.execute("SELECT port FROM health WHERE up=1").fetchall()
        finally:
            c.close()
        health_ports = {int(r["port"]) for r in rows}
        ports.update(health_ports)
        meta["health_ports"] = len(health_ports)
    except Exception as e:  # noqa: BLE001
        meta["health_ports"] = 0
        meta["health_error"] = str(e)[:160]
    return ports, meta


def _save_cards(cards, items=None):
    """把面板实时枚举结果整体替换本地 cards 表（供离线视图/回滚参考）。

    items: 面板原始条目（getInfoByOnlyName 的清单形态），用于回填 item_id——
    更新路径依赖它（缺失会退化成 create 撞 1202，SSO 迁移事故根因之一）。
    """
    info = {}
    for it in (items or []):
        on = str(it.get("onlyName") or "")
        if on:
            info[on] = it
    c = connect()
    try:
        with c:
            c.execute("DELETE FROM cards")
            for x in cards:
                it = info.get(x.only_name) or {}
                item_id = str(it.get("id") or "") or None
                if not item_id:
                    prev = c.execute("SELECT item_id FROM cards WHERE only_name=?", (x.only_name,)).fetchone()
                    item_id = (prev["item_id"] if prev and prev["item_id"] else None)
                c.execute("INSERT INTO cards(only_name,item_id,port,title,icon,group_id,url,lan_url,synced_at) "
                          "VALUES(?,?,?,?,?,?,?,?,?)",
                          (x.only_name, item_id, x.port, x.title, x.icon, x.group_id, x.url, x.lan_url,
                           int(time.time())))
    finally:
        c.close()


def _panel():
    sp = get_cfg("sunpanel") or {}
    admin = get_cfg("sunpanel_admin") or {}
    if not sp.get("base"):
        return None, sp, admin
    from sunpanel.internal import PanelInternal
    return PanelInternal(sp["base"], user=admin.get("user", ""), cred=admin.get("cred", "")), sp, admin


def _openapi_items(sp):
    """官方 OpenAPI 枚举（Sun-Panel 2.0.2 适配）：候选 onlyName 逐个 getInfoByOnlyName。

    候选集 = 发现应用的端口 ∪ 手动绑定端口 ∪ 本地 cards 表端口。
    返回 (items, meta)；items 为面板条目形状，交给 classify_items 做归属分类。
    """
    from sunpanel.client import SunPanelClient
    from sunpanel.enumerate import candidate_names, enumerate_items
    apps, manual, _dead = _load_apps()
    ports = {int(a.port) for a in apps} | {int(x) for x in manual} | {c.port for c in _local_cards() if c.port}
    return enumerate_items(SunPanelClient(sp["base"], sp["token"]), candidate_names(ports))


def _load_cards(require_live: bool = False):
    """面板卡片枚举 + URL 签名归属分类。返回 (managed_cards, unmanaged, meta)。

    meta.source ∈ {panel, local}；local 表示快照可能过期。
    枚举顺序：官方 OpenAPI（v2.1.1 起，面板 2.0.2 内部接口已 404）→ 内部接口兜底。
    """
    pi, sp, admin = _panel()
    bridge_base, key = _bridge_identity()
    errors = []
    if pi is None:
        errors.append("Sun-Panel 未配置")
        if require_live:
            raise RuntimeError("；".join(errors))
        cards = _local_cards()
        return cards, [], {"source": "local", "stale": True, "count": len(cards), "errors": errors,
                           "admin_configured": bool(admin.get("user"))}

    items, emeta = None, {"enumerator": "internal"}
    if sp.get("token"):
        try:
            items, emeta = _openapi_items(sp)
            if not emeta.get("healthy"):
                errors.append("OpenAPI 枚举异常: " + "；".join(emeta.get("errors") or [])[:200])
                items = None
        except Exception as e:  # noqa: BLE001
            errors.append("OpenAPI 枚举异常: " + str(e)[:160])
            items = None

    if items is None:
        try:
            items = pi.list_cards()
            if items is None:
                raise RuntimeError("面板卡片枚举失败: " + "；".join(pi.errors or ["unknown"]))
        except Exception as e:  # noqa: BLE001
            errors.append(str(e)[:240])
            if require_live:
                raise RuntimeError("；".join(errors))
            cards = _local_cards()
            return cards, [], {"source": "local", "stale": True, "count": len(cards), "errors": errors,
                               "admin_configured": bool(admin.get("user"))}

    cards, unmanaged = classify_items(items, bridge_base, key)
    _save_cards(cards, items=items)
    return cards, unmanaged, {"source": "panel", "stale": False, "count": len(cards),
                              "total_panel_items": len(items),
                              "skipped_unmanaged": len(unmanaged),
                              "enumerator": emeta.get("enumerator", "internal"),
                              "checked": emeta.get("checked"),
                              "missing": len(emeta.get("missing") or []),
                              "errors": pi.errors,
                              "admin_configured": bool(admin.get("user"))}


def _local_cards():
    c = connect()
    try:
        rows = c.execute("SELECT only_name,port,title,icon,group_id,url,lan_url FROM cards").fetchall()
    finally:
        c.close()
    return [Card(r["only_name"], int(r["port"]), title=r["title"] or "", icon=r["icon"] or "",
                 group_id=r["group_id"] or "", url=r["url"] or "", lan_url=r["lan_url"] or "") for r in rows]


@router.post("/preview")
def preview():
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base"):
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置，请先在设置页配置面板地址与 OpenAPI Token"},
                            status_code=400)
    apps, manual, dead_confirmed = _load_apps()
    cards, unmanaged, meta = _load_cards(require_live=False)
    # P1-3：存在发现层死亡确认 → 强刷 host_probe，缓存不得压制 expired 判定
    live_ports, live_meta = _live_ports(force=bool(dead_confirmed))
    ev = Evidence(live_ports=live_ports | manual, dead_confirmed_ports=dead_confirmed,
                  host_probe_ok=bool(live_meta.get("host_probe", {}).get("ok")),
                  host_probe_error=str(live_meta.get("host_probe", {}).get("error") or ""),
                  host_probe_at=float(live_meta.get("host_probe", {}).get("checked_at") or 0))
    apps = _sso_migrate_filter(apps, cards, _sso_enabled_flag())
    rows = diff(apps, cards, evidence=ev)
    out = [{"state": r.state, "only_name": r.only_name, "port": r.port, "title": r.title,
            "changes": r.changes, "reason": r.reason, "old": r.old, "new": r.new} for r in rows]
    meta["live_ports"] = {"count": len(live_ports), **live_meta}
    meta["unmanaged"] = unmanaged
    return {"success": True, "rows": out, "summary": summarize(rows), "data_source": meta}


def _do_apply(body: dict):
    """apply 同步主体（面板逐条 API + 宿主探测，秒到分钟级）：只允许在线程池跑。"""
    selected = body.get("selected") or []
    dispose = body.get("dispose") or {}
    group_id = body.get("group_id")
    sp = get_cfg("sunpanel")
    if not sp:
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    admin = get_cfg("sunpanel_admin") or {}
    wants_delete = any(v == "delete" for v in dispose.values())
    if wants_delete and not admin.get("user"):
        return JSONResponse({"success": False,
                             "error": "删除需在设置中配置 Sun-Panel 管理员账号（默认仅支持移回收站）"},
                            status_code=400)
    apps, manual, dead_confirmed = _load_apps()
    try:
        cards, _un, meta = _load_cards(require_live=True)
    except RuntimeError as e:
        return JSONResponse({"success": False,
                             "error": "面板卡片枚举失败，已阻止执行（避免重复建卡）：" + str(e)},
                            status_code=409)
    # P1-3：同 preview——死亡确认存在时强刷 host_probe 缓存
    live_ports, live_meta = _live_ports(force=bool(dead_confirmed))
    ev = Evidence(live_ports=live_ports | manual, dead_confirmed_ports=dead_confirmed,
                  host_probe_ok=bool(live_meta.get("host_probe", {}).get("ok")),
                  host_probe_error=str(live_meta.get("host_probe", {}).get("error") or ""),
                  host_probe_at=float(live_meta.get("host_probe", {}).get("checked_at") or 0))
    rows = diff(apps, cards, evidence=ev)
    bridge = os.environ.get("UGNAS_BRIDGE_BASE", "")
    key = os.environ.get("UGNAS_BRIDGE_KEY", "")
    panel = None
    if admin.get("user"):
        from sunpanel.internal import PanelInternal
        panel = PanelInternal(sp["base"], user=admin.get("user", ""), cred=admin.get("cred", ""))
    svc = SyncService(SunPanelClient(sp["base"], sp["token"]), bridge_base=bridge, key=key, panel=panel)
    apps = _sso_migrate_filter(apps, cards, _sso_enabled_flag())
    # SSO 迁移态一等公民（事故修复）：cards.port 是迁移后真实端口（面板 URL 签名提取），
    # 期望 URL 必须用它推导；apps 表源端口（5244/8097）仅在无迁移映射时使用。
    # 映射关系从 sso_gateway 配置读取（enabled 才生效；disabled 时期望回落原端口形态）。
    sso_cfg = get_cfg("sso_gateway") or {}
    if not str(sso_cfg.get("enabled", "")).lower() in ("1", "true", "yes"):
        sso_cfg = {}
    port_map = {}
    for src, gw in getattr(sso_cfg, "get", lambda *a: None)("port_map", {}) or {}.items():
        try:
            port_map[int(src)] = int(gw)
        except (TypeError, ValueError):
            pass
    if not port_map:
        port_map = dict(MIGRATE_PORT_MAP)  # 内置已知映射（8097→28081、5244→28082）
    for r in rows:
        try:
            cp = int(getattr(r, "port", 0) or (r.get("port") if isinstance(r, dict) else 0))
        except (TypeError, ValueError):
            continue
        # 仅当该卡当前端口就是网关端口（面板 URL 签名=迁移态）且映射表有它的源端口时，
        # 期望 URL 才跟随迁移态端口；disabled 时映射清空 → 期望回原端口形态（触发 update 回迁）
        if sso_cfg and cp in set(port_map.values()):
            for src, gw in port_map.items():
                if gw == cp:
                    r.port = src  # diff 期望按源端口推导，open_url 处再映射回网关端口
                    r._sso_gw_port = gw
                    break
    # SyncService.open_url 按 SSO 映射把源端口解析回网关端口（enabled 时）
    if sso_cfg:
        _orig_open = svc.open_url
        svc.open_url = lambda port, _o=_orig_open, _m=port_map: _o(_m.get(port, port))
    plan = svc.plan(rows, selected=selected, dispose=dispose)
    # 新建卡目标分组优先级：请求参数 > 设备「同步目标分组」配置 > diff 的 new.group（现状缺省）
    if not group_id:
        try:
            from web.api.config import get_sync_target
            st = get_sync_target()
            if st.get("group_id"):
                group_id = int(st["group_id"])
        except Exception:  # noqa: BLE001
            group_id = None
    if group_id:
        for op in plan.ops:
            if op.action == "create":
                op.group_id = int(group_id)
    cmap = {c.only_name: {"url": c.url, "title": c.title, "icon": c.icon,
                          "group_id": c.group_id, "lan_url": c.lan_url} for c in cards}
    res = svc.apply(plan, cards=cmap)
    return {"success": True, **res}


@router.post("/apply")
async def apply(request: Request):
    # P1 修复（2026-10-31）：同步主体（面板枚举/逐条写卡/宿主探测）曾直接跑在事件循环，
    # 堵死整个 uvicorn。body 读取留在 loop，重活下放线程池。
    import anyio.to_thread
    body = await request.json()
    return await anyio.to_thread.run_sync(lambda: _do_apply(body))


def _do_rollback(body: dict):
    path = body.get("snapshot") or ""
    if not path or not os.path.exists(path):
        return JSONResponse({"success": False, "error": "snapshot not found"}, status_code=400)
    sp = get_cfg("sunpanel")
    if not sp:
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    panel, _, admin = _panel()
    bridge = os.environ.get("UGNAS_BRIDGE_BASE", "")
    key = os.environ.get("UGNAS_BRIDGE_KEY", "")
    svc = SyncService(SunPanelClient(sp["base"], sp["token"]), bridge_base=bridge, key=key, panel=panel)
    return {"success": True, **svc.rollback(path)}


@router.post("/rollback")
async def rollback(request: Request):
    import anyio.to_thread
    body = await request.json()
    return await anyio.to_thread.run_sync(lambda: _do_rollback(body))


@router.get("/runs")
def recent_runs(limit: int = 5):
    """最近同步记录（仪表盘展示；真实 sync_runs 表）。"""
    c = connect()
    try:
        rows = c.execute("SELECT ts,mode,total,ok,fail,snapshot_path,detail FROM sync_runs "
                         "ORDER BY id DESC LIMIT ?", (max(1, min(int(limit), 20)),)).fetchall()
    finally:
        c.close()
    return {"success": True, "runs": [dict(r) for r in rows]}


# ---------- 一键补图标 ----------

def _cdn_exists_factory(timeout: float = 8.0):
    import requests

    def exists(slug: str) -> bool:
        from sunpanel.icon import CDN
        try:
            r = requests.head(CDN.format(slug=slug), timeout=timeout, allow_redirects=True)
            return r.status_code == 200
        except Exception:  # noqa: BLE001
            return False
    return exists


def _favicon_fetch_factory(host: str, timeout: float = 6.0):
    """favicon 抓取：先解析首页 <link rel="*icon*">（适配 /login 型应用，如 EasyNode），
    再退回 /favicon.ico。"""
    import re as _re
    import requests

    def _ok(r) -> bool:
        ct = (r.headers.get("content-type") or "").lower()
        return r.status_code == 200 and ("image" in ct or r.content[:4] in (b"\x89PNG", b"GIF8", b"\xff\xd8\xff"))

    def _get(url):
        return requests.get(url, timeout=timeout, verify=False,
                            headers={"User-Agent": "Mozilla/5.0"})

    def fetch(port: int):
        if not host:
            return None
        for scheme in ("http", "https"):
            base = f"{scheme}://{host}:{port}"
            # 1) 首页 <link> 图标（EasyNode 等 SPA 登录页 icon 不在 /favicon.ico）
            try:
                r = _get(base + "/")
                if r.status_code == 200:
                    m = _re.search(r'<link[^>]+rel=["\'][^"\']*icon[^"\']*["\'][^>]*>',
                                   r.text[:200000], _re.I)
                    if m:
                        href = _re.search(r'href=["\']([^"\']+)["\']', m.group(0), _re.I)
                        if href:
                            u = href.group(1)
                            icon_url = u if u.startswith("http") else base + ("" if u.startswith("/") else "/") + u
                            try:
                                ri = _get(icon_url)
                                if _ok(ri) and ri.content and len(ri.content) <= 512 * 1024:
                                    return ri.content
                            except Exception:  # noqa: BLE001
                                pass
            except Exception:  # noqa: BLE001
                pass
            # 2) 经典 /favicon.ico
            try:
                r = _get(base + "/favicon.ico")
                if _ok(r) and r.content and len(r.content) <= 512 * 1024:
                    return r.content
            except Exception:  # noqa: BLE001
                continue
        return None
    return fetch


def _do_adopt(body: dict):
    """一键纳管（docs/34）：为候选端口建托管卡，走 SyncService create + 快照 + sync_runs。"""
    try:
        port = int(body.get("port"))
    except (TypeError, ValueError):
        return JSONResponse({"success": False, "error": "port required"}, status_code=400)
    title = str(body.get("title") or "").strip() or f"端口 {port}"
    group_id = body.get("group_id")
    if not group_id:
        try:
            from web.api.config import get_sync_target
            st = get_sync_target()
            group_id = st.get("group_id")
        except Exception:  # noqa: BLE001
            group_id = None
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base"):
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    bridge = os.environ.get("UGNAS_BRIDGE_BASE", "")
    key = os.environ.get("UGNAS_BRIDGE_KEY", "")
    only_name = f"ugnas-{port}"
    url = f"{bridge.rstrip('/')}/open/{port}" + (f"?k={key}" if key else "")
    cli = SunPanelClient(sp["base"], sp["token"])
    svc = SyncService(cli, bridge_base=bridge, key=key)
    plan = svc.plan([{"state": "new", "only_name": only_name, "port": port,
                      "new": {"title": title}}],
                    selected=[only_name], default_dispose="skip")
    for op in plan.ops:
        if op.action == "create":
            op.title = title
            if group_id:
                op.group_id = int(group_id)
    cmap = {}
    res = svc.apply(plan, cards=cmap)
    return {"success": res.get("fail", 1) == 0, **res}


def _do_adopt_stale(body: dict):
    """把「指向旧桥/旧地址」的存量卡改写到本桥（地址迁移用）。

    归属规则按 URL 的 host:port 判定，指向别处的卡默认不碰；本接口只处理
    onlyName 仍为 ugnas-<port> 的历史卡，属于显式迁移动作，需人工触发。
    """
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base"):
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    bridge, key = _bridge_identity()
    if not bridge:
        return JSONResponse({"success": False, "error": "未配置本桥对外地址"}, status_code=400)
    only = body.get("only_names") or None
    try:
        items, emeta = _openapi_items(sp)
        if not emeta.get("healthy"):
            return JSONResponse({"success": False, "error": "面板枚举异常: " + "；".join(emeta.get("errors") or [])[:200]},
                                status_code=409)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"success": False, "error": str(e)[:200]}, status_code=500)
    _cards, unmanaged = classify_items(items, bridge, key)
    cli = SunPanelClient(sp["base"], sp["token"])
    fixed, skipped, errors = [], [], []
    for u in unmanaged:
        on = str(u.get("only_name") or "")
        port = int(u.get("port") or 0)
        if not on.startswith("ugnas-") or not port:
            skipped.append({"only_name": on, "reason": "非 ugnas-<port> 卡"})
            continue
        if only and on not in only:
            continue
        url = f"{bridge.rstrip('/')}/open/{port}" + (f"?k={key}" if key else "")
        try:
            cli.update_item(on, url=url)
            fixed.append({"only_name": on, "port": port, "url": url.split("?")[0]})
        except Exception as e:  # noqa: BLE001
            errors.append({"only_name": on, "error": str(e)[:120]})
    return {"success": not errors, "fixed": fixed, "skipped": skipped, "errors": errors,
            "count": len(fixed)}


@router.post("/adopt-stale")
async def adopt_stale(request: Request):
    import anyio.to_thread
    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    return await anyio.to_thread.run_sync(lambda: _do_adopt_stale(body or {}))


@router.post("/adopt")
async def adopt(request: Request):
    import anyio.to_thread
    body = await request.json()
    return await anyio.to_thread.run_sync(lambda: _do_adopt(body))


@router.post("/fix-icons")
def fix_icons(request: Request):
    """对 managed 卡批量补图标。只写 iconUrl，不碰标题/URL/分组；unmanaged 一律不碰。"""
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base"):
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    try:
        cards, _un, meta = _load_cards(require_live=True)
    except RuntimeError as e:
        return JSONResponse({"success": False, "error": "面板卡片枚举失败：" + str(e)}, status_code=409)
    bridge_base, _key = _bridge_identity()
    icon_base = bridge_base.rstrip("/")
    try:
        from service.health_service import HealthService
        host = HealthService().probe_host()
    except Exception:  # noqa: BLE001
        host = ""
    cdn_exists = _cdn_exists_factory()
    favicon_fetch = _favicon_fetch_factory(host)
    client = SunPanelClient(sp["base"], sp["token"])
    from sunpanel.icon import resolve
    updated, unmatched, errors, cleared = [], [], [], []
    ok = fail = 0
    bridge_prefix = bridge_base.rstrip("/")
    from sunpanel.icon import app_key
    shared = {}          # app_key -> icon_url（同应用多端口共用一张图）
    for c in cards:
        # 已有图标默认不动；指向失效地址的（旧实例 /icons/、file://、空）要重算，
        # 否则旧主机下线后图标全 404，界面一片白。CDN 图标属于正常来源，保留。
        if c.icon:
            ic = str(c.icon)
            keep = (not ic.startswith("http")) or ic.startswith(bridge_prefix + "/") \
                or ("cdn.jsdelivr.net" in ic)
            if keep:
                continue
        try:
            ak = app_key(c.title or c.only_name)
            if ak in shared:
                client.update_item(c.only_name, iconUrl=shared[ak])
                ok += 1
                updated.append({"only_name": c.only_name, "title": c.title, "port": c.port,
                                "icon": shared[ak], "source": "shared"})
                continue
            icon_url, source = resolve(c.title, c.port, cdn_exists=cdn_exists,
                                       favicon_fetch=favicon_fetch,
                                       cache_dir=os.path.join(ROOT, "state", "icons"),
                                       public_base=icon_base)
            if not icon_url:
                # 旧实例/file:// 的失效图标清空，让前端回落到首字母底图，避免每次渲染都打 404
                if c.icon and str(c.icon).startswith("http") and bridge_prefix not in str(c.icon) \
                        and "cdn.jsdelivr.net" not in str(c.icon):
                    try:
                        client.update_item(c.only_name, iconUrl="")
                        cleared.append(c.only_name)
                    except Exception:  # noqa: BLE001
                        pass
                unmatched.append({"only_name": c.only_name, "title": c.title, "port": c.port,
                                  "reason": "dashboard-icons 与 favicon 均未命中"})
                continue
            client.update_item(c.only_name, iconUrl=icon_url)
            if ak:
                shared[ak] = icon_url
            ok += 1
            updated.append({"only_name": c.only_name, "title": c.title, "port": c.port,
                            "icon": icon_url, "source": source})
        except Exception as e:  # noqa: BLE001
            fail += 1
            errors.append({"only_name": c.only_name, "error": str(e)[:160]})
    return {"success": True, "ok": ok, "fail": fail, "updated": updated,
            "unmatched": unmatched, "errors": errors, "cleared_dead_icons": cleared,
            "icon_base": icon_base, "favicon_host": host}

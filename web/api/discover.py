#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发现路由（F2-1/F2-2）：执行发现、应用清单、手动绑定端口。

2026-10-31 QA 修复（P2-3）：手动绑定校验端口 1-65535、请求内去重、已存在端口不重复插入。
"""
from __future__ import annotations

import json
import time

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from store.db import connect
from ugreen.client import UgosClient
from discover.ugos_docker import UgosDocker
from discover.container_exec import ContainerExec
from service.discover_service import DiscoverService
from web.api.config import get_cfg

router = APIRouter(prefix="/api", tags=["discover"])


@router.get("/apps")
def list_apps():
    c = connect()
    try:
        rows = c.execute("SELECT container_id,name,net,ports,source,state,discovered_at FROM apps ORDER BY name").fetchall()
    finally:
        c.close()
    out = []
    for r in rows:
        d = dict(r)
        d["ports"] = json.loads(d["ports"] or "[]")
        out.append(d)
    return {"apps": out}


@router.get("/discover/candidates")
def discover_candidates():
    """未纳管应用候选（docs/34）：host LISTEN ∖ 已纳管 ∖ 已忽略 ∖ 系统端口 → HTTP title 探测。"""
    from discover.host_probe import host_listening_ports
    from discover.web_probe import ignored_ports, probe_candidates
    from service.health_service import HealthService
    c = connect()
    try:
        managed = {int(r["port"]) for r in c.execute("SELECT port FROM cards")}
        manual = {int(p) for r in c.execute("SELECT ports FROM apps WHERE source='manual'")
                  for p in json.loads(r["ports"] or "[]")}
        known = {int(p) for r in c.execute("SELECT ports FROM apps")
                 for p in json.loads(r["ports"] or "[]")}
    finally:
        c.close()
    hp = host_listening_ports()
    if not hp.get("ok"):
        return JSONResponse({"success": False, "error": hp.get("error") or "host_probe 不可用"},
                            status_code=502)
    host = HealthService().probe_host()
    if not host:
        return JSONResponse({"success": False, "error": "未配置探测地址"}, status_code=400)
    ignored = ignored_ports()
    ports = sorted({int(p) for p in (hp.get("ports") or [])}
                   - managed - set(manual) - ignored)
    items = probe_candidates(host, ports)
    # P2-1 产品定夺：候选=有 title 的可识别应用；空 title（网关/空页）归 non-web 不进候选区
    items = [x for x in items if x.get("title")]
    for it in items:
        it["known_container"] = it["port"] in known  # 端口有容器记录但未建卡
    return {"success": True, "candidates": items, "ignored_count": len(ignored),
            "scanned": len(ports), "probe_host": host,
            "checked_at": (hp.get("checked_at") or 0)}


@router.post("/discover/candidates/ignore")
async def candidate_ignore(request: Request):
    """用户明确不要的候选：写 ignored_candidates 永久隐藏。"""
    body = await request.json()
    try:
        port = int((body or {}).get("port"))
    except (TypeError, ValueError):
        return JSONResponse({"success": False, "error": "port required"}, status_code=400)
    from discover.web_probe import ignore_port
    ignore_port(port, str((body or {}).get("reason") or "user"))
    from store.db import audit
    audit("discover.candidate.ignore", str(port))
    return {"success": True}


@router.get("/cards")
def list_cards_local():
    """本桥托管卡快照（cards 表，最近一次面板枚举落盘）——仪表盘/应用卡图标与纳管数用。"""
    c = connect()
    try:
        rows = c.execute("SELECT only_name,port,title,icon,group_id,url FROM cards ORDER BY port").fetchall()
    finally:
        c.close()
    return {"cards": [dict(r) for r in rows]}


@router.post("/apps/manual")
async def manual_bind(request: Request):
    body = await request.json()
    raw_ports = body.get("ports") or []
    names = body.get("names") or {}
    now = int(time.time())

    # 校验 + 去重
    ports = []
    invalid = []
    for p in raw_ports:
        try:
            p = int(p)
        except (TypeError, ValueError):
            invalid.append(str(p))
            continue
        if not (1 <= p <= 65535):
            invalid.append(str(p))
            continue
        if p not in ports:
            ports.append(p)

    c = connect()
    added = skipped = 0
    skipped_ports = []
    try:
        existing = set()
        for r in c.execute("SELECT ports FROM apps").fetchall():
            try:
                existing.update(int(x) for x in json.loads(r["ports"] or "[]"))
            except Exception:
                continue
        with c:
            for p in ports:
                if p in existing:
                    skipped += 1
                    skipped_ports.append(p)
                    continue
                nm = names.get(str(p)) or f"manual-{p}"
                c.execute("INSERT INTO apps(container_id,name,net,ports,source,state,discovered_at) "
                          "VALUES(?,?,?,?,?,?,?) ON CONFLICT(container_id,name) DO UPDATE SET "
                          "ports=excluded.ports, source=excluded.source, discovered_at=excluded.discovered_at",
                          (f"manual:{p}", nm, "manual", json.dumps([p]), "manual", "manual", now))
                added += 1
    finally:
        c.close()
    return {"success": True, "added": added, "skipped": skipped,
            "skipped_ports": skipped_ports, "invalid": invalid}


def _do_discover():
    """同步主体：UGOS 登录 + 逐容器发现 + host 容器 UID 归位（2-3 分钟级），只在线程池跑。"""
    ug = get_cfg("ugreen")
    if not ug:
        return JSONResponse({"success": False, "error": "ugreen not configured"}, status_code=400)
    try:
        c = UgosClient(ug["base"])
        c.login(ug["user"], ug["cred"])
        svc = DiscoverService(UgosDocker(c), ContainerExec(c))
        res = svc.run()
        # 发现层补全（docs/34）：unknown 容器 UID 归位 → source=host-container
        relocate_info = {}
        try:
            from discover.host_probe import host_listening_ports
            from discover.relocate import relocate
            hp = host_listening_ports(force=True)
            if hp.get("ok") and hp.get("port_uid"):
                ex = ContainerExec(c)
                relocate_info = relocate(hp["port_uid"], exec_get_uid=lambda cid: _exec_uid(ex, cid))
        except Exception as e:  # noqa: BLE001
            relocate_info = {"error": str(e)[:160]}
        return {"success": True, "count": res["count"], "sources": res["sources"],
                "relocated": relocate_info.get("relocated", [])}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"success": False, "error": str(e)[:240]}, status_code=502)


def _exec_uid(ex, container_id: str):
    from discover.relocate import UID_CMD
    r = ex.run(container_id, UID_CMD, timeout=10)
    out = (r.get("output") or "").strip()
    return int(out) if out.isdigit() else None


@router.post("/discover/run")
async def run_discover():
    # P1 修复（2026-10-31）：此路由曾把 2-3 分钟的同步发现直接跑在事件循环里，
    # 堵死整个 uvicorn（外部请求 20s 超时、完成瞬间日志集中涌出）。下放线程池。
    import anyio.to_thread
    return await anyio.to_thread.run_sync(_do_discover)

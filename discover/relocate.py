#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""host 网络容器端口归位（docs/34 发现层补全）。

对 apps 表 source=unknown 的容器（portMapping 空、容器内 fd 扫描失败的），
用「主进程 UID 匹配」把宿主 LISTEN 端口归位回具体容器：
  - 宿主 LISTEN 全集（host_probe，含 socket uid 列）
  - 每个候选容器 exec 读 /proc/1/status 的 Uid（容器内 pid 1 即主进程）
  - uid 唯一命中的端口集 → 写回该容器行（ports + source=host-container）
  - 多容器同 uid 的端口 → 归候选池（web_probe / 人工纳管），不强行归属
SSH 归位（ss -tlnp + cgroup）在 SSH 通道可用时更精确，见 docs/34 §2.0；
本模块是容器 exec 路径的实现，SSH 不可达环境下作为首选。
"""
from __future__ import annotations

import json
import time
from typing import Dict, List, Optional

from store.db import connect

UID_CMD = "awk '/^Uid:/{print $2}' /proc/1/status 2>/dev/null | head -1"


def relocate(source_uid_map: Dict[int, Optional[int]],
             exec_get_uid=None,
             candidates: Optional[List[dict]] = None,
             persist: bool = True) -> dict:
    """把宿主 LISTEN 端口归位到 unknown 容器。

    source_uid_map: {port: uid}（host_probe 的 port_uid）
    exec_get_uid:   f(container_id) -> int|None（容器主进程 uid；None=exec 失败）
    candidates:     候选容器列表 [{"container_id","name"}]，缺省读 apps 表 source=unknown 行
    persist:        写回 apps 表
    返回 {"relocated":[{name,ports}], "ambiguous":[ports], "unresolved":[ports], "failed":[names]}
    """
    if candidates is None:
        c = connect()
        try:
            rows = c.execute("SELECT container_id,name FROM apps WHERE source='unknown' "
                             "AND container_id<>'' AND (ports='[]' OR ports='' OR ports IS NULL)"
                             ).fetchall()
        finally:
            c.close()
        candidates = [{"container_id": r["container_id"], "name": r["name"]} for r in rows]

    if exec_get_uid is None:
        def exec_get_uid(cid):
            from discover.container_exec import ContainerExec
            from ugreen.client import UgosClient
            from web.api.config import get_cfg
            ug = get_cfg("ugreen") or {}
            cli = UgosClient(ug["base"])
            cli.login(ug["user"], ug["cred"])
            ex = ContainerExec(cli)
            r = ex.run(cid, UID_CMD, timeout=10)
            out = (r.get("output") or "").strip()
            return int(out) if out.isdigit() else None

    # uid -> [容器]；容器 -> uid
    by_uid: Dict[int, List[dict]] = {}
    failed = []
    uids = {}
    for cand in candidates:
        cid = cand["container_id"]
        try:
            uid = exec_get_uid(cid)
        except Exception:  # noqa: BLE001
            uid = None
        uids[cid] = uid
        if uid is None:
            failed.append(cand["name"])
            continue
        by_uid.setdefault(uid, []).append(cand)

    relocated, ambiguous = [], []
    claimed: Dict[int, str] = {}
    for port, uid in sorted(source_uid_map.items()):
        if uid is None:
            ambiguous.append(port)
            continue
        cands = by_uid.get(uid) or []
        if len(cands) == 1:
            claimed[port] = cands[0]["name"]
        elif len(cands) > 1:
            ambiguous.append(port)  # 同 uid 多容器，无法唯一归属
        # uid 无容器匹配 → 宿主进程/系统端口，交 web_probe 候选池
    for name in {n for n in claimed.values()}:
        ports = sorted(p for p, n in claimed.items() if n == name)
        relocated.append({"name": name, "ports": ports})

    if persist and relocated:
        c = connect()
        try:
            with c:
                for item in relocated:
                    c.execute("UPDATE apps SET ports=?, source='host-container', discovered_at=? "
                              "WHERE name=? AND source='unknown'",
                              (json.dumps(item["ports"]), int(time.time()), item["name"]))
        finally:
            c.close()

    unresolved = sorted(p for p in source_uid_map if p not in claimed and p not in ambiguous)
    return {"relocated": relocated, "ambiguous": sorted(set(ambiguous)),
            "unresolved": unresolved, "failed": sorted(set(failed))}

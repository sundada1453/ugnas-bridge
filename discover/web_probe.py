#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""未纳管应用候选探测（docs/34 发现层补全）：LISTEN 端口 HTTP title 识别。

边界（硬规则）：
- 无 HTTP 响应的端口一律不产出候选（避免铺垃圾卡）；
- 系统端口黑名单 + 基础设施特征 title 降权过滤；
- 已纳管/已忽略端口由调用方排除。
"""
from __future__ import annotations

import html
import re
import ssl
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from typing import Dict, List, Optional

# 常见非 Web/系统服务端口（docs/34 §2.1；实测「无 HTTP 响应」清单为准的补充）
SYSTEM_PORTS = {21, 22, 23, 25, 53, 111, 123, 137, 138, 139, 161, 389, 445, 465, 514,
                587, 631, 873, 1080, 2049, 3306, 3389, 5353, 5432, 5433, 5900, 5901,
                6379, 6380, 8080, 9000, 11211, 27017, 50000}
# 基础设施特征（命中则降权标记 infra）
INFRA_TITLE = re.compile(r"minidlna|nginx|apache|lighttpd|iis|welcome to|index of|it works", re.I)
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.I | re.S)

_CTX = ssl.create_default_context()
_CTX.check_hostname = False
_CTX.verify_mode = ssl.CERT_NONE


def parse_title(body: str) -> str:
    m = _TITLE.search(body or "")
    if not m:
        return ""
    t = html.unescape(re.sub(r"\s+", " ", m.group(1))).strip()
    return t[:60]


def probe_port(host: str, port: int, timeout: float = 3.0) -> Optional[dict]:
    """单端口 http/https 各试一次；无 HTTP 响应返回 None。"""
    err = None
    for scheme in ("http", "https"):
        try:
            req = urllib.request.Request(f"{scheme}://{host}:{port}/",
                                         headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
                body = r.read(30000).decode("utf-8", "ignore")
                title = parse_title(body)
                return {"port": port, "scheme": scheme, "status": r.status,
                        "title": title, "infra": bool(INFRA_TITLE.search(title))}
        except Exception as e:  # noqa: BLE001
            err = e
    return None


def probe_candidates(host: str, ports: List[int], timeout: float = 3.0,
                     workers: int = 16, force: bool = False) -> List[dict]:
    """并发探测端口集，返回 Web 候选（含 infra 标记；调用方决定是否展示）。"""
    ports = [p for p in ports if p not in SYSTEM_PORTS]
    if not ports:
        return []
    with ThreadPoolExecutor(workers) as ex:
        out = [r for r in ex.map(lambda p: probe_port(host, p, timeout), ports) if r]
    return sorted(out, key=lambda x: x["port"])


# ---------- 忽略记忆（ignored_candidates 表） ----------

def ignored_ports() -> set:
    from store.db import connect
    c = connect()
    try:
        try:
            return {int(r["port"]) for r in c.execute("SELECT port FROM ignored_candidates")}
        except Exception:  # noqa: BLE001  # migration 未跑时
            return set()
    finally:
        c.close()


def ignore_port(port: int, reason: str = "user") -> None:
    from store.db import connect
    c = connect()
    try:
        with c:
            c.execute("INSERT OR REPLACE INTO ignored_candidates(port,reason,ts) VALUES(?,?,?)",
                      (int(port), reason, int(time.time())))
    finally:
        c.close()

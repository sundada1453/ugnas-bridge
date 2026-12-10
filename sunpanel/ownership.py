#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""卡片归属判定（v2.0.1 归属重构）：URL 签名，取代「卡名前缀 + 遗产保护池」。

规则（用户拍板）：
- 一张卡归本桥托管（managed）当且仅当它的 URL 指向本实例的对外地址
  `<UGNAS_BRIDGE_BASE>/open/<port>`（即本桥的免登录跳转入口）。
- 是 → managed：参与四态同步，可被本桥创建/更新/清理。
- 否 → unmanaged：一律不进四态、不删不动（包括 v1 时代的卡、用户原生卡 gb-*、无 onlyName 的卡）。
- 身份依据是 host:port + 路径形态；`?k=` 口令仅在双方都提供时做一致性标注（key_stale），
  不作为归属依据——host:port 已唯一确定本实例，避免密钥轮换误伤存量托管卡。

v1 遗产的 26 张 ugnas-* 卡 URL 就是本桥 open 地址，天然被此规则覆盖，无需名单。
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse, parse_qs

from sunpanel.diff import Card

_OPEN_PATH = re.compile(r"^/open/(\d+)/?$")


def parse_open_url(url: str) -> Optional[int]:
    """URL 形如 /open/<digits> 时返回端口，否则 None。"""
    try:
        path = urlparse(str(url or "")).path
        m = _OPEN_PATH.match(path)
        return int(m.group(1)) if m else None
    except Exception:  # noqa: BLE001
        return None


def _hostport(url: str) -> Tuple[str, int]:
    p = urlparse(str(url or ""))
    host = (p.hostname or "").lower()
    if p.port:
        return host, int(p.port)
    # 未显式带端口：http 默认 80，https 默认 443
    return host, (443 if (p.scheme or "http").lower() == "https" else 80)


def classify_url(url: str, bridge_base: str, key: str = "") -> Dict:
    """判定单条 URL 的归属。返回 {managed, port, key_stale, reason}。"""
    port = parse_open_url(url)
    if port is None:
        return {"managed": False, "port": 0, "key_stale": False, "reason": "URL 非 /open/<端口> 形态"}
    if not bridge_base:
        return {"managed": False, "port": port, "key_stale": False, "reason": "未配置本桥对外地址"}
    try:
        bh, bp = _hostport(bridge_base)
    except Exception:  # noqa: BLE001
        return {"managed": False, "port": port, "key_stale": False, "reason": "本桥对外地址不可解析"}
    ch, cp = _hostport(url)
    if ch != bh or cp != bp:
        return {"managed": False, "port": port, "key_stale": False,
                "reason": f"URL 指向 {ch}:{cp}，非本桥 {bh}:{bp}"}
    stale = False
    if key:
        qk = (parse_qs(urlparse(str(url or "")).query).get("k") or [""])[0]
        if qk and qk != key:
            stale = True  # 口令不一致仅标注，不改变归属
    return {"managed": True, "port": port, "key_stale": stale, "reason": ""}


def classify_items(items: List[dict], bridge_base: str, key: str = "") -> Tuple[List[Card], List[dict]]:
    """面板卡片清单 → (managed 卡列表, unmanaged 明细列表)。

    managed 额外要求 onlyName 非空：OpenAPI item/update、删除都按 onlyName 定位，
    无唯一标识的卡无法安全操作，归入 unmanaged（reason 说明）。
    """
    managed: List[Card] = []
    unmanaged: List[dict] = []
    for it in items:
        on = str(it.get("onlyName") or it.get("only_name") or "").strip()
        title = str(it.get("title") or "")
        url = str(it.get("url") or "")
        cls = classify_url(url, bridge_base, key)
        icon = it.get("icon")
        if isinstance(icon, dict):
            icon_src = str(icon.get("src") or "")
        else:
            icon_src = str(it.get("iconUrl") or "")
        if not cls["managed"]:
            if on.startswith("ugnas-bm-"):
                reason = "书签卡（书签同步管理，原始 URL，不参与应用四态）"
            else:
                reason = cls["reason"]
            unmanaged.append({"only_name": on, "title": title, "port": cls["port"],
                              "reason": reason, "url_host": (_hostport(url)[0] + ":" + str(_hostport(url)[1]))
                              if _hostport(url)[0] else ""})
            continue
        if not on:
            unmanaged.append({"only_name": "", "title": title, "port": cls["port"],
                              "reason": "指向本桥但无唯一标识（onlyName 为空），无法安全同步", "url_host": ""})
            continue
        managed.append(Card(on, int(cls["port"]), title=title, icon=icon_src,
                            group_id=str(it.get("itemGroupID") or ""), url=url,
                            lan_url=str(it.get("lanUrl") or "")))
    return managed, unmanaged

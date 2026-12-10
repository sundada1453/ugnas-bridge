#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""卡片枚举（Sun-Panel 2.0.2 适配）：官方 OpenAPI 按 onlyName 精确取，不碰内部接口。

背景
----
v2.0.x 的卡片枚举走 Sun-Panel 非官方内部接口
`POST /api/panel/itemIconGroup/getList` + `/api/panel/itemIcon/getListByGroupId`。
Sun-Panel 2.0.2 起实测这两条路返回 404「Not Found」，四态同步直接瘫痪：
`面板卡片枚举失败: list_groups: Expecting value: line 1 column 1 (char 0)`。

改法
----
面板没有「列出全部卡片」的官方接口，但桥只管理自己建的 `ugnas-<port>` 卡，
候选集可以自己算：
    候选 = 发现到的应用端口 ∪ 手动绑定端口 ∪ 本地 cards 表端口
逐个 `POST /openapi/v1/item/getInfoByOnlyName` 校验存在性，命中即转成
面板条目形状（onlyName/title/iconUrl/itemGroupID/url/lanUrl），交给既有
`sunpanel/ownership.classify_items()` 继续做归属分类。

好处：只用官方契约，面板再升级也不受影响；本地 cards 表参与候选，等于自愈。
代价：看不到「不在候选集里」的外来卡 —— 这些本就不归桥管。
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

ONLY_NAME_RE = re.compile(r"^ugnas-(\d+)$")


def candidate_names(ports: Iterable[int]) -> List[str]:
    """端口集合 → 合法的 ugnas-<port> onlyName 列表（去重、升序）。"""
    out = set()
    for p in ports:
        try:
            n = int(p)
        except (TypeError, ValueError):
            continue
        if n > 0:
            out.add(f"ugnas-{n}")
    return sorted(out)


def item_from_payload(only_name: str, payload: Dict) -> Optional[Dict]:
    """`item/getInfoByOnlyName` 的 data → 面板条目形状；端口取不到则视为无效。"""
    if not payload:
        return None
    port = 0
    m = ONLY_NAME_RE.match(str(only_name))
    if m:
        port = int(m.group(1))
    else:
        try:
            port = int(str(payload.get("url") or "").rstrip("/").split("/")[-1].split("?")[0])
        except Exception:  # noqa: BLE001
            port = 0
    if not port:
        return None
    item = {
        "onlyName": only_name,
        "title": payload.get("title") or "",
        "iconUrl": payload.get("iconUrl") or "",
        "itemGroupID": payload.get("itemGroupID") or 0,
        "url": payload.get("url") or "",
        "lanUrl": payload.get("lanUrl") or "",
        "_port": port,
    }
    if payload.get("id"):
        item["id"] = payload.get("id")
    return item


def enumerate_items(client, names: Iterable[str]) -> Tuple[List[Dict], Dict]:
    """逐个 onlyName 调官方 OpenAPI；返回 (items, meta)。

    client 只需实现 get_card(only_name) -> dict | None。
    任何一次查询报错即 meta.healthy=False，上层回退本地快照，避免拿残缺数据做写入判定。
    """
    items: List[Dict] = []
    missing: List[str] = []
    errors: List[str] = []
    names = list(names)
    for on in names:
        try:
            payload = client.get_card(on)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{on}: {type(e).__name__} {str(e)[:120]}")
            continue
        if not payload:
            missing.append(on)
            continue
        it = item_from_payload(on, payload)
        if it is None:
            errors.append(f"{on}: 无法确定端口")
            continue
        items.append(it)

    meta = {
        "enumerator": "openapi",
        "checked": len(names),
        "found": len(items),
        "missing": missing,
        "errors": errors,
        # 候选集为空（还没跑发现）是正常态，不算失败
        "healthy": not errors,
    }
    return items, meta

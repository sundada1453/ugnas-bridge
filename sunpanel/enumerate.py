#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""卡片枚举（v2.0.2 适配）：用官方 OpenAPI 按 onlyName 精确取，不碰内部接口。

背景
----
v2.0.1 的卡片枚举走 Sun-Panel 非官方内部接口
`POST /api/panel/itemIconGroup/getList` + `/api/panel/itemIcon/getListByGroupId`。
Sun-Panel 2.0.2 起这两条路在实测实例上不可用（返回 404 / 非 JSON），
四态同步直接瘫痪：`面板卡片枚举失败: list_groups: Expecting value: ...`。

改法
----
面板没有「列出全部卡片」的官方接口，但桥本来就只管理自己建的 `ugnas-<port>` 卡，
所以候选集可以自己算出来：
    候选 = 发现到的应用端口 ∪ 本地 cards 表里的端口 ∪ v1 遗产端口
逐个 `POST /openapi/v1/item/getInfoByOnlyName` 校验存在性。
好处：只用官方契约，面板再升级也不受影响；代价：看不到「不在候选集里」的外来卡，
这些卡反正也不归桥管（v2.0.1 的 onlyName 白名单同样跳过它们）。
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional, Tuple

from sunpanel.diff import Card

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


def card_from_payload(only_name: str, payload: Dict) -> Optional[Card]:
    """OpenAPI 的 item/getInfoByOnlyName.data → Card；端口从 onlyName 取，取不到再从 url 猜。"""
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
    return Card(
        only_name=only_name,
        port=port,
        title=payload.get("title") or "",
        icon=payload.get("iconUrl") or "",
        group_id=str(payload.get("itemGroupID") or ""),
        url=payload.get("url") or "",
        lan_url=payload.get("lanUrl") or "",
    )


def enumerate_cards(client, names: Iterable[str]) -> Tuple[List[Card], Dict]:
    """逐个 onlyName 调官方 OpenAPI 查询。

    返回 (cards, meta)；meta 里记录检查数、命中数、缺失名单、错误，
    供前端展示「数据源：面板（官方接口）」和排障。
    client 只需实现 get_card(only_name) -> dict | None。
    """
    cards: List[Card] = []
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
        c = card_from_payload(on, payload)
        if c is None:
            errors.append(f"{on}: 无法确定端口")
            continue
        cards.append(c)

    # 有任何查询报错即视为不健康，交给上层回退本地快照；候选集为空是正常态（还没有发现结果）
    meta = {
        "enumerator": "openapi",
        "checked": len(names),
        "found": len(cards),
        "missing": missing,
        "errors": errors,
        "healthy": not errors,
    }
    return cards, meta

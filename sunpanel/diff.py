#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""四态+unknown diff 引擎（F3-2，v2.0.1 语义收紧版）

匹配键：URL 签名归属（sunpanel/ownership.py）后的端口。
状态：
  new      发现结果未命中任何既有卡片
  update   命中卡片但 title/icon/group 有差异
  same     命中且字段一致（含任一层活证据/手动绑定）
  expired  既有卡片未命中发现，且【端口三层证据全部判死】+【发现层确认应用不存在】
  unknown  证据不足：既无活证据、又不满足 expired 双条件 —— 默认跳过，UI 标黄等人工确认，绝不静默判死

三层端口证据：
  L1 发现层   apps 表中 running 容器的端口
  L2 宿主探测 host_probe 读到的宿主 LISTEN 端口
  L3 健康层   health 表 up=1 的端口
expired 的第二条件「发现层确认不存在」= apps 表里存在该端口的非 running 容器记录
（正向死亡证据）。仅凭三层缺位不足以判死（L1 有漏报史，见 docs/27）。

顺序：new → update → expired → unknown → same（需决策的排前，无变化沉底）。
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

STATE_ORDER = ("new", "update", "expired", "unknown", "same")
RUNNING_STATES = {"running"}


def only_name(port: int) -> str:
    return f"ugnas-{port}"


@dataclass
class Card:
    only_name: str
    port: int
    title: str = ""
    icon: str = ""
    group_id: str = ""
    url: str = ""
    lan_url: str = ""


@dataclass
class DiscoveredApp:
    name: str
    port: int
    source: str = "portMapping"
    icon: str = ""
    group_id: str = ""

    @property
    def only_name(self) -> str:
        return only_name(self.port)


@dataclass
class Evidence:
    """三层端口证据集合。live 命中即 same；dead_confirmed 是发现层正向死亡证据。

    host_probe_at：L2 宿主探测的证据时间戳（unix 秒，0=未知），随 same 的
    reason 展示（QA P1-3：证据时间可见，防止旧缓存误导人工确认）。
    """
    live_ports: Set[int] = field(default_factory=set)
    dead_confirmed_ports: Set[int] = field(default_factory=set)
    host_probe_ok: bool = False
    host_probe_error: str = ""
    host_probe_at: float = 0.0

    def live_reason(self, port: int) -> str:
        ts = ""
        if self.host_probe_at:
            ts = " @ " + time.strftime("%m-%d %H:%M:%S", time.localtime(self.host_probe_at))
        return f"alive evidence (discovery/host-probe/health/manual{ts})"


@dataclass
class DiffRow:
    state: str
    only_name: str
    port: int
    title: str
    old: Dict[str, str] = field(default_factory=dict)
    new: Dict[str, str] = field(default_factory=dict)
    changes: List[str] = field(default_factory=list)
    reason: str = ""


def _diff_fields(card: Card, app: DiscoveredApp) -> List[str]:
    ch = []
    if (card.title or "") != (app.name or ""):
        ch.append("title")
    if app.icon and (card.icon or "") != app.icon:
        ch.append("icon")
    if app.group_id and (card.group_id or "") != app.group_id:
        ch.append("group")
    return ch


def diff(discovered: Iterable[DiscoveredApp], cards: Iterable[Card],
         manual_ports: Optional[Iterable[int]] = None,
         evidence: Optional[Evidence] = None) -> List[DiffRow]:
    """返回状态行列表。evidence 缺省时手工绑定池进 live，其余卡片一律 unknown（绝不判死）。"""
    ev = evidence or Evidence()
    live = set(ev.live_ports)
    for p in (manual_ports or []):
        live.add(int(p))
    dead = set(ev.dead_confirmed_ports)
    by_port: Dict[int, DiscoveredApp] = {a.port: a for a in discovered if a.port}
    cards_by_port: Dict[int, Card] = {c.port: c for c in cards}

    rows: List[DiffRow] = []

    # 发现侧：命中卡片 -> update/same；未命中 -> new
    for port, app in by_port.items():
        card = cards_by_port.get(port)
        if card is None:
            rows.append(DiffRow("new", app.only_name, port, app.name,
                                new={"title": app.name, "icon": app.icon, "group": app.group_id},
                                reason="no existing card"))
        else:
            ch = _diff_fields(card, app)
            if ch:
                rows.append(DiffRow("update", card.only_name, port, app.name,
                                    old={"title": card.title, "icon": card.icon, "group": card.group_id},
                                    new={"title": app.name, "icon": app.icon or card.icon,
                                         "group": app.group_id or card.group_id},
                                    changes=ch, reason="fields differ: " + ",".join(ch)))
            else:
                rows.append(DiffRow("same", card.only_name, port, card.title or app.name,
                                    reason="identical"))

    # 卡片侧：未命中发现 -> 按证据分档，证据不足一律 unknown
    for port, card in cards_by_port.items():
        if port in by_port:
            continue
        if port in live:
            reason = "manual/host-service binding" if port in (manual_ports or []) else ev.live_reason(port)
            rows.append(DiffRow("same", card.only_name, port, card.title, reason=reason))
        elif port in dead:
            # 双条件：三层证据全死 + 发现层确认应用不存在（非 running 容器仍持有该端口）
            rows.append(DiffRow("expired", card.only_name, port, card.title,
                                old={"title": card.title, "url": card.url},
                                reason="dead on all layers + discovery confirms app not running"))
        else:
            miss = []
            if not ev.host_probe_ok:
                miss.append("host_probe 不可用")
            rows.append(DiffRow("unknown", card.only_name, port, card.title,
                                old={"title": card.title, "url": card.url},
                                reason=("证据不足，不判死（" + ("；".join(miss) + "；" if miss else "")
                                        + "无活证据亦无发现层死亡确认，请人工确认）")))

    rows.sort(key=lambda r: (STATE_ORDER.index(r.state), r.port))
    return rows


def summarize(rows: List[DiffRow]) -> Dict[str, int]:
    out = {s: 0 for s in STATE_ORDER}
    for r in rows:
        out[r.state] = out.get(r.state, 0) + 1
    return out

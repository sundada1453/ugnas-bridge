#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""F3-2 四态+unknown diff 单元测试（归属重构版：证据语义收紧）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sunpanel.diff import Card, DiscoveredApp, Evidence, diff, summarize  # noqa: E402


def _cards():
    return [
        Card("ugnas-5244", 5244, title="openlist", icon="openlist", group_id="13"),
        Card("ugnas-8097", 8097, title="Emby", icon="emby", group_id="13"),
        Card("ugnas-7050", 7050, title="alist-old", icon="alist", group_id="13"),
        Card("ugnas-9208", 9208, title="mdc"),       # 发现层确认不存在（exited 容器仍登记）
        Card("ugnas-9820", 9820, title="cc-connect"),  # 无任何证据 -> unknown
        Card("ugnas-6080", 6080, title="vnc"),       # 手动/宿主
    ]


def _apps():
    return [
        DiscoveredApp("openlist", 5244, icon="openlist", group_id="13"),
        DiscoveredApp("Emby", 8097, icon="emby", group_id="13"),
        DiscoveredApp("alist", 7050, icon="alist", group_id="13"),
        DiscoveredApp("sub2api", 8080, icon="", group_id="13"),  # 新
    ]


def test_four_states():
    ev = Evidence(live_ports={6080}, dead_confirmed_ports={9208},
                  host_probe_ok=True)
    rows = diff(_apps(), _cards(), evidence=ev)
    s = summarize(rows)
    # 6080 在 evidence.live（原 manual 池）→ same；9208 双条件 → expired；9820 证据不足 → unknown
    assert s == {"new": 1, "update": 1, "expired": 1, "unknown": 1, "same": 3}, s
    assert [r.state for r in rows] == ["new", "update", "expired", "unknown", "same", "same", "same"]
    up = [r for r in rows if r.state == "update"][0]
    assert up.changes == ["title"], up.changes
    exp = [r for r in rows if r.state == "expired"][0]
    assert exp.port == 9208
    unk = [r for r in rows if r.state == "unknown"][0]
    assert unk.port == 9820 and "不判死" in unk.reason, unk.reason
    new = [r for r in rows if r.state == "new"][0]
    assert new.only_name == "ugnas-8080"
    print("test_four_states PASS", s)


def test_manual_pool_not_expired():
    """manual_ports 兼容参数：手动绑定端口进活证据池 → same。"""
    rows = diff([], [Card("ugnas-6080", 6080, title="vnc")], manual_ports=[6080])
    assert len(rows) == 1 and rows[0].state == "same", rows
    print("test_manual_pool_not_expired PASS")


def test_host_port_not_expired():
    """P0 回归：host 网络容器端口不在发现集时，宿主 TCP 探测确认活端口 -> same。"""
    ev = Evidence(live_ports={8080}, host_probe_ok=True)
    rows = diff([], [Card("ugnas-8080", 8080, title="sub2api", group_id="13")], evidence=ev)
    assert len(rows) == 1 and rows[0].state == "same", rows
    print("test_host_port_not_expired PASS")


def test_unknown_not_expired():
    """归属重构核心回归：三层证据缺位但无发现层死亡确认 → unknown，绝不静默判死。"""
    ev = Evidence(live_ports=set(), dead_confirmed_ports=set(), host_probe_ok=True)
    rows = diff([], [Card("ugnas-9820", 9820, title="cc-connect")], evidence=ev)
    assert len(rows) == 1 and rows[0].state == "unknown", rows
    print("test_unknown_not_expired PASS")


def test_expired_requires_all_dead():
    """expired 双条件回归：dead_confirmed 在但端口仍被宿主监听（活证据）→ 不得判死。"""
    ev = Evidence(live_ports={9208}, dead_confirmed_ports={9208}, host_probe_ok=True)
    rows = diff([], [Card("ugnas-9208", 9208, title="mdc")], evidence=ev)
    assert rows[0].state == "same", rows
    print("test_expired_requires_all_dead PASS")


def test_host_probe_down_unknown():
    """L2 不可用（如跳板容器失联）→ 证据链不完整 → unknown，并在 reason 提示。"""
    ev = Evidence(live_ports=set(), dead_confirmed_ports=set(), host_probe_ok=False,
                  host_probe_error="tailscale: exec failed")
    rows = diff([], [Card("ugnas-9820", 9820, title="cc-connect")], evidence=ev)
    assert rows[0].state == "unknown" and "host_probe" in rows[0].reason, rows
    print("test_host_probe_down_unknown PASS")


def test_empty():
    assert summarize(diff([], [])) == {"new": 0, "update": 0, "expired": 0, "unknown": 0, "same": 0}
    print("test_empty PASS")


if __name__ == "__main__":
    test_four_states()
    test_manual_pool_not_expired()
    test_host_port_not_expired()
    test_unknown_not_expired()
    test_expired_requires_all_dead()
    test_host_probe_down_unknown()
    test_empty()

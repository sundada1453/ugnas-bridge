#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一键补图标逻辑单测（假 CDN/favicon/客户端，不走网络）：
- 只写 iconUrl 字段，不碰标题/URL/分组；
- 已有图标的卡不动；未命中的进 unmatched 清单。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sunpanel.icon import resolve  # noqa: E402


class FakeClient:
    def __init__(self):
        self.updates = []

    def update_item(self, on, **kw):
        self.updates.append((on, kw))
        return True


def _run_fix(cards, cdn_hits, favicons, icon_base="http://b:8770"):
    """复刻 sync.fix-icons 的逐卡决策（与路由同一 resolve 调用形态）。"""
    cli = FakeClient()
    updated, unmatched = [], []
    for c in cards:
        if c["icon"]:
            continue
        icon_url, source = resolve(c["title"], c["port"],
                                   cdn_exists=lambda s: s in cdn_hits,
                                   favicon_fetch=lambda p: favicons.get(p),
                                   cache_dir="/tmp/iconcache_fix",
                                   public_base=icon_base)
        if not icon_url:
            unmatched.append(c["only_name"])
            continue
        cli.update_item(c["only_name"], iconUrl=icon_url)
        updated.append((c["only_name"], icon_url, source))
    return cli, updated, unmatched


def test_dashboard_hit_writes_icon_only():
    cli, updated, unmatched = _run_fix(
        [{"only_name": "ugnas-8097", "title": "Emby", "port": 8097, "icon": ""}],
        cdn_hits={"emby"}, favicons={})
    assert cli.updates == [("ugnas-8097", {"iconUrl": "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/emby.svg"})]
    assert cli.updates[0][1].keys() == {"iconUrl"}  # 只写 icon 字段
    assert updated[0][2] == "dashboard" and not unmatched
    print("test_dashboard_hit_writes_icon_only PASS")


def test_favicon_fallback_public_url():
    cli, updated, unmatched = _run_fix(
        [{"only_name": "ugnas-1234", "title": "unknown-app", "port": 1234, "icon": ""}],
        cdn_hits=set(), favicons={1234: b"PNGDATA"})
    assert updated[0][1] == "http://b:8770/icons/app-1234.png", updated
    assert updated[0][2] == "favicon" and os.path.exists("/tmp/iconcache_fix/app-1234.png")
    print("test_favicon_fallback_public_url PASS")


def test_existing_icon_and_unmatched():
    cards = [
        {"only_name": "ugnas-1", "title": "has-icon", "port": 1, "icon": "http://x/i.png"},
        {"only_name": "ugnas-2", "title": "zzz-no-hit", "port": 2, "icon": ""},
    ]
    cli, updated, unmatched = _run_fix(cards, cdn_hits=set(), favicons={})
    assert cli.updates == []  # 已有图标不动
    assert updated == [] and unmatched == ["ugnas-2"]
    print("test_existing_icon_and_unmatched PASS")


if __name__ == "__main__":
    test_dashboard_hit_writes_icon_only()
    test_favicon_fallback_public_url()
    test_existing_icon_and_unmatched()

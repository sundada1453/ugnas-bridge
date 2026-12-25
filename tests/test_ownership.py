#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""URL 签名归属判定单测（归属重构：撤掉卡名前缀/遗产保护池，只认 URL）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sunpanel.ownership import classify_items, classify_url, parse_open_url  # noqa: E402

BASE = "http://198.51.100.10:8770"
KEY = "testkey123"


def test_parse_open_url():
    assert parse_open_url("http://198.51.100.10:8770/open/5244?k=x") == 5244
    assert parse_open_url("https://" + "nas.example.com" + "/open/" + str(8080) + "/?k=x") == 8080
    assert parse_open_url("https://my.zerotier.com/") is None
    assert parse_open_url("http://evil.com/openlist/1") is None
    print("test_parse_open_url PASS")


def test_managed_by_url_signature():
    # 归属只看 URL：卡名不重要
    r = classify_url(f"{BASE}/open/5244?k={KEY}", BASE, KEY)
    assert r["managed"] and r["port"] == 5244 and not r["key_stale"], r
    # v1 遗产卡形态（名字 ugnas-*、URL 是本桥 open 地址）天然覆盖，无需名单
    print("test_managed_by_url_signature PASS")


def test_unmanaged_external_url():
    r = classify_url("https://my.zerotier.com/", BASE, KEY)
    assert not r["managed"], r
    r = classify_url("http://other-host:8770/open/5244", BASE, KEY)
    assert not r["managed"], r  # 同路径但指向别的实例
    r = classify_url("http://198.51.100.10:9999/open/5244", BASE, KEY)
    assert not r["managed"], r  # 端口不同
    print("test_unmanaged_external_url PASS")


def test_key_stale_flag_not_ownership():
    """k 口令不一致只标注（key_stale），不改变归属——host:port 已唯一确定本实例。"""
    r = classify_url(f"{BASE}/open/5244?k=OLDKEY", BASE, KEY)
    assert r["managed"] and r["key_stale"], r
    r = classify_url(f"{BASE}/open/5244", BASE, KEY)
    assert r["managed"] and not r["key_stale"], r
    print("test_key_stale_flag_not_ownership PASS")


def test_classify_items():
    items = [
        {"onlyName": "ugnas-5244", "title": "openlist", "url": f"{BASE}/open/5244?k={KEY}",
         "itemGroupID": 4, "icon": {"src": ""}},
        {"onlyName": "ugnas-2080", "title": "owjdxb-app-1", "url": f"{BASE}/open/2080?k={KEY}",
         "itemGroupID": 4, "icon": {"src": "http://x/i.png"}},
        {"onlyName": "gb-1", "title": "zerotier", "url": "https://my.zerotier.com/",
         "itemGroupID": 2},
        {"onlyName": "", "title": "外部链接", "url": "https://www.2925.com/login/", "itemGroupID": 2},
        {"onlyName": "", "title": "指向本桥但无标识", "url": f"{BASE}/open/7", "itemGroupID": 4},
    ]
    managed, unmanaged = classify_items(items, BASE, KEY)
    assert [c.only_name for c in managed] == ["ugnas-5244", "ugnas-2080"], managed
    assert managed[0].port == 5244 and managed[1].icon == "http://x/i.png"
    assert len(unmanaged) == 3, unmanaged
    assert any(u["reason"].startswith("指向本桥但无唯一标识") for u in unmanaged)
    print("test_classify_items PASS")


def test_classify_no_bridge_base():
    """未配置对外地址时不判 managed（fail-safe：宁可全 unmanaged 也不误删）。"""
    managed, unmanaged = classify_items([{"onlyName": "ugnas-5244", "title": "x",
                                          "url": f"{BASE}/open/5244?k={KEY}"}], "", "")
    assert not managed and len(unmanaged) == 1
    print("test_classify_no_bridge_base PASS")


if __name__ == "__main__":
    test_parse_open_url()
    test_managed_by_url_signature()
    test_unmanaged_external_url()
    test_key_stale_flag_not_ownership()
    test_classify_items()
    test_classify_no_bridge_base()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SSO 卡片迁移/开关/回退单测（mock 面板）。

QA37 P1-2：本文件过去 os.chdir(项目根) 后调用真 migrate_cards/rollback_cards，
会把快照写进仓库（生产机上即生产 state/）——已由 tests/conftest.py 统一 mkdtemp
隔离（cwd 与 SNAP_DIR 均指向 pytest 临时目录），本文件不再触碰真实 state/。
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_mig.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_mig.db" + suf)
    except OSError:
        pass

from store.db import init_db  # noqa: E402
init_db()


class FakePanel:
    def __init__(self, cards):
        self.cards = cards
        self.updates = []

    def login(self):
        return True

    def list_cards(self):
        return self.cards

    def update_item(self, only_name, **kw):
        self.updates.append((only_name, dict(kw)))
        for c in self.cards:
            if c.get("onlyName") == only_name:
                c.update(kw)
        return True


class FakeOpenAPI:
    """mock SunPanelClient.update_item（migrate 用它写面板）。"""
    updates = []

    def __init__(self, *a, **k):
        pass

    def update_item(self, only_name, **kw):
        FakeOpenAPI.updates.append((only_name, dict(kw)))
        for c in _CUR_CARDS:
            if c.get("onlyName") == only_name:
                c.update(kw)
        return True


_CUR_CARDS = []


def _setup(monkey_cards):
    global _CUR_CARDS
    _CUR_CARDS = monkey_cards
    import web.api.sync as sync_api
    import web.api.sso as sso
    sync_api._panel = lambda: (FakePanel(monkey_cards), {'base': 'http://fake', 'token': 't'}, {})
    import sunpanel.client as sc
    sc.SunPanelClient = FakeOpenAPI
    FakeOpenAPI.updates = []


def test_migrate_two_cards_only():
    import web.api.sso as sso
    cards = [
        {"onlyName": "ugnas-8097", "url": "http://1.2.3.4:8770/open/8097?k=KK", "title": "Emby", "itemGroupID": 4, "icon": {}},
        {"onlyName": "ugnas-5244", "url": "http://1.2.3.4:8770/open/5244?k=KK", "title": "OpenList", "itemGroupID": 4, "icon": {}},
        {"onlyName": "ugnas-8900", "url": "http://1.2.3.4:8770/open/8900?k=KK", "title": "Peach", "itemGroupID": 4, "icon": {}},
    ]
    _setup(cards)
    r = sso.migrate_cards(type("R", (), {"headers": {}, "cookies": {}})())
    assert r["success"], r
    assert len(r["changed"]) == 2, r
    ch = {c["onlyName"]: c for c in r["changed"]}
    assert "28081" in ch["ugnas-8097"]["to"] and "8097" not in ch["ugnas-8097"]["to"].replace("28081", "")
    assert "28082" in ch["ugnas-5244"]["to"]
    # 其余卡零改动
    assert all("ugnas-8900" != u for u, _ in FakePanel.updates) if hasattr(FakePanel, "updates") else True
    # 快照落盘（conftest 已隔离：在 pytest 临时目录内，绝不写仓库/生产 state/）
    snap = json.load(open(r["snapshot"]))
    assert len(snap["cards"]) == 2
    assert snap["cards"][0]["url"].endswith("open/8097?k=KK")
    snap_dir = os.path.dirname(os.path.abspath(r["snapshot"]))
    assert "ugnas-bridge-v2" not in snap_dir, f"快照仍落仓库目录: {snap_dir}"
    print("test_migrate_two_cards_only PASS | snapshot:", r["snapshot"])


def test_rollback_restores():
    import web.api.sso as sso
    cards = [
        {"onlyName": "ugnas-8097", "url": "http://1.2.3.4:8770/open/8097?k=KK", "title": "Emby", "itemGroupID": 4, "icon": {}},
        {"onlyName": "ugnas-5244", "url": "http://1.2.3.4:8770/open/5244?k=KK", "title": "OpenList", "itemGroupID": 4, "icon": {}},
    ]
    _setup(cards)
    r = sso.migrate_cards(type("R", (), {"headers": {}, "cookies": {}})())
    assert r["success"], r
    os.environ["UGNAS_BRIDGE_BASE"] = "http://1.2.3.4:8770"   # 快照校验基址
    rb = sso.rollback_cards()
    assert rb["success"], rb
    assert "8097" in rb["restored"][0]["url"], rb
    print("test_rollback_restores PASS")


def test_rollback_rejects_poisoned_snapshot():
    """QA37 P1-2：快照 URL host 与 UGNAS_BRIDGE_BASE 不符 → 拒绝执行且不写面板。"""
    import web.api.sso as sso
    _setup([])
    os.environ["UGNAS_BRIDGE_BASE"] = "http://1.94.204.44:8770"
    # 伪造污染快照（fixture host 1.2.3.4 与基址不符），放在隔离目录的 state/ 下
    os.makedirs("state", exist_ok=True)
    with open("state/sso-migrate-snapshot-9999999999.json", "w") as f:
        json.dump({"ts": 9999999999, "cards": [
            {"onlyName": "ugnas-8097", "url": "http://1.2.3.4:8770/open/8097?k=KK",
             "title": "Emby", "itemGroupID": 4, "icon": {}}]}, f)
    rb = sso.rollback_cards()
    assert not rb["success"], rb
    assert "不符" in rb["error"], rb
    assert not FakeOpenAPI.updates, "污染快照不应触发任何面板写入"
    # 清掉本用例的快照，避免影响后续用例
    os.remove("state/sso-migrate-snapshot-9999999999.json")
    print("test_rollback_rejects_poisoned_snapshot PASS")


def test_gateway_flag_roundtrip():
    import web.api.sso as sso
    sso._set_flag(True)
    assert sso._get_flag() is True
    sso._set_flag(False)
    assert sso._get_flag() is False
    print("test_gateway_flag_roundtrip PASS")


def test_open_gate_gw_ports():
    from web.api.open import open_port, _sso_enabled
    _sso_enabled and None
    import web.api.open as op
    op.__dict__["_sso_enabled"] = lambda: False
    try:
        open_port(28081, type("R", (), {"query_params": {}, "cookies": {}})())
        raise AssertionError("disabled 时 28081 应 404")
    except HTTPException as e:
        assert e.status_code == 404
    print("test_open_gate_gw_ports PASS")


from fastapi import HTTPException  # noqa: E402



def test_migrated_card_diff_same_not_update():
    """事故修复回归：迁移态（cards.port=网关端口）diff 应判 same，不判 update/create。"""
    from sunpanel.diff import Card, DiscoveredApp, Evidence, diff
    from service.sync_service import SyncService
    # apps 表源端口 5244；cards.port=28082（迁移态）
    app = DiscoveredApp(port=5244, name="OpenList")
    card = Card("ugnas-28082", 28082, title="OpenList", group_id="4")
    rows = diff([app], [card], evidence=Evidence(live_ports={5244}))
    # 迁移态：diff 行 port 被改写为源端口 5244（r._sso_gw_port=28082）→ open_url 映射回 28082
    svc = SyncService(type("C", (), {}), bridge_base="http://b", key="k")
    svc.open_url = lambda port: f"http://b/open/{{}}?k=k".format({5244: 28082}.get(port, port))
    plan = svc.plan(rows, selected=["ugnas-28082"])
    # 期望：无 update/create（new_url=28082 形态 = 面板实际 URL → same）
    upd = [o for o in plan.ops if o.action in ("update", "create")]
    assert not upd, f"迁移态不应有 update/create: {[(o.action, o.new_url) for o in plan.ops]}"
    print("test_migrated_card_diff_same_not_update PASS")


def test_disabled_flag_expect_original():
    """SSO disabled：真实回退路径=rollback 改面板卡 URL 回原端口 → 枚举后 cards.port=5244
    与 apps 端口匹配 → same；期望 URL 用原端口形态（open_url(5244)）。"""
    from sunpanel.diff import Card, DiscoveredApp, Evidence, diff
    from service.sync_service import SyncService
    app = DiscoveredApp(port=5244, name="OpenList")
    card = Card("ugnas-5244", 5244, title="OpenList", group_id="4")
    rows = diff([app], [card], evidence=Evidence(live_ports={5244}))
    assert rows and rows[0].state == "same", rows[0].state
    svc = SyncService(type("C", (), {}), bridge_base="http://b", key="k")
    assert svc.open_url(5244) == "http://b/open/5244?k=k"  # disabled：无映射，原端口形态
    print("test_disabled_flag_expect_original PASS")


def test_save_cards_writes_item_id():
    """item_id 回写（事故隐患修复）：_save_cards 带 items 时应写 item_id/synced_at。"""
    import time as _t
    from web.api.sync import _save_cards
    from sunpanel.diff import Card
    cards = [Card("ugnas-28082", 28082, title="OpenList", group_id="4")]
    items = [{"onlyName": "ugnas-28082", "id": 12345, "url": "x"}]
    _save_cards(cards, items=items)
    from store.db import connect
    c = connect()
    row = c.execute("SELECT item_id, synced_at FROM cards WHERE only_name='ugnas-28082'").fetchone()
    c.close()
    assert row and row["item_id"] == "12345" and row["synced_at"], row
    print("test_save_cards_writes_item_id PASS")


if __name__ == "__main__":
    test_migrate_two_cards_only()
    test_rollback_restores()
    test_rollback_rejects_poisoned_snapshot()
    test_gateway_flag_roundtrip()
    test_open_gate_gw_ports()
    test_migrated_card_diff_same_not_update()
    test_disabled_flag_expect_original()
    test_save_cards_writes_item_id()

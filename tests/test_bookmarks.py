#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v2.1c 书签同步单测（假客户端，不走网络）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_bm_test.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_bm_test.db" + suf)
    except OSError:
        pass

from store.db import init_db  # noqa: E402
init_db()

from service.bookmark_service import BM_PREFIX, BookmarkService  # noqa: E402


class FakeClient:
    def __init__(self, groups=None, cards=None):
        self.groups = groups or [{"itemGroupID": 7, "title": "常用入口"}]
        self.cards = dict(cards or {})
        self.calls = []

    def list_groups(self):
        return self.groups

    def create_group(self, title):
        self.groups.append({"itemGroupID": 99, "title": title})
        return {}

    def get_card(self, on):
        return self.cards.get(on)

    def create_item(self, on, title, url, icon_url="", item_group_id=None):
        self.calls.append(("create", on, title, url, icon_url, item_group_id))
        self.cards[on] = {"title": title, "url": url, "icon": {"src": icon_url},
                          "itemGroupID": item_group_id}
        return {"id": 1}

    def update_item(self, on, **kw):
        self.calls.append(("update", on, kw))
        c = self.cards.get(on) or {}
        ic = c.get("icon") or {}
        if "iconUrl" in kw and kw["iconUrl"] is not None:
            ic = {"src": kw["iconUrl"]}
        c.update({"title": kw.get("title", c.get("title")), "url": kw.get("url", c.get("url")),
                  "itemGroupID": kw.get("itemGroupID", c.get("itemGroupID")), "icon": ic})
        self.cards[on] = c
        return True


def _svc(cli):
    return BookmarkService(cli, group="常用入口")


def test_add_validation_and_crud():
    svc = BookmarkService(None, group="常用入口")
    r = svc.add("", "ftp://x")           # 非 http(s) 拒绝
    assert not r["success"], r
    r = svc.add("", "https://github.com")  # 空标题自动取域名
    assert r["success"], r
    bid = r["id"]
    b = svc.get(bid)
    assert b["title"] == "github.com" and b["url"] == "https://github.com", b
    assert svc.update(bid, title="GitHub", url="")["success"]
    assert svc.get(bid)["title"] == "GitHub"
    assert not svc.update(999, title="x")["success"]
    print("test_add_validation_and_crud PASS")


def test_sync_create_update_orphan():
    from store.db import connect as _c
    with _c() as _conn:
        _conn.execute("DELETE FROM bookmarks")
    cli = FakeClient()
    svc = _svc(cli)
    r = svc.add("Git", "https://git-scm.com")
    bid = r["id"]
    # 已有同名同 URL 卡但 title 过期 → 走 update 分支
    cli.cards[f"{BM_PREFIX}{bid}"] = {"title": "Git-旧", "url": "https://git-scm.com",
                                      "icon": {"src": ""}, "itemGroupID": 7}
    res = svc.sync(icon_resolver=lambda b: "")
    assert res["success"] and res["created"] == 0 and res["updated"] == 1, res
    assert ("update", f"{BM_PREFIX}{bid}") in [(c[0], c[1]) for c in cli.calls], cli.calls
    # 完全一致 → skipped
    res2 = svc.sync(icon_resolver=lambda b: "")
    assert res2["updated"] == 0 and res2["skipped"] == 1, res2
    # 新书签 → create；仅命名分组 id 正确
    svc.add("MDN", "https://developer.mozilla.org")
    res3 = svc.sync(icon_resolver=lambda b: "")
    assert res3["created"] == 1, res3
    call = [c for c in cli.calls if c[0] == "create"][-1]
    assert call[1].startswith(BM_PREFIX) and call[5] == 7 and call[2] == "MDN", call
    # 孤儿清理：面板有 ugnas-bm-999 但库里没有
    cli.cards[f"{BM_PREFIX}999"] = {"title": "孤儿", "url": "https://x", "icon": {"src": ""}, "itemGroupID": 7}

    class FakePanel:
        def list_cards(self):
            return [{"onlyName": k, "title": v.get("title")} for k, v in cli.cards.items()]

        def delete_items_by_names(self, names):
            for n in names:
                cli.cards.pop(n, None)
            return {"deleted": names, "missing": []}
    import web.api.sync as sync_api
    sync_api._panel = lambda: (FakePanel(), {}, {})
    res4 = svc.sync(icon_resolver=lambda b: "")
    assert res4["removed"] == 1, res4
    print("test_sync_create_update_orphan PASS", res, res4["removed"])


def test_delete_removes_panel_card():
    from store.db import connect as _c
    with _c() as _conn:
        _conn.execute("DELETE FROM bookmarks")
    cli = FakeClient()
    svc = _svc(cli)
    bid = svc.add("T", "https://t.example")["id"]
    on = f"{BM_PREFIX}{bid}"
    svc.set_only_name(bid, on)   # 模拟已同步过
    cli.cards[on] = {"title": "T", "url": "https://t.example", "icon": {"src": ""}, "itemGroupID": 7}

    class FakePanel:
        def list_cards(self):
            return []

        def delete_items_by_names(self, names):
            for n in names:
                cli.cards.pop(n, None)
            return {"deleted": names, "missing": []}
    import web.api.sync as sync_api
    sync_api._panel = lambda: (FakePanel(), {}, {})
    r = svc.delete(bid, remove_panel=True)
    assert r["success"] and r["panel"]["deleted"] == [on], r
    assert svc.get(bid) is None
    print("test_delete_removes_panel_card PASS")


def test_icon_resolver_domain_fallback():
    """三级回退：dashboard-icons(域名首段) → 站点 <link rel=icon> → 空。"""
    import types
    from urllib.parse import urlparse as _up
    import sys as _sys

    class R:
        def __init__(self, status=200, ct="image/svg+xml", content=b"x", text=""):
            self.status_code = status
            self.headers = {"content-type": ct}
            self.content = content
            self.text = text if text else content.decode("utf-8", "ignore")

    PNG = b"\x89PNG\r\n\x1a\n......"
    HTML = "<html><head><link rel='icon' href='/static/logo.png'></head></html>"

    def make_mock(dash_status):
        def req(url, **kw):
            p = _up(url)
            if "dashboard-icons" in url:
                return R(dash_status)
            if p.path in ("", "/"):
                return R(200, "text/html", HTML.encode(), HTML)
            if p.path.endswith("logo.png"):
                return R(200, "image/png", PNG)
            return R(404, "text/html", b"nope")
        m = types.ModuleType("requests")
        m.head = req
        m.get = req
        return m

    from service.bookmark_service import bookmark_icon_resolver
    from sunpanel.icon import CDN, kebab

    old = _sys.modules.get("requests")
    try:
        _sys.modules["requests"] = make_mock(200)
        icon = bookmark_icon_resolver()({"url": "https://gitlab.example.com/u/x"})
        assert icon == CDN.format(slug=kebab("gitlab")), icon          # 一级：dashboard 命中
        _sys.modules["requests"] = make_mock(404)
        icon2 = bookmark_icon_resolver()({"url": "https://easynode.lan:8082/login"})
        assert icon2 == "https://easynode.lan:8082/static/logo.png", icon2  # 二级：link 解析
    finally:
        if old is not None:
            _sys.modules["requests"] = old
        else:
            _sys.modules.pop("requests", None)
    print("test_icon_resolver_domain_fallback PASS")


if __name__ == "__main__":
    test_add_validation_and_crud()
    test_sync_create_update_orphan()
    test_delete_removes_panel_card()
    test_icon_resolver_domain_fallback()

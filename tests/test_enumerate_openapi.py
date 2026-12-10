#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v2.0.2 适配：官方 OpenAPI 枚举卡片（不依赖面板内部接口）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sunpanel.enumerate import candidate_names, card_from_payload, enumerate_cards


class FakeClient:
    def __init__(self, store, boom=()):
        self.store = store
        self.boom = set(boom)

    def get_card(self, only_name):
        if only_name in self.boom:
            raise RuntimeError("boom")
        return self.store.get(only_name)


def test_candidate_names():
    assert candidate_names([5244, 8097, 0, "7050", None]) == ["ugnas-5244", "ugnas-7050", "ugnas-8097"]
    assert candidate_names([]) == []


def test_card_from_payload():
    c = card_from_payload("ugnas-5244", {"title": "openlist", "iconUrl": "i.svg", "itemGroupID": 12,
                                         "url": "http://x/open/5244?k=k", "lanUrl": "http://nas:5244"})
    assert c.only_name == "ugnas-5244" and c.port == 5244 and c.title == "openlist"
    assert c.group_id == "12" and c.lan_url == "http://nas:5244"
    assert card_from_payload("ugnas-5244", {}) is None


def test_enumerate_mixed():
    cli = FakeClient({"ugnas-5244": {"url": "u"}, "ugnas-8097": {"url": "u"}}, boom={"ugnas-9999"})
    cards, meta = enumerate_cards(cli, ["ugnas-5244", "ugnas-8097", "ugnas-5555", "ugnas-9999"])
    assert [c.only_name for c in cards] == ["ugnas-5244", "ugnas-8097"]
    assert meta["checked"] == 4 and meta["found"] == 2
    assert meta["missing"] == ["ugnas-5555"]
    assert len(meta["errors"]) == 1 and meta["healthy"] is False


def test_enumerate_healthy_and_empty():
    cards, meta = enumerate_cards(FakeClient({"ugnas-5244": {"url": "u"}}), ["ugnas-5244"])
    assert len(cards) == 1 and meta["healthy"] is True
    cards, meta = enumerate_cards(FakeClient({}), [])
    assert cards == [] and meta["healthy"] is True and meta["checked"] == 0

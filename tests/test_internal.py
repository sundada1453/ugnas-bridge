#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Sun-Panel 内部适配层单测（假 Session，不走网络）。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sunpanel.internal import PanelInternal  # noqa: E402


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.headers = {}
        self.calls = []

    def post(self, url, json=None, timeout=None):
        self.calls.append((url, json))
        return FakeResp(self.responses.pop(0))


def test_login_persists_token_header():
    """P0-2 回归：login() 必须把 data.token 写入后续请求头。"""
    pi = PanelInternal("http://panel.test", user="admin", cred="pw")
    pi.s = FakeSession([
        {"code": 0, "data": {"token": "tok-abc"}},                      # /api/login
        {"code": 0, "data": {"list": [{"id": 7, "onlyName": "ugnas-9820"}]}},  # group getList
        {"code": 0, "data": {"list": [{"id": 42, "onlyName": "ugnas-9820"}]}}, # items by group
    ])
    pi.login()
    assert pi.token == "tok-abc"
    assert pi.s.headers.get("token") == "tok-abc", pi.s.headers
    print("test_login_persists_token_header PASS")


def test_delete_items_by_names():
    pi = PanelInternal("http://panel.test", user="admin", cred="pw")
    pi.s = FakeSession([
        {"code": 0, "data": {"token": "tok-abc"}},
        {"code": 0, "data": {"list": [{"id": 1, "onlyName": "ugnas-1"}]}},
        {"code": 0, "data": {"list": [{"id": 42, "onlyName": "ugnas-9820"}]}},
        {"code": 0, "msg": "OK"},  # deletes
    ])
    out = pi.delete_items_by_names(["ugnas-9820", "ugnas-missing"])
    assert out["deleted"] == ["ugnas-9820"] and out["missing"] == ["ugnas-missing"], out
    assert pi.s.calls[-1][0].endswith("/api/panel/itemIcon/deletes"), pi.s.calls[-1]
    assert pi.s.calls[-1][1] == {"ids": [42]}, pi.s.calls[-1]
    print("test_delete_items_by_names PASS")


def test_list_groups_login_fallback():
    """P2-1 回归：分组清单公开读失败（code=1000 not logged in）时自动登录重试一次。"""
    pi = PanelInternal("http://panel.test", user="admin", cred="pw")
    pi.s = FakeSession([
        {"code": 1000, "msg": "not logged in yet"},                      # 公开读分组失败
        {"code": 0, "data": {"token": "tok-xyz"}},                       # /api/login
        {"code": 0, "data": {"list": [{"itemGroupID": 7, "title": "QA"}]}},  # 重试成功
    ])
    groups = pi.list_groups()
    assert groups == [{"itemGroupID": 7, "title": "QA"}], groups
    assert pi._logged_in and pi.s.headers.get("token") == "tok-xyz"
    urls = [u.split("http://panel.test", 1)[-1] for u, _ in pi.s.calls]
    assert urls == ["/api/panel/itemIconGroup/getList", "/api/login",
                    "/api/panel/itemIconGroup/getList"], urls
    print("test_list_groups_login_fallback PASS")


if __name__ == "__main__":
    test_login_persists_token_header()
    test_delete_items_by_names()
    test_list_groups_login_fallback()

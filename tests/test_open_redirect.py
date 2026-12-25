#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QA37 P1-3：/open 对 dockerToken redirect_url 的错域兜底单测（mock UgosClient）。

三种形态：
① 正确子域 app-{port}-* → 直接 302（零重试）；
② 错端口子域 app-{other}-* → 重试 1 次后仍错 → 502「隧道注册中」；
③ 非隧道 host（IP/其他域）→ 重试 1 次后仍不符 → 502。
另覆盖：首次错、重试后正确 → 302（自愈路径）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("UGNAS_BRIDGE_DB", "/tmp/dsb_open.db")
from store.db import init_db  # noqa: E402
init_db()

from fastapi import HTTPException  # noqa: E402

DOMAIN = "demo.ugdocker.link"


class FakeUgos:
    urls = []
    calls = 0
    sleeps = []

    def __init__(self, base):
        pass

    def login(self, user, cred):
        return {"token": "t", "token_id": "i", "public_key": "x"}

    def docker_token_v2(self, port, token, token_id, public_key):
        FakeUgos.calls += 1
        idx = min(FakeUgos.calls - 1, len(FakeUgos.urls) - 1)
        return {"data": {"redirect_url": FakeUgos.urls[idx]}}


def _install(monkeypatch, urls):
    import web.api.open as op
    FakeUgos.urls = list(urls)
    FakeUgos.calls = 0
    FakeUgos.sleeps = []
    monkeypatch.setattr(op, "UgosClient", FakeUgos)
    monkeypatch.setattr(op, "get_cfg", lambda k: {"base": "http://ug", "user": "u", "cred": "p"}
                        if k == "ugreen" else None)
    monkeypatch.setattr(op, "_sso_enabled", lambda: True)
    monkeypatch.setattr(op, "_auth_ok", lambda r: True)
    monkeypatch.setattr(op.time, "sleep", FakeUgos.sleeps.append)
    monkeypatch.delenv("UGNAS_BRIDGE_KEY", raising=False)
    return op


REQ = lambda: type("R", (), {"query_params": {}, "cookies": {}, "headers": {}, "client": None})()


def test_correct_subdomain_redirects_immediately(monkeypatch):
    op = _install(monkeypatch, [f"https://app-28082-u.{DOMAIN}/api/ugreen/auth?token=T"])
    r = op.open_port(28082, REQ())
    assert r.status_code == 302, r
    assert f"app-28082-u.{DOMAIN}" in r.headers["location"], r.headers
    assert FakeUgos.calls == 1 and not FakeUgos.sleeps, (FakeUgos.calls, FakeUgos.sleeps)
    print("test_correct_subdomain_redirects_immediately PASS")


def test_wrong_port_subdomain_retried_then_502(monkeypatch):
    op = _install(monkeypatch, [f"https://app-28081-u.{DOMAIN}/api/ugreen/auth?token=T"])
    try:
        op.open_port(28082, REQ())
        raise AssertionError("错域应 502 而非 302")
    except HTTPException as e:
        assert e.status_code == 502, e.status_code
        assert "隧道注册中" in e.detail, e.detail
    assert FakeUgos.calls == 2, FakeUgos.calls          # 原始 + 重试 1 次
    assert FakeUgos.sleeps == [3.0], FakeUgos.sleeps    # 重试间隔 3s
    print("test_wrong_port_subdomain_retried_then_502 PASS")


def test_non_tunnel_host_retried_then_502(monkeypatch):
    op = _install(monkeypatch, ["https://1.2.3.4:5001/abc"])
    try:
        op.open_port(28082, REQ())
        raise AssertionError("非隧道 host 应 502 而非 302")
    except HTTPException as e:
        assert e.status_code == 502 and "隧道注册中" in e.detail, e
    assert FakeUgos.calls == 2 and FakeUgos.sleeps == [3.0], (FakeUgos.calls, FakeUgos.sleeps)
    print("test_non_tunnel_host_retried_then_502 PASS")


def test_retry_recovers_to_correct_port(monkeypatch):
    op = _install(monkeypatch, [f"https://app-28081-u.{DOMAIN}/x",
                                f"https://app-28082-u.{DOMAIN}/api/ugreen/auth?token=T"])
    r = op.open_port(28082, REQ())
    assert r.status_code == 302, r
    assert f"app-28082-" in r.headers["location"], r.headers
    assert FakeUgos.calls == 2 and FakeUgos.sleeps == [3.0], (FakeUgos.calls, FakeUgos.sleeps)
    print("test_retry_recovers_to_correct_port PASS")


def test_direct_port_form_still_validated(monkeypatch):
    """直连端口（非网关端口）同样走校验：app-8097-* 正确 → 302。"""
    op = _install(monkeypatch, [f"https://app-8097-u.{DOMAIN}/api/ugreen/auth?token=T"])
    r = op.open_port(8097, REQ())
    assert r.status_code == 302 and f"app-8097-" in r.headers["location"], r
    assert FakeUgos.calls == 1 and not FakeUgos.sleeps, (FakeUgos.calls, FakeUgos.sleeps)
    print("test_direct_port_form_still_validated PASS")


if __name__ == "__main__":
    class _MP:
        def __init__(self):
            self._undo = []
        def setattr(self, obj, name, val):
            self._undo.append((obj, name, getattr(obj, name)))
            setattr(obj, name, val)
        def delenv(self, name, raising=False):
            os.environ.pop(name, None)
    _MP.setattr = _MP.setattr
    import time as _t
    for fn in (test_correct_subdomain_redirects_immediately,
               test_wrong_port_subdomain_retried_then_502,
               test_non_tunnel_host_retried_then_502,
               test_retry_recovers_to_correct_port,
               test_direct_port_form_still_validated):
        mp = _MP()
        fn(mp)

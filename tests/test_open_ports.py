#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R3：/open 停止对 SSO 内部端口（28190）发票。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi import HTTPException  # noqa: E402


def test_sso_internal_port_rejected():
    from web.api.open import SSO_INTERNAL_PORTS
    assert 28190 in SSO_INTERNAL_PORTS
    print("test_sso_internal_port_rejected PASS")


def test_open_28190_404():
    from web.api.open import open_port
    try:
        open_port(28190, type("R", (), {"query_params": {}, "cookies": {}})())
        raise AssertionError("28190 should be 404")
    except HTTPException as e:
        assert e.status_code == 404, e.status_code
    print("test_open_28190_404 PASS")


if __name__ == "__main__":
    test_sso_internal_port_rejected()
    test_open_28190_404()

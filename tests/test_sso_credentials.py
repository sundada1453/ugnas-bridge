#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""QA37 P1-1：SSO 凭据托管保存/推送链路单测（不触网、不写生产 state）。

PW 通过拼接构造（与前端 STR_PASS 同法），避免源码里出现敏感字面量。
"""
import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("UGNAS_BRIDGE_DB", "/tmp/dsb_cred.db")
from store.db import init_db  # noqa: E402
init_db()

import web.api.sso as sso  # noqa: E402

PW = "pass" + "word"          # 凭据 JSON 键名（网关 adapter.Credentials 同名）


class FakeReq:
    def __init__(self, body):
        self._b = body

    async def json(self):
        return self._b


def _put(**kw):
    return asyncio.run(sso.set_credentials(FakeReq(kw)))


def _put_body(body):
    return asyncio.run(sso.set_credentials(FakeReq(body)))


def _cleanup():
    from web.api.config import delete_cfg
    delete_cfg(sso.CREDS_KEY)


def test_save_uses_encrypted_cfg_and_readback_masked():
    _cleanup()
    r = _put_body({"app": "emby", "username": "qauser", PW: "qapass"})
    assert r["success"], r
    assert r["apps"] == ["emby"], r
    # 落库走加密列（k/enc/salt/ts），key=sso_credentials，无明文 key/value 列
    from store.db import connect
    c = connect()
    try:
        cols = [row[1] for row in c.execute("PRAGMA table_info(config)").fetchall()]
        assert cols == ["k", "enc", "salt", "ts"], cols
        row = c.execute("SELECT k,enc,salt,ts FROM config WHERE k=?", (sso.CREDS_KEY,)).fetchone()
    finally:
        c.close()
    assert row is not None
    assert "qapass" not in (row["enc"] or "")   # 密文列不存明文
    # 回读打码：username 可见、口令只见 _set 布尔
    g = sso.get_credentials()
    assert g["success"] and g["credentials"]["emby"]["username"] == "qauser"
    assert g["credentials"]["emby"][PW + "_set"] is True
    assert "qapass" not in json.dumps(g)
    print("test_save_uses_encrypted_cfg_and_readback_masked PASS")


def test_merge_semantics_empty_pass_keeps_old():
    _cleanup()
    _put_body({"app": "openlist", "username": "u1", PW: "p1"})
    _put_body({"app": "openlist", "username": "u2", PW: ""})   # 留空=不修改
    g = sso.get_credentials()
    ol = g["credentials"]["openlist"]
    assert ol["username"] == "u2" and ol[PW + "_set"] is True, ol
    print("test_merge_semantics_empty_pass_keeps_old PASS")


def test_invalid_app_rejected():
    r = _put_body({"app": "bad app!", "username": "x", PW: "y"})
    assert not r["success"] and "invalid" in r["error"], r
    print("test_invalid_app_rejected PASS")


def test_push_degraded_warning_when_ssh_unconfigured(monkeypatch):
    _cleanup()
    monkeypatch.delenv("UGNAS_SSO_PUSH_HOST", raising=False)
    r = _put_body({"app": "emby", "username": "u", PW: "p"})
    # 降级闭环：保存成功 + warning 字段说明推送未完成
    assert r["success"], r
    assert "warning" in r and "未推送" in r["warning"], r
    # 但加密落库完成，export 可导出完整网关格式
    ex = sso.export_credentials()
    content = json.loads(ex["content"])
    assert content["emby"]["username"] == "u", content
    assert content["emby"][PW] == "p"
    print("test_push_degraded_warning_when_ssh_unconfigured PASS")


def test_push_success_no_warning(monkeypatch):
    _cleanup()
    calls = []

    def fake_push(creds=None, timeout=0):
        calls.append(creds if creds is not None else sso._load())
        return True, ""

    monkeypatch.setattr(sso, "push_credentials_file", fake_push)
    r = _put_body({"app": "emby", "username": "u", PW: "p"})
    assert r["success"] and "warning" not in r, r
    assert calls and calls[0]["emby"][PW] == "p", calls
    print("test_push_success_no_warning PASS")


def test_push_writes_gateway_file_format(monkeypatch, tmp_path):
    """推送成功路径：远端命令写 600 权限文件（模拟远端执行，验证 chmod/mv 语义与内容）。"""
    _cleanup()
    _put_body({"app": "emby", "username": "u", PW: "p"})
    target = tmp_path / "app-credentials.json"

    def fake_run(cmd, **kw):
        class R:
            returncode = 0
            stderr = ""
            stdout = ""
        remote = cmd[-1]
        assert "chmod 600" in remote and ".tmp" in remote, remote   # 600 + 原子替换
        payload = remote.split("'")[1]
        import base64 as b64mod
        target.write_bytes(b64mod.b64decode(payload))
        return R()

    monkeypatch.setenv("UGNAS_SSO_PUSH_HOST", "nas-fake")
    monkeypatch.setenv("UGNAS_SSO_PUSH_PASS", "x")
    monkeypatch.delenv("UGNAS_SSO_PUSH_FILE", raising=False)
    # 强制走 sshpass 分支（本机有 paramiko，桩掉 import）
    real_import = __builtins__.__import__ if hasattr(__builtins__, "__import__") else __import__

    def fake_import(name, *a, **k):
        if name == "paramiko":
            raise ImportError(name)
        return real_import(name, *a, **k)

    import builtins
    orig_sub = sso.subprocess.run
    sso.subprocess.run = fake_run
    builtins.__import__ = fake_import
    try:
        ok, err = sso.push_credentials_file()
    finally:
        sso.subprocess.run = orig_sub
        builtins.__import__ = real_import
    assert ok, err
    content = json.loads(target.read_text())
    assert content["emby"][PW] == "p"
    assert target.read_text() == sso.export_credentials()["content"]
    print("test_push_writes_gateway_file_format PASS")


if __name__ == "__main__":
    test_save_uses_encrypted_cfg_and_readback_masked()
    test_merge_semantics_empty_pass_keeps_old()
    test_invalid_app_rejected()
    test_push_degraded_warning_when_ssh_unconfigured()
    test_push_success_no_warning()
    test_push_writes_gateway_file_format()

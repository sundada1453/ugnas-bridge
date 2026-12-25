#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""管理页认证：口令哈希（PBKDF2-SHA256）+ 服务端会话（HttpOnly Cookie）。"""
from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time

from store.db import connect

ITER = 200_000
COOKIE = "dsb_session"
SESSION_TTL = 7 * 86400

# 公网化（2026-12-11）：卡片直达不再带 ?k=（全站口令不放 URL）。
# 访问码校验通过后种 dsb_open，仅 path=/open 有效，30 天，不能进管理接口。
COOKIE_OPEN = "dsb_open"
OPEN_TTL = 30 * 86400


def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_pw(pw: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITER, 32)
    return f"pbkdf2${ITER}${_b64(salt)}${_b64(dk)}"


def verify_pw(pw: str, stored: str) -> bool:
    try:
        algo, it, salt_b, hash_b = stored.split("$")
        if algo != "pbkdf2":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt_b), int(it), 32)
        return secrets.compare_digest(dk, base64.b64decode(hash_b))
    except Exception:
        return False


def admin_exists() -> bool:
    c = connect()
    try:
        return c.execute("SELECT 1 FROM admin WHERE id=1").fetchone() is not None
    finally:
        c.close()


def set_admin(pw: str) -> None:
    c = connect()
    try:
        with c:
            c.execute("INSERT INTO admin(id,pw,created_at) VALUES(1,?,?) "
                      "ON CONFLICT(id) DO UPDATE SET pw=excluded.pw, created_at=excluded.created_at",
                      (hash_pw(pw), int(time.time())))
    finally:
        c.close()


def verify_admin(pw: str) -> bool:
    c = connect()
    try:
        row = c.execute("SELECT pw FROM admin WHERE id=1").fetchone()
        return bool(row) and verify_pw(pw, row["pw"])
    finally:
        c.close()


def create_session() -> str:
    tok = secrets.token_urlsafe(32)
    now = int(time.time())
    c = connect()
    try:
        with c:
            c.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
            c.execute("INSERT INTO sessions(token,created_at,expires_at) VALUES(?,?,?)",
                      (tok, now, now + SESSION_TTL))
    finally:
        c.close()
    return tok


def session_valid(tok: str) -> bool:
    if not tok:
        return False
    c = connect()
    try:
        row = c.execute("SELECT expires_at FROM sessions WHERE token=?", (tok,)).fetchone()
        return bool(row) and int(row["expires_at"]) > int(time.time())
    finally:
        c.close()


def _open_secret() -> str:
    """访问票签名密钥：优先 config.net.open_secret（首次自动生成），退回桥口令。"""
    try:
        from web.api.config import get_cfg, put_cfg
        sec = str((get_cfg("net") or {}).get("open_secret") or "")
        if not sec:
            sec = secrets.token_urlsafe(32)
            put_cfg("net", {"open_secret": sec})
        return sec
    except Exception:  # noqa: BLE001
        return os.environ.get("UGNAS_BRIDGE_KEY", "") or "ugnas-bridge-open-fallback"


def _open_sig(t: int, secret: str) -> str:
    import hmac
    return hmac.new(secret.encode(), f"open-v1.{t}".encode(), hashlib.sha256).hexdigest()[:40]


def open_token(ts: int | None = None) -> str:
    t = int(ts or time.time())
    return f"v1.{t}.{_open_sig(t, _open_secret())}"


def open_token_valid(tok: str) -> bool:
    try:
        v, t, sig = str(tok or "").split(".")
        if v != "v1":
            return False
        ti = int(t)
        if ti + OPEN_TTL < int(time.time()):
            return False
        return secrets.compare_digest(sig, _open_sig(ti, _open_secret()))
    except Exception:  # noqa: BLE001
        return False


def revoke_session(tok: str) -> None:
    if not tok:
        return
    c = connect()
    try:
        with c:
            c.execute("DELETE FROM sessions WHERE token=?", (tok,))
    finally:
        c.close()

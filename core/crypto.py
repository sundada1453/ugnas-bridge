#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置加密密钥（AES-GCM，凭据落盘用，绝不明文）。

2026-12-10 修复（v2.0.2 适配）：种子改为「状态目录里的 seed 文件」优先。

旧实现把种子绑在 `/etc/machine-id` + `os.uname().nodename` 上。容器里 hostname
默认是容器 ID，`docker compose up` 一重建就换，等于把已加密的配置变成永久不可解
（实测重建后 `/api/config` 直接 500，InvalidTag）。现在的优先级：

1. `UGNAS_BRIDGE_SEED` 环境变量（显式指定，便于迁移/灾备）；
2. 状态目录下的 `seed` 文件（随 state 卷持久化，容器重建/升级都不变，首次随机生成 0600）；
3. 兜底才回落到老的 machine-id + hostname 算法（裸机部署兼容）。

种子放在 state 卷里，与数据库同一信任边界，不额外扩大暴露面。
"""
from __future__ import annotations
import base64, hashlib, os, secrets
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_CACHED: Optional[bytes] = None


def _state_dir() -> str:
    d = os.environ.get("UGNAS_BRIDGE_STATE") or os.path.dirname(os.environ.get("UGNAS_BRIDGE_DB") or "")
    return d or "state"


def _legacy_seed() -> bytes:
    parts = []
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            parts.append(open(p, "rb").read().strip())
        except Exception:
            pass
    parts.append(os.uname().nodename.encode())
    return b"|".join(parts) or b"ugnas-bridge-fallback"


def _file_seed() -> bytes:
    """state 目录里的 seed 文件；不存在就生成。读写失败时进程内缓存，避免同进程内变来变去。"""
    d = _state_dir()
    p = os.path.join(d, "seed")
    try:
        data = open(p, "rb").read().strip()
        if data:
            return data
    except Exception:
        pass
    new = secrets.token_bytes(32)
    try:
        os.makedirs(d, exist_ok=True)
        with open(p, "wb") as f:
            f.write(new)
        try:
            os.chmod(p, 0o600)
        except Exception:
            pass
    except Exception:
        pass
    return new


def machine_seed() -> bytes:
    global _CACHED
    if _CACHED is not None:
        return _CACHED
    env = (os.environ.get("UGNAS_BRIDGE_SEED") or "").strip()
    if env:
        _CACHED = env.encode()
        return _CACHED
    # 应用目录里的 seed（只读镜像 + 源码挂载部署时用，机器迁移/回滚最方便）
    try:
        app_seed = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "seed"), "rb").read().strip()
        if app_seed:
            _CACHED = app_seed
            return _CACHED
    except Exception:
        pass
    if os.path.isdir(_state_dir()):
        _CACHED = _file_seed()
        return _CACHED
    _CACHED = _legacy_seed()
    return _CACHED


def derive_key(salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", machine_seed(), salt, 200_000, dklen=32)


def encrypt(plaintext: str, salt: bytes) -> str:
    key = derive_key(salt)
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, plaintext.encode(), None)
    return base64.b64encode(iv + ct).decode()


def decrypt(blob: str, salt: bytes) -> str:
    raw = base64.b64decode(blob)
    iv, ct = raw[:12], raw[12:]
    return AESGCM(derive_key(salt)).decrypt(iv, ct, None).decode()

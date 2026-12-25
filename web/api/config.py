#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""配置路由：加密落盘 + 脱敏回显 + 字段级合并。

2026-10-31 QA 修复：
- P1-3：put_cfg 改为「非空字段覆盖、空字符串=不修改」的合并语义，避免整字典覆盖清空未重填的凭据；
- P2-1：支持 {"__clear__": true} 删除整项配置（用于移除 Sun-Panel 管理员账号、解除删除锁定）。

2026-10-31 v2.1a：绿联配置改「设备列表」结构（多 NAS 预留）：
- 设备登记簿存 ugreen_devices：{"devices":[{id,name,base,user,cred}]}（整包加密落盘）；
- 「当前设备」真相仍是 ugreen key（{base,user,cred}）——同步/发现/健康/免登录等
  既有后端消费点零改动；切换设备 = 把该设备字段写回 ugreen key；
- 旧的单设备配置在首次读取设备列表时自动迁移为列表第一条（幂等）；
- 每设备一份凭据（加密存储按设备隔离）；health 数据按 device 列隔离（db migration 3）。
- 本期新增设备只留入口（返回 v2.2 开放），不做真接入。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import time
from urllib.parse import urlparse

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from core.crypto import decrypt, encrypt
from store.db import audit, connect

router = APIRouter(prefix="/api/config", tags=["config"])
_FIELDS = {
    "ugreen": ("base", "user", "cred"),
    "sunpanel": ("base", "token"),
    "sunpanel_admin": ("user", "cred"),
    "health": ("host",),
    # 2026-12-11 公网化：open_code = 应用直达访问码（入库前哈希）；public_base = 对外入口地址
    "net": ("open_code", "public_base"),
}

DEVICE_V22_HINT = "多设备接入将在 v2.2 开放（本期只预留结构，不做真接入）"


def put_cfg(k: str, value: dict) -> None:
    """字段级合并：空值不覆盖已存值；__clear__ 删除整项。"""
    value = value or {}
    if value.get("__clear__"):
        delete_cfg(k)
        return
    cur = get_cfg(k) or {}
    for f, v in value.items():
        if f.startswith("__"):
            continue
        if v is None:
            continue
        if isinstance(v, str) and not v.strip():
            continue  # 留空 = 不修改
        cur[f] = v.strip() if isinstance(v, str) else v
    salt = os.urandom(16)
    enc = encrypt(json.dumps(cur, ensure_ascii=False), salt)
    c = connect()
    try:
        with c:
            c.execute("INSERT INTO config(k,enc,salt,ts) VALUES(?,?,?,?) "
                      "ON CONFLICT(k) DO UPDATE SET enc=excluded.enc, salt=excluded.salt, ts=excluded.ts",
                      (k, enc, base64.b64encode(salt).decode(), int(time.time())))
    finally:
        c.close()


def delete_cfg(k: str) -> None:
    c = connect()
    try:
        with c:
            c.execute("DELETE FROM config WHERE k=?", (k,))
    finally:
        c.close()


def get_cfg(k: str):
    c = connect()
    try:
        row = c.execute("SELECT enc,salt FROM config WHERE k=?", (k,)).fetchone()
    finally:
        c.close()
    if not row:
        return None
    return json.loads(decrypt(row["enc"], base64.b64decode(row["salt"])))


@router.get("")
def get_all():
    out = {}
    for k, fields in _FIELDS.items():
        v = get_cfg(k) or {}
        out[k] = {f: ("***" if f in ("cred", "token", "open_code") and v.get(f) else v.get(f) or "") for f in fields}
    return out


@router.post("/{kind}")
async def set_cfg(kind: str, request: Request):
    if kind not in _FIELDS:
        return JSONResponse({"success": False, "error": "unknown config"}, status_code=400)
    body = await request.json()
    body = dict(body or {})
    # 访问码以明文提交，入库前哈希；已是 pbkdf2 串则原样写入
    if kind == "net" and body.get("open_code"):
        code = str(body["open_code"])
        if not code.startswith("pbkdf2$"):
            if len(code) < 6:
                return JSONResponse({"success": False, "error": "访问码至少 6 位"}, status_code=400)
            from web import security as _sec
            body["open_code"] = _sec.hash_pw(code)
    put_cfg(kind, body)
    audit("config.set", kind)
    return {"success": True}


@router.delete("/{kind}")
def clear_cfg(kind: str):
    """删除整项配置（P2-1：移除管理员账号/清空某项配置）。"""
    if kind not in _FIELDS:
        return JSONResponse({"success": False, "error": "unknown config"}, status_code=400)
    delete_cfg(kind)
    audit("config.clear", kind)
    return {"success": True}


# ---------- 绿联设备列表（v2.1a 多 NAS 结构预留） ----------

def _device_id(base: str, name: str) -> str:
    seed = (str(base or "") + "|" + str(name or "")).encode()
    return "ug-" + hashlib.sha256(seed).hexdigest()[:8]


def _device_name(base: str) -> str:
    try:
        return (urlparse(str(base or "")).hostname or "").strip() or "未命名设备"
    except Exception:  # noqa: BLE001
        return "未命名设备"


def get_devices() -> list:
    """设备登记簿；旧单设备配置自动迁移为第一条（幂等）。返回含凭据的内部结构。"""
    raw = get_cfg("ugreen_devices") or {}
    devices = raw.get("devices") or []
    if not devices:
        ug = get_cfg("ugreen") or {}
        if ug.get("base"):
            devices = [{"id": _device_id(ug.get("base"), _device_name(ug.get("base"))),
                        "name": _device_name(ug.get("base")),
                        "base": ug.get("base", ""), "user": ug.get("user", ""), "cred": ug.get("cred", "")}]
            put_cfg("ugreen_devices", {"devices": devices})
            audit("config.devices.migrate", devices[0]["id"])
    return devices


def current_device() -> dict:
    """当前设备 = ugreen key 匹配登记簿 base 的第一条；兜底登记簿第一条；再兜底空结构。"""
    devices = get_devices()
    ug = get_cfg("ugreen") or {}
    for d in devices:
        if (d.get("base") or "") == (ug.get("base") or ""):
            d = dict(d)
            d["current"] = True
            return d
    if devices:
        d = dict(devices[0])
        d["current"] = False
        return d
    return {"id": "default", "name": "未配置", "base": "", "user": "", "cred": "", "current": True}


def current_device_id() -> str:
    """health 表 device 列取值；未配置时归 'default'。"""
    return current_device().get("id") or "default"


@router.get("/ugreen_devices")
def list_devices():
    devices = get_devices()
    cur = current_device()
    out = []
    for d in devices:
        out.append({"id": d.get("id", ""), "name": d.get("name", ""), "base": d.get("base", ""),
                    "user": d.get("user", ""), "has_cred": bool(d.get("cred")),
                    "current": bool(cur.get("id")) and d.get("id") == cur.get("id")})
    return {"success": True, "devices": out, "count": len(out)}


@router.post("/ugreen_devices/switch")
async def switch_device(request: Request):
    """切换当前设备：把该设备字段写回 ugreen key（后端消费点零改动）。"""
    body = await request.json()
    want = str((body or {}).get("id") or "")
    devices = get_devices()
    for d in devices:
        if d.get("id") == want:
            put_cfg("ugreen", {"base": d.get("base", ""), "user": d.get("user", ""), "cred": d.get("cred", "")})
            audit("config.devices.switch", want)
            return {"success": True, "current": {"id": d.get("id"), "name": d.get("name"), "base": d.get("base")}}
    return JSONResponse({"success": False, "error": "device not found"}, status_code=404)


@router.post("/ugreen_devices/add")
async def add_device(request: Request):
    """本期只留入口：登记新设备不做真接入（同步/发现/健康仍走当前设备）。"""
    return JSONResponse({"success": False, "error": DEVICE_V22_HINT}, status_code=400)


# ---------- 同步目标分组（挂当前设备维度，为多 NAS 预留） ----------

_MAJORITY_HINT = "迁移初值 = 现网托管卡 majority 分组（行为零变化）"


def _default_sync_target() -> dict:
    """迁移初值：托管卡 group_id 众数 + 分组名回读；无卡时空配置（沿用现状缺省行为）。"""
    from collections import Counter
    c = connect()
    try:
        rows = c.execute("SELECT group_id FROM cards WHERE group_id<>''").fetchall()
    finally:
        c.close()
    if not rows:
        return {}
    gid = Counter(r["group_id"] for r in rows).most_common(1)[0][0]
    name = ""
    try:
        for g in list_groups_raw():
            if str(g.get("itemGroupID") or g.get("id")) == str(gid):
                name = str(g.get("title") or "")
                break
    except Exception:  # noqa: BLE001
        name = ""
    return {"group_id": int(gid), "group_name": name}


def get_sync_target() -> dict:
    """当前设备的同步目标分组；无配置时自动迁移初值（majority 分组，幂等）。"""
    devices = get_devices()
    cur = current_device()
    for d in devices:
        if d.get("id") == cur.get("id"):
            st = d.get("sync_target") or {}
            if st.get("group_id"):
                return {"group_id": int(st["group_id"]), "group_name": str(st.get("group_name") or "")}
            st = _default_sync_target()
            if st:
                d["sync_target"] = st
                put_cfg("ugreen_devices", {"devices": devices})
                audit("config.sync_target.migrate", str(st.get("group_id")))
            return st
    return {}


def set_sync_target(group_id: int, group_name: str = "") -> dict:
    devices = get_devices()
    cur = current_device()
    for d in devices:
        if d.get("id") == cur.get("id"):
            d["sync_target"] = {"group_id": int(group_id), "group_name": str(group_name or "")}
            put_cfg("ugreen_devices", {"devices": devices})
            audit("config.sync_target.set", str(group_id))
            return {"success": True, "sync_target": d["sync_target"]}
    return {"success": False, "error": "device not found"}


@router.get("/sync_target")
def sync_target_get():
    return {"success": True, "sync_target": get_sync_target()}


@router.put("/sync_target")
async def sync_target_put(request: Request):
    body = await request.json()
    gid = (body or {}).get("group_id")
    if not gid:
        # 清空目标分组 = 恢复缺省行为（diff 内定分组）
        devices = get_devices()
        cur = current_device()
        for d in devices:
            if d.get("id") == cur.get("id"):
                d.pop("sync_target", None)
                put_cfg("ugreen_devices", {"devices": devices})
                audit("config.sync_target.clear", cur.get("id") or "")
                return {"success": True, "sync_target": {}}
        return {"success": True, "sync_target": {}}
    name = str((body or {}).get("group_name") or "")
    if not name:
        # 名称快照：清单回读，拿不到就存空串（仅展示用）
        try:
            for g in list_groups_raw():
                if str(g.get("itemGroupID") or g.get("id")) == str(gid):
                    name = str(g.get("title") or "")
                    break
        except Exception:  # noqa: BLE001
            pass
    return set_sync_target(int(gid), name)


def list_groups_raw() -> list:
    """分组清单：走官方 OpenAPI itemGroup/getList。

    内部接口 `/api/panel/itemIconGroup/getList` 在 Sun-Panel 2.0.2 上已 404，
    这里改走官方契约（与卡片枚举同一路修复），面板升级不再受影响。
    """
    from sunpanel.client import SunPanelClient
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base") or not sp.get("token"):
        raise RuntimeError("Sun-Panel 未配置")
    return SunPanelClient(sp["base"], sp["token"]).list_groups() or []


@router.get("/groups")
def groups_list():
    """分组清单（同步页/设置页选择器数据源）。"""
    try:
        out = [{"id": int(g.get("itemGroupID") or g.get("id")),
                "title": str(g.get("title") or "")}
               for g in list_groups_raw() if g.get("itemGroupID") or g.get("id")]
        return {"success": True, "groups": out}
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"success": False, "error": str(e)[:200]}, status_code=502)


@router.post("/groups/create")
async def groups_create(request: Request):
    """新建分组。P2-3：itemGroup/create 不回传 id —— 统一 create 后 getList 回读拿 id。"""
    body = await request.json()
    title = str((body or {}).get("title") or "").strip()
    if not title:
        return JSONResponse({"success": False, "error": "title required"}, status_code=400)
    try:
        from sunpanel.client import SunPanelClient
        sp = get_cfg("sunpanel") or {}
        cli = SunPanelClient(sp["base"], sp["token"])
        cli.create_group(title)
        for g in list_groups_raw():
            if str(g.get("title") or "") == title:
                gid = g.get("itemGroupID") or g.get("id")
                if gid:
                    audit("config.group.create", f"{gid}:{title}")
                    return {"success": True, "group": {"id": int(gid), "title": title}}
        return JSONResponse({"success": False, "error": "create 后 getList 未回读到分组"}, status_code=502)
    except Exception as e:  # noqa: BLE001
        return JSONResponse({"success": False, "error": str(e)[:200]}, status_code=502)

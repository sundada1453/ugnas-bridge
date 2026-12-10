#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SSO 网关桥接路由（v2.2 包 2，QA37 P1-1 修复后）：
- GET/PUT /api/sso/credentials：网关代登凭据托管（key → {username,password}，仅管理台读写）
  存储走 config.put_cfg/get_cfg 加密列（k/enc/salt/ts），key=sso_credentials；
- 保存成功后尽力推送 NAS 网关凭据文件（app-credentials.json，600）：
  SSH 通道由环境变量提供（UGNAS_SSO_PUSH_HOST/PORT/USER/PASS，目标路径 UGNAS_SSO_PUSH_FILE），
  未配置/不可达时降级为「保存+加密落库+/api/sso/credentials/export 导出」闭环，响应带 warning。
凭据不落聊天/日志。"""
from __future__ import annotations

import base64
import json
import os
import subprocess

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/sso", tags=["sso"])

CREDS_KEY = "sso_credentials"       # config 表加密 key，值: {"value": JSON {app: {username, password}}}
CRED_FILE_DEFAULT = "/volume1/docker/ugnas-sso/app-credentials.json"
PUSH_TIMEOUT = 15                   # SSH 单次推送超时（秒）


def _load() -> dict:
    from web.api.config import get_cfg
    v = get_cfg(CREDS_KEY)
    if not v:
        return {}
    try:
        return json.loads(v.get("value") or "{}") or {}
    except Exception:  # noqa: BLE001
        return {}


def _save(creds: dict) -> None:
    from web.api.config import put_cfg
    put_cfg(CREDS_KEY, {"value": json.dumps(creds, ensure_ascii=False)})


@router.get("/credentials")
def get_credentials():
    """返回凭据清单（口令打码，管理台显示用户名/是否已配）。"""
    out = {}
    for app, c in _load().items():
        out[app] = {"username": c.get("username", ""),
                    "password_set": bool(c.get("password"))}
    return {"success": True, "credentials": out}


@router.put("/credentials")
async def set_credentials(request: Request):
    """保存单应用凭据（body: {app, username, password}）；随后尽力推送网关凭据文件。"""
    body = await request.json()
    app = str((body or {}).get("app") or "").strip()
    if not app or not app.replace("-", "").isalnum():
        return {"success": False, "error": "invalid app name"}
    username = str((body or {}).get("username") or "")
    password = str((body or {}).get("password") or "")
    creds = _load()
    cur = creds.get(app) or {}
    creds[app] = {"username": username or cur.get("username", ""),
                  "password": password or cur.get("password", "")}
    _save(creds)
    out = {"success": True, "apps": sorted(creds)}
    push_ok, push_err = push_credentials_file()
    if not push_ok:
        # 降级闭环：加密落库已完成，凭据可经 /api/sso/credentials/export 导出后手工放入网关
        out["warning"] = ("网关凭据文件未推送：%s（已加密落库，可经 GET /api/sso/credentials/export 导出）"
                          % (push_err or "unknown"))
    return out


@router.get("/credentials/export")
def export_credentials():
    """网关 credentials 文件内容（JSON，网关格式）；仅管理台调用。"""
    return {"success": True, "content": json.dumps(_load(), ensure_ascii=False)}


# ---------- 网关凭据文件推送（QA37 P1-1：保存后同步 NAS） ----------

def push_credentials_file(creds: dict | None = None, timeout: int = PUSH_TIMEOUT) -> tuple:
    """把凭据写到 NAS 网关凭据文件（600，tmp+rename 原子落盘）。

    SSH 通道（华为云 → NAS）：UGNAS_SSO_PUSH_HOST 必配，PORT/USER/PASS/FILE 可选。
    未配置或不可达返回 (False, 原因)，由调用方降级为 warning，不阻塞保存。
    """
    host = os.environ.get("UGNAS_SSO_PUSH_HOST", "").strip()
    if not host:
        return False, "push 通道未配置（UGNAS_SSO_PUSH_HOST 未设置）"
    if creds is None:
        creds = _load()
    content = json.dumps(creds, ensure_ascii=False)
    path = os.environ.get("UGNAS_SSO_PUSH_FILE", CRED_FILE_DEFAULT).strip() or CRED_FILE_DEFAULT
    port = os.environ.get("UGNAS_SSO_PUSH_PORT", "22").strip() or "22"
    user = os.environ.get("UGNAS_SSO_PUSH_USER", "root").strip() or "root"
    pw = os.environ.get("UGNAS_SSO_PUSH_PASS", "")
    b64 = base64.b64encode(content.encode()).decode()
    remote = ("echo '%s' | base64 -d > '%s.tmp' && chmod 600 '%s.tmp' && "
              "mv '%s.tmp' '%s'" % (b64, path, path, path, path))
    try:
        import paramiko  # 生产 venv 若无则退回 sshpass
        cli = paramiko.SSHClient()
        cli.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        cli.connect(host, port=int(port), username=user, password=pw, timeout=timeout,
                    allow_agent=False, look_for_keys=False)
        try:
            _, out, err = cli.exec_command(remote, timeout=timeout)
            rc = out.channel.recv_exit_status()
            if rc == 0:
                return True, ""
            return False, ("ssh exit=%d %s" % (rc, (err.read() or b"").decode("utf-8", "ignore")[:120]))
        finally:
            cli.close()
    except ImportError:
        pass
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:160]
    # sshpass 兜底（无 paramiko 时）
    if not pw:
        return False, "push 通道未配置口令（UGNAS_SSO_PUSH_PASS）"
    try:
        r = subprocess.run(
            ["sshpass", "-p", pw, "ssh", "-p", port, "-o", "StrictHostKeyChecking=no",
             "-o", "ConnectTimeout=%d" % timeout, "-o", "NumberOfPasswordPrompts=1",
             "%s@%s" % (user, host), remote],
            capture_output=True, text=True, timeout=timeout + 5)
        if r.returncode == 0:
            return True, ""
        return False, ("ssh exit=%d %s" % (r.returncode, (r.stderr or r.stdout or "")[:120]))
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:160]


# ---------- 卡片 URL 迁移（docs/36 §5：逐应用粒度 + 快照回滚） ----------

MIGRATE_PORT_MAP = {8097: 28081, 5244: 28082}   # 应用原端口 → 网关端口


def _get_flag() -> bool:
    from web.api.config import get_cfg
    v = get_cfg("sso_gateway")
    return bool(v and str((v or {}).get("enabled", "")).lower() in ("1", "true", "yes"))


def _set_flag(on: bool):
    from web.api.config import put_cfg
    put_cfg("sso_gateway", {"enabled": bool(on)})


@router.get("/gateway")
def gateway_state():
    return {"success": True, "enabled": _get_flag()}


@router.post("/gateway")
async def set_gateway_state(request: Request):
    body = await request.json()
    on = bool((body or {}).get("enabled"))
    _set_flag(on)
    return {"success": True, "enabled": on}


@router.post("/migrate")
def migrate_cards(request: Request):
    """两卡 URL 8097→28081、5244→28082（仅动 URL，卡名/图标/分组不动）。

    迁移前存 cards 快照（state/sso-migrate-snapshot-<ts>.json），回退用
    /migrate/rollback 依据快照恢复。
    """
    import time as _t
    from sunpanel.internal import PanelInternal
    from web.api.sync import _panel
    pi, sp, _adm = _panel()
    if pi is None or not (sp or {}).get("base"):
        return {"success": False, "error": "panel not configured"}
    from sunpanel.client import SunPanelClient
    cli = SunPanelClient(sp["base"], sp["token"])
    pi.login()
    items = pi.list_cards() or []
    targets = []
    for it in items:
        on = str(it.get("onlyName") or "")
        port = None
        if on == "ugnas-8097":
            port = 8097
        elif on == "ugnas-5244":
            port = 5244
        if port:
            targets.append((it, port))
    if len(targets) != 2:
        return {"success": False, "error": f"目标卡数量异常: {len(targets)}"}
    # 快照
    snap = {"ts": int(_t.time()), "cards": []}
    for it, port in targets:
        snap["cards"].append({"onlyName": it.get("onlyName"), "url": it.get("url"),
                              "title": it.get("title"), "itemGroupID": it.get("itemGroupID"),
                              "icon": it.get("icon")})
    os.makedirs("state", exist_ok=True)
    snap_path = f"state/sso-migrate-snapshot-{snap['ts']}.json"
    with open(snap_path, "w") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    # 迁移（update_item 仅 URL 字段）
    changed = []
    for it, port in targets:
        gw_port = MIGRATE_PORT_MAP[port]
        old_url = str(it.get("url") or "")
        new_url = old_url.replace(f"/open/{port}", f"/open/{gw_port}")
        if new_url == old_url:
            return {"success": False, "error": f"{it.get('onlyName')} URL 无 /open/{port} 形态: {old_url[:60]}"}
        cli.update_item(it.get("onlyName"), url=new_url)
        changed.append({"onlyName": it.get("onlyName"), "from": old_url, "to": new_url})
    return {"success": True, "changed": changed, "snapshot": snap_path}


@router.post("/migrate/rollback")
def rollback_cards():
    """按最近快照恢复两卡原 URL。

    QA37 P1-2：快照内容先校验——非空 URL 的 host 必须与 UGNAS_BRIDGE_BASE 的 host
    一致（单测假数据曾污染生产快照目录），不符即整体拒绝执行。
    """
    import glob
    from urllib.parse import urlparse
    snaps = sorted(glob.glob("state/sso-migrate-snapshot-*.json"))
    if not snaps:
        return {"success": False, "error": "no snapshot"}
    with open(snaps[-1]) as f:
        snap = json.load(f)
    base = os.environ.get("UGNAS_BRIDGE_BASE", "").strip()
    if not base:
        return {"success": False, "error": "快照校验失败：UGNAS_BRIDGE_BASE 未配置，无法验证快照来源"}
    base_host = (urlparse(base).hostname or "").lower()
    bad = []
    for c in snap.get("cards", []):
        u = str(c.get("url") or "")
        try:
            h = (urlparse(u).hostname or "").lower()
        except Exception:  # noqa: BLE001
            h = None
        if not h or h != base_host:
            bad.append({"onlyName": c.get("onlyName"), "url": u[:60]})
    if bad:
        # 拒绝执行：疑似假快照/污染快照，绝不写面板
        return {"success": False,
                "error": f"快照校验失败：{len(bad)} 条 URL host 与 UGNAS_BRIDGE_BASE({base_host}) 不符，拒绝回滚",
                "suspect": bad, "snapshot": snaps[-1]}
    from sunpanel.internal import PanelInternal
    from web.api.sync import _panel
    pi, sp, _adm = _panel()
    if pi is None or not (sp or {}).get("base"):
        return {"success": False, "error": "panel not configured"}
    from sunpanel.client import SunPanelClient
    cli = SunPanelClient(sp["base"], sp["token"])
    pi.login()
    restored = []
    for c in snap.get("cards", []):
        cli.update_item(c.get("onlyName"), url=c.get("url"))
        restored.append({"onlyName": c.get("onlyName"), "url": c.get("url")})
    return {"success": True, "restored": restored, "snapshot": snaps[-1]}

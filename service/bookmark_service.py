#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""书签同步服务（v2.1c · docs/30 §M4）。

- 任意网页收藏（原始 URL，不经 /open 桥接，无免登录语义）；
- 同步到 Sun-Panel 独立分组（默认「常用入口」，可配）；
- 卡片 onlyName = `ugnas-bm-<id>`：URL 非本桥 open 地址 → 按 URL 签名归属
  自动归 unmanaged，**不参与应用四态**（书签有自己的同步管道，避免误删误改）；
- 图标三级回退：dashboard-icons（域名 kebab）→ 站点 favicon（link 解析 + /favicon.ico）→ 空（面板显示首字母）。
"""
from __future__ import annotations

import re
import time
from typing import Dict, List, Optional
from urllib.parse import urlparse

from store.db import connect

BM_PREFIX = "ugnas-bm-"
DEFAULT_GROUP = "常用入口"


def _now() -> int:
    return int(time.time())


def _valid_url(url: str) -> bool:
    try:
        p = urlparse(url or "")
        return p.scheme in ("http", "https") and bool(p.hostname)
    except Exception:  # noqa: BLE001
        return False


class BookmarkService:
    def __init__(self, client, group: str = DEFAULT_GROUP):
        """client: SunPanelClient（OpenAPI）；group: 面板目标分组名。"""
        self.client = client
        self.group = group or DEFAULT_GROUP
        self._group_id: Optional[int] = None

    # ---------- 分组 ----------
    def ensure_group(self) -> Optional[int]:
        """目标分组 id；不存在则创建并 getList 回读（P2-3：create 不回传 id）。"""
        if self._group_id:
            return self._group_id
        try:
            for g in self.client.list_groups():
                if (g.get("title") or "") == self.group:
                    gid = g.get("itemGroupID") or g.get("id")
                    if gid:
                        self._group_id = int(gid)
                        return self._group_id
            self.client.create_group(self.group)
            for g in self.client.list_groups():
                if (g.get("title") or "") == self.group:
                    gid = g.get("itemGroupID") or g.get("id")
                    if gid:
                        self._group_id = int(gid)
                        return self._group_id
        except Exception:  # noqa: BLE001
            return None
        return None

    # ---------- CRUD ----------
    def add(self, title: str, url: str, group_name: str = "") -> dict:
        title = (title or "").strip() or (urlparse(url).hostname or "").strip()
        url = (url or "").strip()
        if not _valid_url(url):
            return {"success": False, "error": "URL 需为 http(s):// 且含域名"}
        c = connect()
        try:
            dup = c.execute("SELECT id FROM bookmarks WHERE url=?", (url,)).fetchone()
            if dup:
                return {"success": False, "error": "该书签 URL 已存在", "id": dup["id"]}
            with c:
                cur = c.execute(
                    "INSERT INTO bookmarks(title,url,group_name,icon,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                    (title, url, (group_name or "").strip(), "", _now(), _now()))
                bid = cur.lastrowid
        finally:
            c.close()
        return {"success": True, "id": bid}

    def update(self, bid: int, title: str = "", url: str = "", group_name: str = "") -> dict:
        c = connect()
        try:
            row = c.execute("SELECT * FROM bookmarks WHERE id=?", (bid,)).fetchone()
            if not row:
                return {"success": False, "error": "bookmark not found"}
            if url:
                url = url.strip()
                if not _valid_url(url):
                    return {"success": False, "error": "URL 需为 http(s):// 且含域名"}
            with c:
                c.execute("UPDATE bookmarks SET title=?, url=?, group_name=?, updated_at=? WHERE id=?",
                          ((title or row["title"]).strip(), url or row["url"],
                           (group_name or row["group_name"]).strip(), _now(), bid))
        finally:
            c.close()
        return {"success": True}

    def delete(self, bid: int, remove_panel: bool = True) -> dict:
        c = connect()
        try:
            row = c.execute("SELECT only_name FROM bookmarks WHERE id=?", (bid,)).fetchone()
        finally:
            c.close()
        if not row:
            return {"success": False, "error": "bookmark not found"}
        panel_removed = None
        if remove_panel and row["only_name"]:
            try:
                from sunpanel.internal import PanelInternal
                from web.api.sync import _panel
                pi, _sp, _adm = _panel()
                if pi is not None:
                    r = pi.delete_items_by_names([row["only_name"]])
                    panel_removed = r
            except Exception as e:  # noqa: BLE001
                panel_removed = {"error": str(e)[:160]}
        c = connect()
        try:
            with c:
                c.execute("DELETE FROM bookmarks WHERE id=?", (bid,))
        finally:
            c.close()
        return {"success": True, "panel": panel_removed}

    def list(self) -> List[dict]:
        c = connect()
        try:
            rows = c.execute("SELECT id,title,url,group_name,icon,only_name,updated_at "
                             "FROM bookmarks ORDER BY id").fetchall()
        finally:
            c.close()
        return [dict(r) for r in rows]

    def get(self, bid: int) -> Optional[dict]:
        c = connect()
        try:
            r = c.execute("SELECT * FROM bookmarks WHERE id=?", (bid,)).fetchone()
        finally:
            c.close()
        return dict(r) if r else None

    def set_only_name(self, bid: int, only_name: str) -> None:
        c = connect()
        try:
            with c:
                c.execute("UPDATE bookmarks SET only_name=?, updated_at=? WHERE id=?",
                          (only_name, _now(), bid))
        finally:
            c.close()

    def set_icon(self, bid: int, icon: str) -> None:
        c = connect()
        try:
            with c:
                c.execute("UPDATE bookmarks SET icon=?, updated_at=? WHERE id=?",
                          (icon, _now(), bid))
        finally:
            c.close()

    # ---------- 面板同步 ----------
    def sync(self, icon_resolver=None) -> dict:
        """全量同步：新建/更新/删除面板书签卡。

        icon_resolver: f(bookmark) -> icon_url（三级回退，注入便于测试）。
        """
        gid = self.ensure_group()
        if not gid:
            return {"success": False, "error": f"无法定位/创建面板分组「{self.group}」"}
        books = self.list()
        created = updated = skipped = failed = 0
        errors = []
        for b in books:
            on = b["only_name"] or f"{BM_PREFIX}{b['id']}"
            icon = b["icon"]
            if not icon and icon_resolver:
                try:
                    icon = icon_resolver(b) or ""
                    if icon:
                        self.set_icon(b["id"], icon)
                except Exception:  # noqa: BLE001
                    icon = ""
            try:
                cur = self.client.get_card(on)
                if not cur:
                    self.client.create_item(on, b["title"], b["url"], icon_url=icon,
                                            item_group_id=gid)
                    created += 1
                else:
                    ic = cur.get("icon")
                    cur_icon = (ic or {}).get("src") if isinstance(ic, dict) else (cur.get("iconUrl") or "")
                    ch = ((cur.get("title") or "") != b["title"]
                          or (cur.get("url") or "") != b["url"]
                          or (cur_icon or "") != icon
                          or int(cur.get("itemGroupID") or 0) != int(gid))
                    if ch:
                        self.client.update_item(on, title=b["title"], url=b["url"],
                                                iconUrl=icon or None, itemGroupID=gid)
                        updated += 1
                    else:
                        skipped += 1
                if b["only_name"] != on:
                    self.set_only_name(b["id"], on)
            except Exception as e:  # noqa: BLE001
                failed += 1
                errors.append({"only_name": on, "error": str(e)[:160]})
        # 删除面板上的孤儿书签卡（书签已从本库删除但面板卡仍在）
        removed = 0
        try:
            want = {b["only_name"] or f"{BM_PREFIX}{b['id']}" for b in books}
            from sunpanel.internal import PanelInternal
            from web.api.sync import _panel
            pi, _sp, _adm = _panel()
            if pi is not None:
                items = pi.list_cards() or []
                orphans = [it.get("onlyName") for it in items
                           if str(it.get("onlyName") or "").startswith(BM_PREFIX)
                           and str(it.get("onlyName")) not in want]
                if orphans:
                    r = pi.delete_items_by_names(orphans)
                    removed = len(r.get("deleted") or [])
        except Exception as e:  # noqa: BLE001
            errors.append({"orphan": str(e)[:160]})
        return {"success": failed == 0, "created": created, "updated": updated,
                "skipped": skipped, "removed": removed, "failed": failed,
                "group_id": gid, "errors": errors}


# ---------- favicon 三级回退（域名维度） ----------

def bookmark_icon_resolver(health_host_hint: str = ""):
    """返回 f(bookmark)->icon_url：dashboard-icons(域名 kebab) → 站点 favicon → ""。"""
    import requests

    from sunpanel.icon import CDN, kebab

    def exists(slug: str) -> bool:
        try:
            return requests.head(CDN.format(slug=slug), timeout=6, allow_redirects=True).status_code == 200
        except Exception:  # noqa: BLE001
            return False

    def fetch_icon(base: str) -> str:
        try:
            r = requests.get(base + "/", timeout=6, verify=False, headers={"User-Agent": "Mozilla/5.0"})
            if r.status_code == 200:
                m = re.search(r'<link[^>]+rel=["\'][^"\']*icon[^"\']*["\'][^>]*>', r.text[:200000], re.I)
                if m:
                    h = re.search(r'href=["\']([^"\']+)["\']', m.group(0), re.I)
                    if h:
                        u = h.group(1)
                        iu = u if u.startswith("http") else base + ("" if u.startswith("/") else "/") + u
                        ri = requests.get(iu, timeout=6, verify=False)
                        ct = (ri.headers.get("content-type") or "").lower()
                        if ri.status_code == 200 and ("image" in ct or ri.content[:4] in (b"\x89PNG", b"GIF8")) \
                                and len(ri.content) <= 512 * 1024:
                            return iu
        except Exception:  # noqa: BLE001
            pass
        try:
            r = requests.get(base + "/favicon.ico", timeout=6, verify=False)
            ct = (r.headers.get("content-type") or "").lower()
            if r.status_code == 200 and ("image" in ct or r.content[:4] in (b"\x89PNG", b"GIF8")) \
                    and len(r.content) <= 512 * 1024:
                return base + "/favicon.ico"
        except Exception:  # noqa: BLE001
            pass
        return ""

    def resolve(b: dict) -> str:
        host = (urlparse(b["url"]).hostname or "").lower()
        if not host:
            return ""
        slug = kebab(host.split(".")[0])
        if slug and exists(slug):
            return CDN.format(slug=slug)
        p = urlparse(b["url"])
        base = f"{p.scheme or 'http'}://{host}" + (f":{p.port}" if p.port else "")
        return fetch_icon(base)
    return resolve

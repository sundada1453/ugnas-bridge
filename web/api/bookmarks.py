#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""书签路由（v2.1c M4）：增删改查 + 全量同步 + 图标补齐。

书签卡 onlyName=ugnas-bm-<id>，URL 为原始外部地址 → 按 URL 签名归属为
unmanaged，不参与应用四态；本路由是书签自己的同步管道。
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from service.bookmark_service import DEFAULT_GROUP, BookmarkService, bookmark_icon_resolver
from store.db import audit
from web.api.config import get_cfg

router = APIRouter(prefix="/api/bookmarks", tags=["bookmarks"])


def _group() -> str:
    bg = get_cfg("bookmark_group")
    return (bg or {}).get("group", DEFAULT_GROUP) if isinstance(bg, dict) else DEFAULT_GROUP


def _client():
    sp = get_cfg("sunpanel") or {}
    if not sp.get("base"):
        return None
    from sunpanel.client import SunPanelClient
    return SunPanelClient(sp["base"], sp["token"])


@router.get("")
def list_bookmarks():
    return {"success": True, "bookmarks": BookmarkService(_client(), group=_group()).list()}


@router.post("")
async def add_bookmark(request: Request):
    body = await request.json()
    svc = BookmarkService(_client(), group=_group())
    r = svc.add(str((body or {}).get("title") or ""),
                str((body or {}).get("url") or ""),
                str((body or {}).get("group_name") or ""))
    if r.get("success"):
        audit("bookmark.add", str(r.get("id")))
    return r


@router.put("/{bid}")
async def update_bookmark(bid: int, request: Request):
    body = await request.json()
    svc = BookmarkService(_client(), group=_group())
    r = svc.update(bid, str((body or {}).get("title") or ""),
                   str((body or {}).get("url") or ""),
                   str((body or {}).get("group_name") or ""))
    if r.get("success"):
        audit("bookmark.update", str(bid))
    return r


@router.delete("/{bid}")
async def delete_bookmark(bid: int, remove_panel: bool = True):
    svc = BookmarkService(_client(), group=_group())
    r = svc.delete(bid, remove_panel=remove_panel)
    if r.get("success"):
        audit("bookmark.delete", str(bid))
    return r


@router.post("/sync")
def sync_bookmarks():
    """全量同步到面板独立分组（新建/更新/孤儿清理）。"""
    cli = _client()
    if cli is None:
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    svc = BookmarkService(cli, group=_group())
    r = svc.sync(icon_resolver=bookmark_icon_resolver())
    audit("bookmark.sync", f"c{r.get('created')}/u{r.get('updated')}/r{r.get('removed')}")
    return r


@router.post("/fix-icons")
def fix_bookmark_icons():
    """只补图标（不碰标题/URL/分组），已配图标跳过。"""
    cli = _client()
    if cli is None:
        return JSONResponse({"success": False, "error": "Sun-Panel 未配置"}, status_code=400)
    svc = BookmarkService(cli, group=_group())
    resolver = bookmark_icon_resolver()
    updated, unmatched = [], []
    for b in svc.list():
        if b["icon"]:
            continue
        icon = resolver(b)
        if icon:
            svc.set_icon(b["id"], icon)
            on = b["only_name"] or f"ugnas-bm-{b['id']}"
            try:
                svc.client.update_item(on, iconUrl=icon)
                updated.append({"id": b["id"], "title": b["title"], "icon": icon})
            except Exception as e:  # noqa: BLE001
                unmatched.append({"id": b["id"], "error": str(e)[:160]})
        else:
            unmatched.append({"id": b["id"], "title": b["title"]})
    return {"success": True, "updated": updated, "unmatched": unmatched}

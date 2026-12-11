#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图标三级回退（F3-3）：dashboard-icons → 应用 favicon（本地缓存）→ 手动。"""
from __future__ import annotations

import os
import re
from typing import Callable, Optional, Tuple

CDN = "https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/{slug}.svg"
ALIASES = {
    # 媒体 / 网盘
    "emby": "emby", "embyx": "emby", "jellyfin": "jellyfin", "plex": "plex",
    "openlist": "openlist", "alist": "alist", "clouddrive2": "clouddrive",
    "icloudpd": "icloud", "smartstrm": "streamlink", "pansou": "openlist",
    # 下载 / 同步
    "qbittorrent": "qbittorrent", "transmission": "transmission",
    "douk-downloader": "tiktok", "quark-auto-save": "quark",
    "taosync": "syncthing", "lx-sync-server": "musicbrainz", "nasave-dl": "downloader",
    # 笔记 / 安全 / 工具
    "siyuan": "siyuan", "vaultwarden": "vaultwarden", "nextcloud": "nextcloud",
    "immich": "immich", "gitea": "gitea", "onlyoffice-portal": "onlyoffice",
    "onlyoffice-documentserver": "onlyoffice", "filebrowser": "filebrowser",
    "easynode": "terminal", "omnibox": "plex", "neko-master": "nekobox",
    "tripstar": "traefik", "metatube": "metatube", "tvbox-aggregator": "tvbox",
    "pansou2": "openlist", "7zip": "7zip", "zrok-agent": "zrok", "zrok": "zrok",
    "zeronews": "news", "tailscale": "tailscale", "sun-panel": "sunpanel",
    "sunpanel": "sunpanel", "ugnas-bridge-src": "docker", "ugnas-bridge": "docker",
    "clash": "clash", "clash-verge": "clash", "mihomo": "clash", "owjdxb": "router",
    "douk": "tiktok", "quark": "quark", "db-online": "postgres", "db-online-postgres": "postgres",
    "pansou-api": "openlist", "adguard": "adguard-home", "homeassistant": "home-assistant",
    "claude": "claude", "openai": "openai", "telegram": "telegram",
}

# 容器名里的噪音后缀：tvbox-aggregator-tvbox-1 / db_online_postgres / xxx-app-1
_SUFFIX_RE = re.compile(r"(-(app|web|server|svc|service|container|docker|latest|1|2|3))+$")


def kebab(name: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", (name or "").strip().lower()).strip("-")
    return ALIASES.get(s, s)


def app_key(name: str) -> str:
    """同一应用的归一化键：tvbox-aggregator-tvbox-1 与 tvbox-aggregator 视为同一个。"""
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", (name or "").strip().lower()).strip("-")
    base = _SUFFIX_RE.sub("", raw)
    return ALIASES.get(base, base)


def slug_candidates(name: str) -> list:
    """把容器名拆成几个候选 slug，提高命中率（去掉 _postgres/-tvbox-1/-app-1 这类噪音）。"""
    raw = re.sub(r"[^a-zA-Z0-9]+", "-", (name or "").strip().lower()).strip("-")
    out = []
    for base in (raw, _SUFFIX_RE.sub("", raw), raw.split("-")[0]):
        for cand in (ALIASES.get(base, base), base):
            if cand and cand not in out:
                out.append(cand)
    return out


_PALETTE = ["#2f6feb", "#1f9d55", "#9c4221", "#6b46c1", "#0e7490", "#b45309", "#be185d", "#475569"]


def _letter_svg(name: str) -> str:
    """内置兜底图标：取应用名首字母 + 稳定配色，保证面板里不出现白块。"""
    letter = (name or "?").strip()[:1].upper() or "?"
    color = _PALETTE[abs(hash(letter)) % len(_PALETTE)]
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">'
            f'<rect width="64" height="64" rx="14" fill="{color}"/>'
            '<text x="32" y="42" text-anchor="middle" font-family="system-ui,-apple-system,Segoe UI,sans-serif" '
            f'font-size="30" font-weight="600" fill="#ffffff">{letter}</text></svg>')


def resolve(name: str, port: int,
            cdn_exists: Optional[Callable[[str], bool]] = None,
            favicon_fetch: Optional[Callable[[int], Optional[bytes]]] = None,
            cache_dir: str = "",
            public_base: str = "") -> Tuple[str, str]:
    """返回 (icon_url, source)。source ∈ dashboard|favicon|manual。

    public_base 非空时 favicon 缓存对外用 `{public_base}/icons/app-<port>.png`
    （浏览器可达）；否则保持 file:// 本地路径。
    """
    if cdn_exists:
        for slug in slug_candidates(name):
            try:
                if cdn_exists(slug):
                    return CDN.format(slug=slug), "dashboard"
            except Exception:  # noqa: BLE001
                continue
    if favicon_fetch:
        data = favicon_fetch(port)
        if data:
            d = cache_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state", "icons")
            os.makedirs(d, exist_ok=True)
            p = os.path.join(d, f"app-{port}.png")
            with open(p, "wb") as f:
                f.write(data)
            if public_base:
                return f"{public_base.rstrip('/')}/icons/app-{port}.png", "favicon"
            return f"file://{p}", "favicon"
    # 第 4 级：内置字母底图（CDN 无此应用 + 抓不到 favicon 时兜底，避免面板白块）
    if public_base:
        d = cache_dir or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "state", "icons")
        try:
            os.makedirs(d, exist_ok=True)
            fname = f"app-{port}.svg"
            with open(os.path.join(d, fname), "w", encoding="utf-8") as f:
                f.write(_letter_svg(name))
            return f"{public_base.rstrip('/')}/icons/{fname}", "letter"
        except Exception:  # noqa: BLE001
            return "", "manual"
    return "", "manual"

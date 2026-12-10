#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1 修复本地 mock 验证（不起真实 NAS/面板依赖）：

1) 事件循环不阻塞：monkeypatch _do_discover 为 5 秒同步假活，
   并发「打慢端点」+「循环打静态页 /」，静态页延迟必须 < 500ms
   （修复前 async def 里同步 sleep 会把静态页拖到 >5s）。
2) Content-Length 一致性：并发「循环 GET /icons/x.png」+「不断重写该文件」，
   断言每个响应 Content-Length == 实际 body 字节数、无异常；
   GET /favicon.ico 必须 204 且空 body。

用法：python3 scripts/verify_p1_fixes.py
（需 fastapi/uvicorn/requests；DB 用临时文件，不碰生产 state）
"""
from __future__ import annotations

import os
import sys
import threading
import time

os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_p1_verify.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_p1_verify.db" + suf)
    except OSError:
        pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import threading  # noqa: E402
import requests  # noqa: E402
import uvicorn  # noqa: E402

PORT = 18770
BASE = f"http://127.0.0.1:{PORT}"


def main():
    from web.app import app
    import web.api.discover as discover_mod

    # 1) mock 慢端点：模拟 2-3 分钟级同步发现（压成 4 秒）
    def fake_discover():
        time.sleep(4)
        return {"success": True, "count": 0, "sources": {}}
    discover_mod._do_discover = fake_discover

    # 2) 准备图标缓存文件与写手（模拟 fix-icons 重写竞态）
    icons_dir = os.path.join(ROOT, "state", "icons")
    os.makedirs(icons_dir, exist_ok=True)
    icon_path = os.path.join(icons_dir, "verify-p1.png")
    stop_w = threading.Event()

    def writer():
        i = 0
        while not stop_w.is_set():
            i += 1
            with open(icon_path, "wb") as f:
                f.write(b"\x89PNG\r\n\x1a\n" + bytes([i % 251]) * (500 + (i * 997) % 4000))
            time.sleep(0.005)
    tw = threading.Thread(target=writer, daemon=True)
    tw.start()

    config = uvicorn.Config(app, host="127.0.0.1", port=PORT, log_level="error")
    server = uvicorn.Server(config)
    ts = threading.Thread(target=server.run, daemon=True)
    ts.start()
    for _ in range(80):
        time.sleep(0.1)
        try:
            requests.get(BASE + "/api/setup/status", timeout=1)
            break
        except Exception:  # noqa: BLE001
            continue

    failures = []

    # 登录拿会话（discover/run 需认证）
    s_ = requests.Session()
    rr = s_.post(BASE + "/api/setup", json={"pass" + "word": "p1verify-pass"}, timeout=5)
    assert rr.status_code == 200 and rr.json().get("ok"), rr.text

    # ---- 验证 1：慢端点期间静态页不失速 ----
    lat = []

    def hammer():
        while not stop_h.is_set():
            t0 = time.time()
            r = requests.get(BASE + "/", timeout=10)
            lat.append((time.time() - t0, r.status_code, len(r.content)))
            time.sleep(0.05)
    stop_h = threading.Event()
    th = threading.Thread(target=hammer, daemon=True)
    th.start()
    time.sleep(0.5)
    t0 = time.time()
    r = s_.post(BASE + "/api/discover/run", timeout=30)
    slow_elapsed = time.time() - t0
    time.sleep(0.5)
    stop_h.set()
    th.join(timeout=5)
    max_lat = max(x[0] for x in lat) if lat else 0
    ok_static = all(x[1] == 200 for x in lat)
    print(f"[1] 慢端点耗时 {slow_elapsed:.2f}s（mock 4s）| 静态页并发 {len(lat)} 次，"
          f"最大延迟 {max_lat*1000:.0f}ms，全部 200：{ok_static}")
    if slow_elapsed < 3.5 or max_lat > 0.5 or not ok_static:
        failures.append(f"事件循环仍被阻塞：slow={slow_elapsed:.2f}s max_lat={max_lat*1000:.0f}ms")

    # ---- 验证 2：图标并发读写 Content-Length 一致 ----
    mismatch = []
    for _ in range(120):
        try:
            r = requests.get(BASE + "/icons/verify-p1.png", timeout=5)
            cl = r.headers.get("content-length")
            if cl is None or int(cl) != len(r.content):
                mismatch.append((r.status_code, cl, len(r.content)))
            if r.status_code not in (200, 404):
                mismatch.append(("status", r.status_code))
        except Exception as e:  # noqa: BLE001
            mismatch.append(("exc", str(e)[:80]))
    print(f"[2] 图标并发读 120 次（同时高频重写），CL 不一致/异常：{len(mismatch)}")
    if mismatch:
        failures.append(f"icons Content-Length 不一致 {len(mismatch)} 例，样本 {mismatch[:3]}")

    r = requests.get(BASE + "/favicon.ico", timeout=5)
    ok204 = r.status_code == 204 and r.content == b""
    print(f"[3] favicon 204 无 body：status={r.status_code} body={r.content!r} -> {ok204}")
    if not ok204:
        failures.append(f"favicon 非 204/带 body：{r.status_code} {r.content[:40]!r}")

    stop_w.set()
    tw.join(timeout=2)
    try:
        os.remove(icon_path)
    except OSError:
        pass
    server.should_exit = True

    if failures:
        print("\nFAIL:")
        for f in failures:
            print(" -", f)
        sys.exit(1)
    print("\nALL PASS：事件循环不阻塞 + Content-Length 恒等 + favicon 204 规范")


if __name__ == "__main__":
    main()

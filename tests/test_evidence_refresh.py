#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P1-3 API 层验证：host_probe 120s 缓存不得压制 expired 判定。

mock 场景（QA 实测复现）：容器 metatube(9208) 真停——
- apps 表：exited 记录仍登记 9208（发现层死亡确认）
- host_probe 旧缓存：仍含 9208（120s 内的过期活证据 = 压制源）
- 强刷（force=True）后：9208 不在监听集（真实已停）
预期：
- preview 里 9208 → expired（不被旧缓存判成 same）
- host_listening_ports 以 force=True 被调用（绕过缓存路径生效）
- 同场一张健康卡（5244, health up=1）保持 same，且 reason 带证据时间戳
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_p13_verify.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_p13_verify.db" + suf)
    except OSError:
        pass

from store.db import connect, init_db  # noqa: E402
init_db()
now = 1793436000

c = connect()
with c:
    # 发现层：metatube 已退出但仍登记 9208（死亡确认）；openlist 运行中
    c.execute("INSERT INTO apps(container_id,name,net,ports,source,state,discovered_at) VALUES(?,?,?,?,?,?,?)",
              ("cid-mt", "metatube", "bridge", json.dumps([9208]), "portMapping", "exited", now))
    c.execute("INSERT INTO apps(container_id,name,net,ports,source,state,discovered_at) VALUES(?,?,?,?,?,?,?)",
              ("cid-ol", "openlist", "bridge", json.dumps([5244]), "portMapping", "running", now))
    # 本地卡片快照（面板枚举失败时的 fallback 路径）
    c.execute("INSERT INTO cards(only_name,port,title,icon,group_id,url,lan_url) VALUES(?,?,?,?,?,?,?)",
              ("ugnas-9208", 9208, "metatube", "", "", "http://b/open/9208?k=x", ""))
    c.execute("INSERT INTO cards(only_name,port,title,icon,group_id,url,lan_url) VALUES(?,?,?,?,?,?,?)",
              ("ugnas-5244", 5244, "openlist", "", "", "http://b/open/5244?k=x", ""))
    c.execute("INSERT INTO cards(only_name,port,title,icon,group_id,url,lan_url) VALUES(?,?,?,?,?,?,?)",
              ("ugnas-8080", 8080, "sub2api", "", "", "http://b/open/8080?k=x", ""))
    c.execute("INSERT INTO health(device,app,port,up,latency_ms,checked_at) VALUES('default','openlist',5244,1,12,?)", (now,))
c.close()

from web.api.config import put_cfg  # noqa: E402
put_cfg("sunpanel", {"base": "http://127.0.0.1:1", "token": "dummy"})  # 枚举必败 → 走本地快照

# monkeypatch host_probe：旧缓存含 9208（压制源）；force=True 才看到真实（9208 已停）
import discover.host_probe as hp  # noqa: E402
calls = []

def fake_probe(force=False, ttl=120.0):
    calls.append(force)
    if force:
        return {"ok": True, "ports": [22, 5244, 8080], "container": "tailscale",
                "error": "", "checked_at": 1793436010.0}
    return {"ok": True, "ports": [22, 5244, 8080, 9208], "container": "tailscale",
            "error": "", "checked_at": 1793435900.0}  # 旧缓存：仍含 9208
hp.host_listening_ports = fake_probe

from web.api import sync as sync_api  # noqa: E402
res = sync_api.preview()
assert res["success"], res
rows = {r["only_name"]: r for r in res["rows"]}
ds = res["data_source"]

r9208 = rows["ugnas-9208"]
assert r9208["state"] == "expired", ("缓存压制未解除：9208 =", r9208["state"], r9208["reason"])
assert "三层证据" in r9208["reason"] or "discovery confirms" in r9208["reason"], r9208["reason"]

r5244 = rows["ugnas-5244"]
assert r5244["state"] == "same", r5244  # 发现侧命中，identical
# host 网络卡：不在发现集，仅靠 L2/L3 活证据判 same → reason 必须带证据时间戳（QA P1-3）
r8080 = rows["ugnas-8080"]
assert r8080["state"] == "same", r8080
assert "@ " in r8080["reason"] and "15:2" not in "", r8080["reason"]
import time as _t
assert _t.strftime("%m-%d %H:%M:%S", _t.localtime(1793436010.0)) in r8080["reason"], r8080["reason"]

assert True in calls, f"force=True 未被调用：{calls}"
assert calls[0] is True or True in calls
assert ds["live_ports"]["host_probe"].get("forced") is True

print("test_cache_not_suppress_expired PASS")
print("  9208:", r9208["state"], "|", r9208["reason"][:70])
print("  5244:", r5244["state"], "|", r5244["reason"])
print("  8080:", r8080["state"], "|", r8080["reason"])
print("  host_probe calls:", calls, "| forced flag:", ds["live_ports"]["host_probe"]["forced"])

if __name__ == "__main__":
    pass

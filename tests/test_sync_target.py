#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""同步目标分组 + adopt 单测（mock 客户端，不走网络）。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_stest.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_stest.db" + suf)
    except OSError:
        pass

from store.db import connect, init_db  # noqa: E402
init_db()


def test_default_target_majority_migration():
    """迁移初值：托管卡 group_id 众数（现网 ugnas 分组现状保持，行为零变化）。"""
    c = connect()
    with c:
        for gid in ("4", "4", "4", "13"):
            c.execute("INSERT INTO cards(only_name,port,title,icon,group_id,url) "
                      f"VALUES('ugnas-x-{gid}-' || random(), 1, 't', '', '{gid}', 'u')")
    from web.api.config import _default_sync_target
    st = _default_sync_target()
    assert st["group_id"] == 4, st  # 众数
    print("test_default_target_majority_migration PASS", st)


def test_set_and_get_sync_target():
    from web.api import config as cfgmod
    # 无设备登记时 get 返回空 dict（不抛错）
    st = cfgmod.get_sync_target()
    assert isinstance(st, dict)
    # 有设备（迁移生成）后 set → get 回读
    cfgmod.get_devices()  # 触发迁移（需要 ugreen 配置；无配置则空列表 → set 应报 device not found）
    devs = cfgmod.get_devices()
    if devs:
        r = cfgmod.set_sync_target(6, "AI")
        assert r["success"] and r["sync_target"] == {"group_id": 6, "group_name": "AI"}, r
        st = cfgmod.get_sync_target()
        assert st["group_id"] == 6, st
        print("test_set_and_get_sync_target PASS")
    else:
        r = cfgmod.set_sync_target(6, "AI")
        assert not r["success"], r
        print("test_set_and_get_sync_target PASS (no device: graceful)")


class FakeClient:
    def __init__(self):
        self.calls = []

    def create_item(self, on, title, url, icon_url="", item_group_id=None):
        self.calls.append(("create", on, title, url, item_group_id))
        return {"id": 1}

    def update_item(self, on, **kw):
        self.calls.append(("update", on, kw))
        return True

    def create_group(self, t):
        return {"itemGroupID": None}


def test_adopt_uses_target_group():
    """adopt 建卡：目标分组配置生效；only_name=ugnas-<port>；URL=bridge open。"""
    import service.sync_service as ssm
    from service.sync_service import SyncService
    svc = SyncService(FakeClient(), bridge_base="http://b:8770", key="K")
    # 复刻 _do_adopt 的 plan 构造（不依赖 get_cfg 网络）
    port, title = 8900, "登录 Peach"
    plan = svc.plan([{"state": "new", "only_name": f"ugnas-{port}", "port": port,
                      "new": {"title": title}}],
                    selected=[f"ugnas-{port}"], default_dispose="skip")
    for op in plan.ops:
        if op.action == "create":
            op.title = title
            op.group_id = 6
    res = svc.apply(plan, cards={})
    assert res["ok"] == 1 and res["fail"] == 0, res
    call = svc.client.calls[-1]
    assert call[0] == "create" and call[1] == "ugnas-8900" and call[2] == "登录 Peach", call
    assert call[3] == "http://b:8770/open/8900?k=K" and call[4] == 6, call
    print("test_adopt_uses_target_group PASS", call)


if __name__ == "__main__":
    test_default_target_majority_migration()
    test_set_and_get_sync_target()
    test_adopt_uses_target_group()

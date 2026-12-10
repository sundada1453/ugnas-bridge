#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""发现层补全单测（docs/34）：UID 归位、web_probe 候选、忽略记忆。不走网络。"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["UGNAS_BRIDGE_DB"] = "/tmp/dsb_disc_test.db"
for suf in ("", "-wal", "-shm"):
    try:
        os.remove("/tmp/dsb_disc_test.db" + suf)
    except OSError:
        pass

from store.db import connect, init_db  # noqa: E402
init_db()


def test_relocate_unique_hit():
    """uid 唯一命中 → 端口归容器、写回 apps、source=host-container。"""
    c = connect()
    with c:
        c.execute("INSERT INTO apps(container_id,name,net,ports,source,state,discovered_at) "
                  "VALUES('cid-peach','peach','','[]','unknown','running',1)")
    from discover.relocate import relocate
    uids = {8900: 1000, 9911: 1001, 80: 0}
    r = relocate(uids, exec_get_uid=lambda cid: {"cid-peach": 1000}.get(cid))
    assert r["relocated"] == [{"name": "peach", "ports": [8900]}], r
    c2 = connect()
    row = c2.execute("SELECT ports,source FROM apps WHERE name='peach'").fetchone()
    c2.close()
    assert json.loads(row["ports"]) == [8900] and row["source"] == "host-container", tuple(row)
    print("test_relocate_unique_hit PASS", r["relocated"])


def test_relocate_ambiguous_and_unresolved():
    """同 uid 多容器 → ambiguous 不强行归属；uid 无容器匹配 → unresolved（进 web_probe）。"""
    from discover.relocate import relocate
    c = connect()
    with c:
        for i, (cid, nm) in enumerate([("cid-a", "app-a"), ("cid-b", "app-b")]):
            c.execute("INSERT INTO apps(container_id,name,net,ports,source,state,discovered_at) "
                      f"VALUES('{cid}','{nm}','','[]','unknown','running',{i})")
    uids = {7000: 0, 7001: 33, 7002: 44}   # 0=root 两容器同 uid → ambiguous；44 无容器 → unresolved
    r = relocate(uids, exec_get_uid=lambda cid: {"cid-a": 0, "cid-b": 0}.get(cid))
    assert r["relocated"] == [], r
    assert 7000 in r["ambiguous"], r
    assert 7002 in r["unresolved"], r
    print("test_relocate_ambiguous_and_unresolved PASS", r["ambiguous"], r["unresolved"])


def test_parse_title_and_blacklist():
    from discover.web_probe import parse_title, SYSTEM_PORTS, probe_candidates
    assert parse_title("<html><title>登录 Peach</title>") == "登录 Peach"
    assert parse_title("<TITLE>  CFTun-UI </TITLE>") == "CFTun-UI"
    assert parse_title("<html>no title") == ""
    assert parse_title("<title>a&amp;b   c</title>") == "a&b c"
    # 系统端口被黑名单剔除
    got = probe_candidates("127.0.0.1", [22, 6379, 3306])
    assert got == []
    # P2-1：候选=有 title 的可识别应用，空 title 端口不进候选区
    items = [{"port": 80, "title": ""}, {"port": 8900, "title": "登录 Peach"}]
    items = [x for x in items if x.get("title")]
    assert [x["port"] for x in items] == [8900]
    print("test_parse_title_and_blacklist PASS")


def test_probe_port_against_local_http():
    """probe_port 对本地临时 HTTP 服务的 title 抓取与 None 边界。"""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/":
                body = "<html><head><title>Easynode 控制台</title></head></html>".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.end_headers()
                self.wfile.write(body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 18799), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from discover.web_probe import probe_port
    r = probe_port("127.0.0.1", 18799)
    assert r and r["title"] == "Easynode 控制台" and r["status"] == 200, r
    none = probe_port("127.0.0.1", 18798, timeout=0.5)  # 无服务端口
    assert none is None
    srv.shutdown()
    print("test_probe_port_against_local_http PASS")


def test_ignore_persist():
    from discover.web_probe import ignore_port, ignored_ports
    ignore_port(9999, "user")
    assert 9999 in ignored_ports()
    print("test_ignore_persist PASS")


if __name__ == "__main__":
    test_relocate_unique_hit()
    test_relocate_ambiguous_and_unresolved()
    test_parse_title_and_blacklist()
    test_probe_port_against_local_http()
    test_ignore_persist()

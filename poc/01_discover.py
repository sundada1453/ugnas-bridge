#!/usr/bin/env python3
# 实测：UGOS Docker API 发现容器 + 端口，对齐 v1 已知 26 端口
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ugreen.client import UgosClient
from discover.ugos_docker import UgosDocker, port_index

V1_PORTS = {5244:"openlist",7050:"alist",6806:"siyuan",8097:"Emby",28090:"embyx",8080:"sub2api",
9090:"clash",6080:"vnc",8089:"pansou",4567:"g-box",8484:"vaultwarden",8889:"zrok",
19119:"hermes",9820:"cc-connect",15888:"dhs-nas",38090:"icloudpd",38766:"uhdiptv",9208:"mdc",
8023:"taoSync",8024:"smartstrm",8888:"nasave-dl",9527:"lx-sync-server",5199:"openchatcat",
10001:"tencent-game-acc",10100:"opencodex-proxy",18082:"claude-code-proxy"}

def main():
    c = UgosClient(os.environ.get("UGOS_BASE", "https://your-alias.ug.link"))
    info = c.login(os.environ.get("UGOS_USER", "admin"), os.environ.get("UGOS_PASS", ""))
    gu = UgosDocker(c)
    t0=time.time()
    containers = gu.discover(with_detail=True)
    idx = port_index(containers)
    el=round(time.time()-t0,2)
    matched, missing = {}, []
    for port, app in V1_PORTS.items():
        if port in idx:
            matched[str(port)] = {"app": app, **idx[port]}
        else:
            missing.append({"port": port, "app": app})
    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "base": c.base,
           "nas": {k: info.get(k) for k in ("nas_name","model","system_version")},
           "container_count": len(containers), "elapsed_s": el,
           "matched_count": len(matched), "missing": missing,
           "matched": matched,
           "containers": [{k:v for k,v in x.items() if k!="image"} for x in containers]}
    os.makedirs("logs", exist_ok=True)
    p=f"logs/discover_{time.strftime('%Y%m%d_%H%M%S')}.json"
    json.dump(out, open(p,"w",encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"containers={len(containers)} matched={len(matched)}/26 missing={len(missing)} elapsed={el}s -> {p}")
    for m in missing: print("  MISSING", m)
    for port in (8080,5244,8097):
        print("  sample", port, matched.get(str(port)))
    print("all_port_names:", sorted({p for x in containers for p in [pp['nasPort'] for pp in x['ports']]}))

if __name__=="__main__": main()

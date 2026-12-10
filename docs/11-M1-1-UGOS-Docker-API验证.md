# M1-1 / M1-2 验证报告 · UGOS Docker API + SSH 兜底

- 时间：2026-10-30T20:06:59+0800
- NAS：DH4300 Plus / UGOS 1.21.0.0190（36 容器，32 running）
- 入口：中继 `https://sunjiawei1453.cn91.ug.link`（本地与华为云均可）；直连 `https://100.111.245.21:9443` 亦可
- 代码：`ugreen/client.py`、`discover/ugos_docker.py`

## 一、API 移植（M1-1）

- `POST /ugreen/v1/verify/check|login`：RSA/PKCS1v1.5 + token_id，登录 ~0.5s，无 OTP
- `POST /ugreen/v1/docker/container/ContainerListV2`：36 个容器（name/status/image/project）
- `GET  .../GetContainerById`：bridge 容器返回 portMapping[{nasPort,containerPort,portType}]
- `GET  .../ShowLocalContainer`：给出 network[]（host/bridge）+ processInfos[]
- `GET  .../ShowContainerDetailListV2`：实时 cpu/mem（portMapping 为 null）

## 二、26 个已知端口归属

汇总：{"unresolved": 11, "portMapping": 9, "env+listen": 4, "name-only": 2}（共 26）

| 端口 | 应用 | 归属方式 | 容器 |
|---|---|---|---|
| 4567 | g-box | unresolved | — |
| 5199 | openchatcat | unresolved | — |
| 5244 | openlist | portMapping | openlist |
| 6080 | vnc | unresolved | — |
| 6806 | siyuan | portMapping | siyuan-app-1 |
| 7050 | alist | portMapping | alist |
| 8023 | taoSync | portMapping | taoSync |
| 8024 | smartstrm | env+listen | smartstrm |
| 8080 | sub2api | env+listen | sub2api |
| 8089 | pansou | portMapping | pansou |
| 8097 | Emby | portMapping | Emby |
| 8484 | vaultwarden | portMapping | vaultwarden |
| 8888 | nasave-dl | env+listen | pansou |
| 8889 | zrok | name-only | zrok-agent |
| 9090 | clash | name-only | clash |
| 9208 | mdc | unresolved | — |
| 9527 | lx-sync-server | portMapping | lx-sync-server |
| 9820 | cc-connect | unresolved | — |
| 10001 | tencent-game-acc | unresolved | — |
| 10100 | opencodex-proxy | unresolved | — |
| 15888 | dhs-nas | unresolved | — |
| 18082 | claude-code-proxy | unresolved | — |
| 19119 | hermes | unresolved | — |
| 28090 | embyx | env+listen | embyx |
| 38090 | icloudpd | portMapping | icloudpd |
| 38766 | uhdiptv | unresolved | — |

## 三、关键限制

1. **host 网络容器 API 不返回端口**：36 台中 17 台 `networkMode=host`，`portMapping` 恒空，恰好对应 v1 的 17 个端口。
2. **SSH 兜底只能列端口、不能归属**：NAS `2222 root` 可登录，但 shell 在受限容器内（PID ns 仅 57 进程、无 docker.sock、`nsenter` 被拒）。`ss -tlnp` 能列 196 个监听端口但无 pid，无法对到容器。
3. 故 **26/26 全自动归属在「API+SSH」下不可达**：API 直出 9，env+监听再补 4（个别误配），剩 11 无解。

## 四、可选解法（待 CEO 拍板）

| 方案 | 做法 | 代价 | 效果 |
|---|---|---|---|
| A | 自动 + 手动绑定（F2 已允许手动增删端口）：bridge 自动，host 容器页面上填 | 0 | 9 自动，余手动 |
| B | 放行 NAS:22（dhadmin 宿主 sudo）给部署机 | 网络放行 | 可 26/26 |
| C | 用 UGOS 容器终端 API 在容器 netns 内跑只读 `ss -tlnp` | 开发量中 | host 容器可全解 |
| D | 抓 Docker UI 请求看它展示端口的接口 | 0.5d | 有则最省 |

## 五、证据

- `logs/discover_20261030_200058.json`（36 容器全量）
- `logs/m1_1_coverage.json`（26 端口逐项）

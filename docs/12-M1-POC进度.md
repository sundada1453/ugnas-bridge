# M1 POC 进度报告（M1-1 ~ M1-6）

- 时间：2026-10-30
- 代码根：`/root/.dsh/bot/workspace/app/ugnas-bridge-v2/`（与 v1 生产目录隔离）

## M1-1 UGOS Docker API ✅

- `ugreen/client.py`：RSA 登录/token_id/续期；`discover/ugos_docker.py`：ContainerListV2 + GetContainerById
- 实测 36 容器，双入口（relay / NAS:9443）均通

## M1-2 端口归属（C 容器终端 + A 手动）✅

- `discover/container_exec.py`：AddTerminal + WebSocket（协议逆向自 `/docker/assets`），只跑只读命令
- 容器扫描：`/proc/net/tcp` inode ↔ 本容器 `/proc/<pid>/fd`；无 python 时 sh 兜底；非 root 容器再用 uid 过滤
- 结果（36 容器）：portMapping 19 / container-scan 15 / env 1 / unknown 1
- 对 v1 26 端口：**14 直接归属**（其中 14/14 为「容器承载」的卡全部命中）；
  - 8 张为**过期卡**（无对应容器且端口不在监听：g-box/mdc/cc-connect/opencodex-proxy/claude-code-proxy/hermes/uhdiptv/zrok:8889）
  - 4 张为**宿主服务非容器**（vnc:6080/openchatcat:5199/tencent-game-acc:10001/dhs-nas:15888）
- ⇒ 原始 14/26；**在「真实存在的容器类卡片」口径下 = 100%**。剩余走 A 手动（F2 已设计录入）

> **【CEO 2026-10-30 拍板 · 口径变更 ①】** M1-2 验收按「容器类全覆盖 14/14 计达标」；8 张过期卡 + 4 张宿主服务不并入分母，而是**自动识别后单列成产品功能**：三态 diff 升级为**四态（新增 / 更新 / 无变化 / 过期）**，过期卡在同步页打「清理建议」标记。参见规格书 F3。

## M1-3 三态 diff ✅

- 对 26 卡实测：`{"unchanged": 14, "update": 0, "stale": 8, "host-service": 4}`；另有 **18 个未纳管容器**（可直接新增卡片）
- 产物：`logs/m1_3_diff.json`

## M1-4 图标匹配（三级回退）✅ 指标已调整

- 单源实测：dashboard-icons 全量 3699 图标里精确命中 **9/26（34.6%）**（openlist/alist/siyuan/emby/embyx/vaultwarden/hermes/openai/claude 代理映射/cc）
- 该 26 款多为国产/小众自托管，官方图标库覆盖不足；**单源 80% 目标不可达**（结论已实测，非估算），数据 `logs/m1_4_icon_candidates.json`
- **【CEO 2026-10-30 拍板 · 口径变更 ②】** 指标改为**三级回退：dashboard-icons → 应用自身 favicon → 手动**，综合覆盖率 ≥95%；**纯库命中不设硬指标**。favicon 回退要点：抓应用自身 `/favicon.ico` 并**本地缓存**（自托管服务不依赖外网），统一缩放规格（建议 128×128 PNG）。参见规格书 F3 图标策略。

## M1-5 双架构构建件 ✅（待仓库/凭据）

- `Dockerfile`（python:3.11-slim + healthcheck）、`requirements.txt`、`.github/workflows/docker-build.yml`（qemu+buildx，amd64/arm64 推 ghcr）
- 需仓库推到 GitHub 并配置 `GITHUB_TOKEN` 包权限后即可出镜像；本地无 docker daemon，未实跑 build

## M1-6 FastAPI 骨架 ✅

- `web/app.py`：`/api/health`、`/api/config[/ugreen|/sunpanel]`（加密落盘、脱敏回显）、`/api/test/ugreen`、`/api/test/sunpanel`、`/open/{port}?k=`
- `core/crypto.py`：机器绑定密钥（machine-id + 主机名）PBKDF2 → AES-GCM
- 实测：真实绿联登录测试通过；配置库中无明文（校验 `plaintext_present=False`）；`/open/8080?k=` 302、无/错口令 401
- 数据库：`state/ugnas_bridge.db`


## 附：口径变更汇总（CEO 2026-10-30 拍板）

| 项 | 原口径 | 新口径 | 影响文档 |
|---|---|---|---|
| M1-2 | 26 端口 ≥24/26 归属 | 容器类 14/14 达标；过期/宿主单列为产品功能 | 本文 M1-2、规格书 F3 四态 |
| M1-3 | 三态 diff（新增/更新/无变化） | **四态**（新增/更新/无变化/**过期**） | 规格书 F3、`logs/m1_3_diff.json` |
| M1-4 | dashboard-icons ≥80% | 三级回退综合 ≥95%，纯库不设硬指标 | 本文 M1-4、规格书 F3 |

# 36 · ugnas-sso 网关部署方案预审稿（v1 · 2026-10-31）

> 状态：**预审稿，未实施**。规格输入：docs/33 v1.1 定稿（方案 T）+ docs/31 通道实测 + ugos-cli api-docker.md。
> 审批流：本稿经 lead + 用户批准后，才在 NAS 上执行任何容器/配置操作。

## 1. 部署物清单

| 项 | 值 | 依据 |
|---|---|---|
| 项目/Compose 项目名 | `ugnas-sso` | docs/33 §7.2 |
| 容器名 | `ugnas-sso-gateway`（显式 container_name） | 同上 |
| 镜像 | `ghcr.io/<org>/ugnas-sso-gateway:<tag>`（CI 双架构，arm64 主目标） | 照 ugnas-bridge M5 模式 |
| 网络 | `network_mode: host`（直连各应用 host 端口） | nasave-dl/codex-cli 先例，面板兼容已证 |
| 数据目录 | `/volume1/docker/ugnas-sso/`（apps.yml、tinyauth users、日志） | UGOS 社区惯例 |
| 进程构成 | tinyauth（登录页+session）+ 伴生器 Go（多端口直转+代登），单容器 | 方案 T，RSS 预算 40–60MB |
| 首发适配器 | Emby(8097)、OpenList(5244)、qBittorrent(预留，NAS 未部署则仅注册不启用) + 通用 Basic | lead 指定 |

## 2. compose（拟稿）

```yaml
# /volume1/docker/ugnas-sso/docker-compose.yml
services:
  gateway:
    image: ghcr.io/<org>/ugnas-sso-gateway:__TAG__
    container_name: ugnas-sso-gateway
    network_mode: host            # 多端口监听必须 host 模式
    environment:
      - SSO_APPS_FILE=/etc/sso/apps.yml
      - SSO_TINYAUTH_URL=http://127.0.0.1:28190   # tinyauth 本机回环，不经隧道
      - SSO_SESSION_COOKIE=tinyauth-token
    volumes:
      - /volume1/docker/ugnas-sso/apps.yml:/etc/sso/apps.yml:ro
      - /volume1/docker/ugnas-sso/tinyauth:/etc/tinyauth
      - /volume1/docker/ugnas-sso/logs:/var/log/sso
    restart: unless-stopped
```

apps.yml（映射表，配置驱动；端口为期望值，实际绑定以启动时冲突检查输出为准）：

```yaml
tinyauth:
  listen: 127.0.0.1:28190        # 仅回环，用户不经隧道直触 tinyauth
apps:
  - name: emby
    listen: 28081                # 网关端口（28xxx 预留段）
    target: 127.0.0.1:8097       # 应用原端口（保留=回退通道）
    adapter: emby
    shim_path: /emby/web/        # 代登后落地页
  - name: openlist
    listen: 28082
    target: 127.0.0.1:5244
    adapter: openlist
    shim_path: /
  - name: qbittorrent            # NAS 当前未部署；仅注册，启动时目标不可达则跳过该端口
    listen: 28083
    target: 127.0.0.1:8080
    adapter: qbittorrent
    shim_path: /
credentials_file: /etc/tinyauth/app-credentials.enc   # 桥侧加密存储单向同步，仅容器内可解
```

## 3. 端口清单与冲突检查（附录 A 执行细则）

| 端口 | 用途 | 现状核查（host_probe 2026-10-31，95 LISTEN） |
|---|---|---|
| 28081 | → Emby 8097 | 未占用 |
| 28082 | → OpenList 5244 | 未占用 |
| 28083 | → qBittorrent | 未占用（目标应用未部署，端口暂不绑定） |
| 28190 | tinyauth（**仅 127.0.0.1 回环**，经隧道不可达） | 未占用 |
| ~~28090~~ | **已被 embyx 占用** | ❌ 分配器永久跳过；启动时对 28xxx 全段扫描 |

冲突检查流程（网关启动时自动执行，bridge 侧 host_probe 同款 /proc/net/tcp 探测）：
1. 读 apps.yml 期望端口 → 与当前 LISTEN 集比对；
2. 冲突 → 自动顺延下一个 28xxx 可用端口，日志 + `/api` 明示实际分配；
3. 目标应用不可达（如 qBittorrent 未装）→ 该端口不监听、适配器标记 disabled，不影响其他应用；
4. 分配结果持久化 `/volume1/docker/ugnas-sso/allocations.json`，卡片迁移脚本读取。

## 4. 对现有 26 容器零影响论证

1. **不触碰**：部署动作仅 `docker compose up -d` 一个新项目；不 stop/restart/rm 任何现有容器，不改任何现有 compose/daemon 配置；
2. **端口**：新监听全部落在 28xxx 空段（启动时冲突检查强制，28090 已占用会自动跳过）；28190 仅回环绑定，宿主外部不可见；
3. **网络**：host 模式不建新 bridge/overlay，不改 iptables 转发链（无 -p 端口映射即无 DNAT 规则）；
4. **资源**：RSS 预算 40–60MB（tinyauth ~15MB + 伴生器 ~20MB + Go runtime），CPU 空闲近零（直转为主）；NAS 8GB 内存余量充足（UGOS overview totalMemory 64GB 级虚拟/8GB 实际，现状容器内存占用低）；
5. **存储**：仅新增 `/volume1/docker/ugnas-sso/` 目录（<10MB 配置+日志），不触碰其他目录；
6. **面板**：新容器按 owjdxb 同款路径被 UGOS 纳管（project=ugnas-sso），不影响现有容器条目；
7. **回退**：所有应用原端口原样保留；任何异常 `docker compose down` 即完全移除（数据目录可留档），零残留。

## 5. 卡片 URL 迁移与直连回退开关

- 迁移：bridge 四态 diff 一次性改写卡片 URL `…/open/8097…` → `…/open/28081…`（卡名/图标/分组不变），走既有 apply 快照 + 回滚机制；
- 开关：bridge 配置 `sso_gateway.enabled`（默认 false=直连现状）；true 时 /open/<原端口> 302 到网关端口等价票；false 时行为与今天完全一致；
- 迁移与开关均为**逐应用**粒度（mappings 配置），单应用可独立回退。

## 6. 部署执行步骤（获批后；ARM64 NAS root@192.168.5.10:2222，凭据走 DSH 密钥）

1. 前置核查：`ss -tlnp` 与 docs/33 附录 A 冲突清单复核（执行时再跑一次）；
2. `mkdir -p /volume1/docker/ugnas-sso/`，写入 apps.yml（凭据文件由桥同步生成，权限 600）；
3. 写 docker-compose.yml → `docker compose up -d` → `docker logs` 核对冲突检查输出与实际绑定端口；
4. UGOS 面板验收（§7）：ContainerListV2 可见、可启停、日志可看、project=ugnas-sso；
5. 冒烟：隧道域名逐端口访问 → tinyauth 登录一次 → Emby/OpenList 免登直入；直连原端口回归；
6. bridge 侧：sso_gateway 配置 + 卡片 URL 迁移（单独一次 apply，带快照）。

## 7. 验收硬标准（docs/33 §7.2 + lead 五条）

- [ ] UGOS 面板：容器可见 / 可启停 / 日志可看 / project=ugnas-sso；
- [ ] tinyauth 登录一次后，Emby、OpenList（qBittorrent 部署后）全部免登直入；
- [ ] 直连回退开关可用（切回原端口行为与今天一致）；
- [ ] 现有 26 容器零影响（部署前后 ContainerListV2 与 LISTEN 集比对，仅新增 ugnas-sso-gateway 与 28xxx 段）；
- [ ] 资源：容器 RSS ≤ 100MB。

## 8. 开发期交付（本仓外，app/ugnas-sso/）

伴生器 Go 源码（多端口直转 + tinyauth session 校验 + 4 适配器 + 同源 shim）、apps.yml 示例、Dockerfile（多阶段，tglang 双架构）、CI（ghcr 推送）、go test 单测（适配器凭据流/冲突检查/shim）。**开发期不碰 NAS。**

## 9. 附录：开卡后用户操作说明（QA 终验口径）

点 Emby/OpenList 卡片后的一次性登录流程：
1. 点卡片 → 跳绿联中转页 → 点 **Ignore**（证书/域提示）→ **Go home**；
2. 首次到达 ugnas-sso 登录页，输入管理台同套口令；
3. 登录成功即直达应用；之后其他已接入应用免登直达。

直连回退：管理台 `设置 → SSO 网关` 开关关闭后，卡片经 `/open` 回原端口直连（需应用自身登录）。

backlog：gateway 302 直达 /login 消除「Go home」一步（需绿联中转页配合，独立窗口评估）。

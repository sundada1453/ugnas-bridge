# ugnas-bridge

绿联 NAS（UGOS）Docker 容器应用「点开即达」免登录桥接服务与 Web 管理台，专为配合 **Sun-Panel** 导航面板使用。

点击导航面板里的应用卡片（Emby、OpenList、qBittorrent、Clash 等），本服务会在点击瞬间通过绿联官方通道完成一次性 token 交换，免去反复输入绿联账号密码与二次验证，直接跳转到 `app-<port>-<alias>.<dockerDomain>` 应用首页。电脑、手机、内网与外网场景均可使用。

> 当前发布版本：**`v2.1.1`**（分支 `main` 与 `v2` 同步；早期 v1 单文件版归档于标签 `v1-archive`）。

## 核心功能

- **免登录直达与落地子路径**：支持 `/open/<port>`、`?p=/xxx` 参数以及内置子路径表（例如 Clash/Mihomo 自动落到 `/ui`，TVBox 自动落到 `/web/`），不再停在接口 JSON 页面。
- **浅色极简 Web 管理台（零构建 + PWA）**：自带原生三文件前端，支持桌面与移动端自适应，包含仪表盘快速直达、已发现应用与待纳管候选、四态同步与快照回滚、书签、定时健康探测。
- **一键发现与 Sun-Panel 2.0.2+ 适配**：合并 UGOS Docker API、容器终端只读扫描与手动绑定结果；卡片枚举与分组清单已全部改走官方 OpenAPI，支持在设置页指定同步目标分组。
- **图标自动管线**：内置 40+ 常见应用别名字典，按「dashboard-icons CDN → 应用 favicon → 内置字母底图 SVG」三级回退，避免旧地址 404。
- **公网安全访问层**：
  - 新生成的 Sun-Panel 卡片 URL 不再拼接明文 `?k=` 口令。
  - 浏览器首次访问 `/open/<port>` 会弹出访问码验证页，校验通过后签发 30 天有效的 `dsb_open` Cookie（`HttpOnly`、`SameSite=Lax`、作用域仅限 `/open`，不能访问管理台接口；经 HTTPS 反代时自动附加 `Secure`）。
  - 内置失败限速（10 分钟最多 8 次）、端口白名单（仅对已发现或已纳管端口发票）与审计日志，同时向下兼容存量 `?k=<KEY>` 链接。
- **持久化加密种子**：加密种子按 `UGNAS_BRIDGE_SEED` → `state/seed` → `/app/seed` 顺序加载并持久化，容器升级或重建不会导致已保存凭据失效。

## 界面与功能一览

### 1. 仪表盘（运行总览与快速直达）

集中展示顶部异常提醒横幅、三张总览卡（NAS 容器运行与纳管数、Sun-Panel 连接与图标状态、桥接版本与探测周期）、「快速直达」（同应用多端口自动聚合并优先展示 Web 入口）、「需要关注」异常列表以及最近同步记录。

![仪表盘](docs/images/01-dashboard.png)

### 2. 应用清单与详情抽屉（发现、筛选与单应用操作）

包含「已发现应用」与「待纳管候选」两个子视图，支持关键词搜索、健康状态筛选、发现来源筛选、异常优先排序，以及列表 / 卡片 / 表格三种视图切换。点击任意应用可打开右侧详情抽屉，查看实时连通性、延迟、`/open/<port>` 桥接路径、Sun-Panel 托管状态与容器底层信息，并支持免登录直达、复制直达链接与立即探测。

![应用清单与详情抽屉](docs/images/02-apps-drawer.png)

### 3. 同步任务（四态差异预览与快照回滚）

对 NAS 应用与 Sun-Panel 托管卡做只读差异比对（仅管理指向本机 `/open/` 的托管卡，不碰自建卡），按 **新增 / 更新 / 过期 / 待确认 / 无变化** 清晰分类。支持「仅选过期」「全选可变更项」「一键补图标」、切换或新建新卡目标分组；执行同步前自动保留快照，可随时一键回滚。

![同步任务](docs/images/03-sync.png)

### 4. Sun-Panel 面板联动效果

执行同步后，NAS 应用会自动汇入目标分组（如「绿联NAS」）并补齐应用图标。无论是内网、外网还是手机端，点击面板卡片即可通过 `/open/<port>` 实时换票直达应用首页。

![Sun-Panel 面板联动效果](docs/images/04-sunpanel.png)

### 5. 书签与系统设置

以下两个管理台页面结构简洁，未单独贴图：

- **书签**：管理常用外链或自定义网址，按原始 URL 同步到 Sun-Panel 独立分组（不经过 `/open` 桥接），支持搜索与增删改。
- **设置**：提供 5 张独立配置卡：
  1. **绿联 NAS 连接**：配置内网地址或 `ug.link` 远程地址及账号密码，凭据加密存储。
  2. **同步与健康偏好**：设置新卡默认目标分组与健康探测主机 IP。
  3. **Sun-Panel 基础连接**：配置面板地址与 OpenAPI Token。
  4. **Sun-Panel 管理员权限**：高危安全隔离区，仅在需要彻底删除过期卡时可选解锁。
  5. **SSO 应用层代登**：可选开关，支持 Emby / OpenList 代登；关闭或留空则回退应用自身登录页。

## 工作原理

原理等价于开源项目 [BlackHolesYvan/ugport](https://github.com/BlackHolesYvan/ugport) 的纯服务端复刻：

```text
浏览器点击 Sun-Panel 卡片
  -> GET /open/<port>
  -> 认证检查（管理台会话 dsb_session / 访问票 dsb_open / 兼容旧式 ?k=）
  -> 端口白名单校验（仅限已发现或已纳管端口）
  -> 持有效 keepalive token 请求 GET /ugreen/v1/docker/app/dockerToken?port=<port>
       x-ugreen-token:        base64(RSA/ECB/PKCS1Padding(token, NAS公钥))
       x-ugreen-security-key: <token_id>
  -> 获取一次性 data.redirect_url（自动校验子域前缀 app-<port>-）
  -> 302 直达目标应用（若带子路径，先在隐藏 iframe 种好 cookie 再跳转到子路径）
```

> 说明：本服务仅打通绿联外层的官方网关鉴权。Emby、OpenList 等应用自身的账号登录仍由应用本身管理。

## 快速部署

镜像托管在公开的 **GitHub Container Registry（GHCR：`ghcr.io/sundada1453/ugnas-bridge`）**，**无需登录 GitHub 即可直接 `docker pull` 拉取**（当前未推送至 Docker Hub）；若国内直连拉取较慢，可配置 GHCR 镜像加速/代理或使用下方源码本地构建方式。

镜像支持多架构 **`linux/amd64`** 与 **`linux/arm64`**（绿联 ARM NAS 可直接运行）。

### 方式一：Docker Compose（推荐）

可直接使用仓库内的 [`deploy/docker-compose.yml`](deploy/docker-compose.yml)：

```yaml
services:
  ugnas-bridge:
    image: ghcr.io/sundada1453/ugnas-bridge:latest
    container_name: ugnas-bridge
    restart: unless-stopped
    ports:
      - "8770:8770"
    environment:
      UGNAS_BRIDGE_PORT: "8770"
      UGNAS_BRIDGE_BASE: "http://<你的NAS内网IP或域名>:8770"
      UGNAS_BRIDGE_KEY: "<请替换为32位随机字符串>"
      UGNAS_BRIDGE_DB: "/app/state/ugnas_bridge.db"
      UGNAS_LOG_DIR: "/app/logs"
    volumes:
      - "./state:/app/state"
      - "./logs:/app/logs"
```

启动：

```bash
docker compose up -d
```

若所在网络拉取 `ghcr.io` 较慢，可克隆源码本地构建：

```bash
git clone https://github.com/sundada1453/ugnas-bridge.git
cd ugnas-bridge
docker build -t ugnas-bridge:local .
```

然后把 `image:` 改成 `ugnas-bridge:local` 再启动即可。

### 方式二：Docker Run

```bash
docker run -d --name ugnas-bridge \
  --restart unless-stopped \
  -p 8770:8770 \
  -e UGNAS_BRIDGE_KEY='<请替换为32位随机字符串>' \
  -e UGNAS_BRIDGE_BASE='http://<你的NAS内网IP或域名>:8770' \
  -v $(pwd)/state:/app/state \
  -v $(pwd)/logs:/app/logs \
  ghcr.io/sundada1453/ugnas-bridge:latest
```

### 方式三：裸机 systemd 部署

```bash
git clone https://github.com/sundada1453/ugnas-bridge.git
cd ugnas-bridge
sudo bash deploy/install.sh
```

脚本会创建虚拟环境、安装依赖、生成 `/etc/ugnas-bridge.env` 并注册启动 `ugnas-bridge.service`。日志默认位于 `/opt/ugnas-bridge/logs/bridge.log`（5MB 自动轮转，保留 5 份）。

## 首次配置（4 步完成）

打开 `http://<部署地址>:8770/` 进入 Web 管理台：

1. **设置管理口令**：首次访问要求设置不少于 8 位的管理口令（以 PBKDF2 哈希保存）。
2. **连接绿联 NAS**：在「设置 → 绿联 NAS」填入内网地址（如 `https://192.168.1.10:9443`）或绿联远程中继地址（`https://你的别名.ug.link`）及账号密码，点击测试连接并保存。
3. **连接 Sun-Panel**：
   - 必填 **OpenAPI Token**（在 Sun-Panel 设置中生成），用于读取分组与创建/更新卡片。
   - 可选 **管理员账号**，填写后才解锁彻底删除卡片能力；不填仅保留安全更新。
   - 在「同步目标分组」下拉框选择新卡片默认写入的分组。
4. **配置探测地址并同步**：在「设置 → 健康监测」填入 NAS 内网 IP 或 Tailscale IP → 前往「应用清单」执行一键发现 → 前往「同步任务」预览差异并勾选执行。

## 环境变量

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `UGNAS_BRIDGE_PORT` | `8770` | 服务监听端口 |
| `UGNAS_BRIDGE_BASE` | 空 | 外部访问基址（不带末尾斜杠），用于生成卡片与图标 URL |
| `UGNAS_BRIDGE_KEY` | 空 | 兼容旧式 `/open/<port>?k=<KEY>` 的全站口令，生产环境请设随机强口令 |
| `UGNAS_BRIDGE_SEED` | 空 | 可选固定加密种子；未设置时自动生成并保存至 `state/seed` |
| `UGNAS_BRIDGE_DB` | `state/ugnas_bridge.db` | SQLite 数据库路径 |
| `UGNAS_LOG_DIR` | `logs` | 日志输出目录 |
| `UGNAS_HEALTH_INTERVAL` | `300` | 端口健康探测间隔（秒） |
| `UGNAS_DEMO_AUTH` | 未设置 | 仅本地开发截图跳过鉴权使用，**生产环境禁止设置** |

## 公网部署与数据备份

- **务必一起备份数据库与种子**：迁移或备份时，请同时保留 `state/ugnas_bridge.db` 和 `state/seed`；丢失 `state/seed` 将无法解密库内已保存的 NAS / Sun-Panel 凭据。
- **公网暴露建议前置 HTTPS 反向代理**：服务端会读取 `X-Forwarded-Proto`，在 HTTPS 下自动为 `dsb_session` 和 `dsb_open` Cookie 加上 `Secure` 属性。
- **独立访问码配置**：公网访问 `/open/<port>` 时，默认可输入管理口令换取 30 天访问票。如需与管理口令分离，可登录管理台后调用 `POST /api/config/net` 设置独立的 `open_code`（不少于 6 位，入库前自动哈希）及 `public_base`：

```json
{
  "open_code": "your-open-access-code",
  "public_base": "https://bridge.example.com"
}
```

## 目录结构

```text
core/        加密种子、日志轮转与基础工具
discover/    UGOS Docker API、容器终端扫描、宿主探测与落地路径识别
service/     同步计划、四态对比、健康监测与业务编排
store/       SQLite 数据层（应用、卡片、同步记录、会话、审计）
sunpanel/    Sun-Panel 官方 OpenAPI 适配、枚举、分组与图标管线
ugreen/      绿联 UGOS 登录、RSA 加密与 dockerToken 交换客户端
web/         FastAPI 服务、安全认证（会话与 dsb_open 访问票）及零构建前端
deploy/      docker-compose.yml、install.sh 与 systemd unit
scripts/     verify.py 等自检脚本
tests/       单元测试与回归用例
docs/        设计、二开指南、适配与历史验证文档（部分含开发期测试记录）
              - DEVELOPER-GUIDE.md：二次开发与第三方导航页对接指南
              - 36-扩展架构与插件化设计.md：多扩展点插件化规划
```

## 二次开发与对接其他导航页

- **零改代码接任意导航页**（Homepage、Dashy、Homer、Heimdall、Homarr、1Panel 等）：卡片地址填 `<UGNAS_BRIDGE_BASE>/open/<端口>`（子路径可加 `?p=/ui`），先在管理台跑一次「一键发现」或「手动绑定端口」把端口纳入白名单即可免登录直达；也可通过 `GET /api/apps` 拉取应用列表，并直接复用 `GET /icons/app-<port>.png`（或 `.svg`）图标地址。
- **接入新导航页自动同步与回滚**：四态引擎（`sunpanel/diff.py`）、URL 归属隔离（`sunpanel/ownership.py`）、图标管线（`sunpanel/icon.py`）和快照回滚（`service/sync_service.py`）均与面板解耦，只需实现薄适配器并接入 `web/api/config.py` 与 `web/api/sync.py`。
- **轻量定制入口**：新增应用落地子路径改 `web/api/open.py` 的 `ENTRY_PATHS`；新增图标别名改 `sunpanel/icon.py` 的 `ALIASES`。

完整步骤、接口契约、YAML 文件型导航页示例与开发红线请看：

- [二次开发与第三方导航页对接指南（docs/DEVELOPER-GUIDE.md）](docs/DEVELOPER-GUIDE.md)
- [扩展架构与插件化设计（docs/36-扩展架构与插件化设计.md）](docs/36-扩展架构与插件化设计.md)

## 常见问题

**1. 为什么在绿联或群晖上用源码挂载部署时容器秒退，报错 `read-only file system`？**
Docker 在挂卷时需要在 `/app` 下存在 `state/` 和 `logs/` 目录。若将宿主机源码只读挂到 `/app`，请提前在宿主机源码目录里建好空的 `state/` 与 `logs/`；直接用官方镜像部署无此问题（镜像内已预建）。

**2. 升级到 v2.1.1 后，旧的 `?k=` 卡片链接还能用吗？**
可以。后端仍兼容旧式 `?k=<KEY>` 验证，但新同步或修复卡片时会自动改写为不含口令的干净 `/open/<port>` 地址。

**3. 为什么不直接把 `app-<port>-...ugdocker.link` 写死到书签里？**
因为绿联的 `redirect_url` 是一次性授权地址，直接保存会在 token 过期后失效。通过本桥接点击时实时换票即可长期免登录直达。

**4. GitHub Actions 镜像发布在哪个地址？**
多架构镜像自动推送至 `ghcr.io/sundada1453/ugnas-bridge`（支持 `latest`、`v2.1.1` 及 `sha-*` 标签）。目前未上传到 Docker Hub。

## 协议说明与免责声明

- 本项目依赖的绿联协议要点基于 UGOS 固件 `1.21+` 实测（`verify/check` 需 POST + JSON，`dockerToken` 需同时携带 `x-ugreen-token` 与 `x-ugreen-security-key`）。
- 仅用于访问和管理**自己拥有**的绿联 NAS 与导航面板。请妥善保管口令并遵守所在网络与服务商条款，风险自担。

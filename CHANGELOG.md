# CHANGELOG

## v2.1.1（2026-12-25）
### 安全与公网化
- **免暴露卡片 URL**：新生成与修复的 Sun-Panel 卡片链接不再拼接明文 `?k=` 口令，统一输出干净的 `/open/<port>`；向下兼容旧式 `?k=` 验证。
- **访问码与访问票（`dsb_open`）**：浏览器直接访问 `/open/<port>` 时返回访问码表单，验证通过签发 30 天 `HttpOnly` Cookie（作用域限定 `/open`，无法访问管理台），反代 HTTPS 下自动附加 `Secure` 属性。
- **端口白名单、限速与审计**：仅对已发现或已纳管端口发票；访问码验证内置失败限速（10 分钟 8 次）；成功、拦截与失败均写入审计日志。
- **独立访问码配置**：`config.net` 支持 `open_code`（不少于 6 位，PBKDF2 哈希入库）与 `public_base`（回显自动脱敏）。

### 新增（整合 2026-12-11 改动）
- **应用落地路径**：`/open/<port>` 支持 `?p=/xxx` 与内置表（clash/mihomo → `/ui`，clash 7890 → `/ui`，tvbox → `/web/`）。
  带路径时返回一个 1.2s 的跳转页：先在隐藏 iframe 里跑完绿联授权（种 cookie），再落到子路径；彻底解决
  clash 打开是 `{"hello":"mihomo"}`、tvbox 是 JSON 的问题。实测 clash 落到 `/ui/#/overview`（MetaCubeXD）。
- **图标管线 25/40 → 40/40**：别名字典扩到 40+ 条、容器名后缀清洗（`-tvbox-1`/`_postgres`/`-app-1`）、
  多候选 slug、同应用多端口共享一张图、CDN 无此应用时生成内置字母底图 SVG（`/icons/app-<port>.svg`）。

### 重构（整合 2026-12-10 Magpie 浅色极简重构）
- 全站改 **Magpie 浅色极简**：纯白/极浅灰底 + 1px 淡分割线；桌面固定 232px 左侧分组导航
  （运行/同步/扩展 + 左下角「已纳管服务」数字卡与真实探测数据 sparkline + 设置 + 网关地址 + 退出）
- 仪表盘：动态结论条 → 3 条概况（NAS / Sun-Panel / 桥接与端口探测）→ 四段式快速直达（同应用端口聚合、优先 Web 入口）
  → 需要关注异常列表 → 最近同步（每行可直接回滚）
- 应用清单：新增「已发现应用 / 待纳管候选」分段；默认四段式列表（保留卡片与 6 列表格辅视图）、
  异常优先排序、点行滑出 440px 单应用详情抽屉、··· 就地 Popover、手动绑定实时预览
- 同步任务：五态图例（新增/更新/过期/待确认/无变化）、可点击筛选胶囊、未解锁管理员禁用「永久删除」、
  跨刷新回滚（复用 GET /api/sync/runs）、自定义二次确认弹窗
- 书签：四段式列表 + 自定义弹窗；设置：拆 5 张独立保存卡，5 处凭据默认密文 + 显隐，401 回跳登录门
- sw.js 升到 v2.1m-1；前端仍为零构建三文件（index.html / app.css / app.js）

### 文档与发布工程化
- **脱敏清理**：移除源码、前端占位符、POC 脚本与单元测试中的个人域名、公网 IP 与真实用户名。
- **部署文档与模板**：重写 `README.md`，新增开箱即用的 `deploy/docker-compose.yml`；`Dockerfile` 预建 `/app/state` 与 `/app/logs` 目录。
- 版本号升至 `2.1.1`；同步更新单测断言以匹配干净 `/open/<port>` URL。

### 说明
- Sun-Panel 卡片数量一直是 40 张（不是 25），25 是「有图标的卡」数量；现为 40/40。

## v2.1.0（2026-12-10 第二轮）
### 重构
- 前端从 1109 行单文件拆成 `index.html`(232) + `app.css`(192) + `app.js`(694)，仍零构建；
  后端新增只读 `GET /static/{name}`（带目录穿越防护），`sw.js` 升版并预缓存两个新资源
- 仪表盘「就绪度三环 + 3 张设备卡」合并为 3 张概况卡（NAS 容器运行/已纳管、Sun-Panel 托管/图标、桥接版本/可达/上次探测），
  异常只在「需要关注」条报一次；首屏顺序：结论 → 快速直达 → 需要关注 → 概况 → 最近同步

### 修复（PM 第一轮审核回归）
- 快速直达先 `slice(0,8)` 再去重导致只剩 6 张空两格、且留下 `clash:1053`：改为先按应用聚合并优先 >=2000 的 Web 端口，再取 8
- 应用表格第 4 列空 `<td>`：补「已同步 / 待同步」
- 应用卡头部沿用全局 `.top`（吸顶 z-index:10 冲突）+ `!important` 抹掉色偏：改名 `.cap`，图标 44px、图片 72%
- 登录前即请求配置类接口（/api/config/groups、/api/sso/*）导致一串 401；仪表盘并发的 3~4 次 `loadDashboard()`：
  改为登录后 `bootAuthed()` 统一拉取 + `_dashBusy` 并发去重
- 书签网格 `dev-grid bm-grid` 双类导致 641-860px 提前塌单列：去掉 `dev-grid`
- 同步图例漏第 5 态：补「待确认」；来源下拉旧行话（API/host容器/容器扫描/手动）改白话；发现完成不再 `JSON.stringify`

## v2.1.0（2026-12-10，NAS 落地版）
### 新增（产品版管理台）
- 仪表盘改版：快速直达大卡（原生图标 + 状态点 + 点击免登录直达）、就绪度三环、设备卡（NAS / Sun-Panel / 桥接服务）、最近同步记录
- 应用清单卡片视图为主、表格视图为辅；健康状态点上卡，异常项可筛
- 书签（任意 URL 收入面板）、设备隔离（多 NAS 数据结构预留）、图标自动匹配（dashboard-icons → favicon → 手填三级回退）
- 同步目标分组（设置页下拉 + 同步页选择器，仅对新卡生效）、一键纳管候选应用、单应用详情

### 修复（Sun-Panel 2.0.2 适配，本版新增）
- **P0 卡片枚举**：内部接口 `/api/panel/itemIconGroup/getList` 在 2.0.2 上 404，四态同步瘫痪。
  新增 `sunpanel/enumerate.py`：候选集 = 发现端口 ∪ 手动绑定 ∪ 本地 cards 表，逐个官方
  `item/getInfoByOnlyName` 校验；内部枚举降级为兜底。meta 暴露 `enumerator/checked/missing`
- **P0 分组清单**：`/api/config/groups` 同样走内部接口 → 502。改走官方 `itemGroup/getList`
- **P0 加密种子跟容器走**：`core/crypto.py` 原用 machine-id + hostname 派生，容器重建即永久失联。
  种子改为 `UGNAS_BRIDGE_SEED` → `state/seed` → 应用目录 `seed` → 老算法，进程内缓存
- **存量卡地址迁移**：新增 `POST /api/sync/adopt-stale`，把指向旧桥（host:port 不匹配）的 `ugnas-<port>`
  卡批量改写到本桥；只处理显式触发，不动外来卡
- **图标失效**：`/api/sync/fix-icons` 现在会重算指向旧实例 `/icons/`、`file://` 的图标，
  CDN 图标保留；旧主机下线后不再满屏 404
- 版本号 `2.1.0`

### 部署提示
- 源码挂载部署时 `/app` 里必须预留 `state/`、`logs/` 目录（Docker 建挂载点需要，否则启动报
  `mkdirat .../app/logs: read-only file system`，容器以 128 退出）
- `state/seed` 必须与 `ugnas_bridge.db` 一起备份

## v2.0.1（2026-10-31）
### 修复
- **四态误判 P0**：四态判定接入 `discover/host_probe.py` 宿主 TCP 探测（tailscale 容器 netns=host 跳板）+ `health` up 端口第三层兜底；宿主网络/容器扫描漏网端口不再被误判 `expired`。
- **v1 遗产保护**：`state/cards_state.json` 中的 v1 `ugnas-<port>` 卡纳入 protected 池，不判过期、不删除；`ugnas-desktop` 与非 `ugnas-<port>` 用户卡不进入四态管理。
- **同步 apply 验证**：真实面板创建/更新卡到指定 QA 分组并回读通过（`create/update ok1/fail0`）；修正 `apply` 响应与前端成功提示。
- 版本号 `2.0.1`。
- 详见 `docs/27-四态三层兜底修复.md`。


## v2.0.0（2026-10-30）
### 新增
- Web 管理台（FastAPI + 原生单页，深色主题、移动端自适应）：登录/配置向导/仪表盘/应用清单/四态同步/设置
- 一键发现：UGOS Docker API + 容器终端只读扫描（portMapping / container-scan / env 三源合并）
- 四态同步：new/update/expired/same；过期卡「清理建议」；勾选执行、state 快照回滚（沿用 v1 语义）
- Sun-Panel 两级配置：OpenAPI token（必填）+ 管理员账号（可选，解锁删除）
- 健康监测：定时探测 + 仪表盘联动（默认 300s）
- 日志按大小轮转 `bridge.log`（5MB×5）
- 多架构镜像 ghcr（amd64+arm64），裸机 install.sh（venv+systemd）

### 变更
- 卡片客户端按官方 OpenAPI 1.8.1 契约重写（update 以 onlyName 定位）
- M1-2 口径：容器类 14/14 达标；过期/宿主服务单列为产品功能
- M1-4 图标：dashboard-icons → 应用 favicon → 手动，三级回退

### 修复
- CI workflow 顶层 `permissions: packages: write`，登录改 stdin 规避 YAML 键名解析错误
- **QA 回归修复（2026-10-31）**：
  - P0-1 批量删除恒失败：delete 改走 `PanelInternal.delete_items_by_names()`（按 onlyName 定位 id、批量 deletes）
  - P0-2 管理员登录态不持久化：`login()` 保存 `data.token` 并注入后续请求头
  - P0-3 四态预览使用本地旧快照：`_load_cards()` 返回数据源元信息；apply 强制面板实时枚举，失败 409 拒绝
  - P1-1~P1-5：失败明细展示、测试连接合并已存凭据、保存配置字段级合并、健康探测改 `health.host` + TCP 探测、应用清单卡片视图/筛选
  - P2-1/2/3/5/6：移除管理员、全选、端口校验去重、中文登录提示、回滚还原标题/分组/重建删除卡
  - 详见 `docs/21-QA修复记录.md`；单测 14 passed + 本地 mock 面板端到端 PASS
  - **QA 复测修复（2026-10-31 第二轮）**：P1-6 同步成功提示保留（loadPreview keepMsg）；P2-7 `/api/health` 的 health 状态按有效探测地址判断；P2-8 同步页/设置页明示空 onlyName 卡片数量；单测 16 passed，详见 `docs/24-QA复测修复-20261031.md`

### 验收备注（v2.0.0）
- amd64 功能验收：华为云 venv 裸机 8771 全链路 PASS（发现 36、四态预览、/open 302、verify PASS）
- Sun-Panel 同步链路补验 PASS（四态 new24/update13/expired13；3 卡入 v2-测试组、回读正确、回滚 3/0）

### 已知限制
- **arm64 运行验证：v2.1 补**（NAS SSH 通道受限）
- **ghcr.io 在部分国内云默认网络不可达**（如华为云）；此类环境请用裸机安装或自配镜像源

## v1.x
- 见 main 分支归档（免登录桥接 + 26 卡改写，生产运行）

# CHANGELOG

## v2.0.2（2026-12-10）
### 修复
- **P0 四态同步在 Sun-Panel 2.0.2 全面失效**：卡片枚举原走非官方内部接口
  `POST /api/panel/itemIconGroup/getList` + `/api/panel/itemIcon/getListByGroupId`，
  升级后面板返回 404「Not Found」，前端报
  `面板卡片枚举失败: list_groups: Expecting value: line 1 column 1 (char 0)`，
  预览被锁成「数据源过期」、apply 一律 409。
- **改法**：新增 `sunpanel/enumerate.py`，候选集 = 发现端口 ∪ 手动绑定 ∪ v1 遗产 ∪ 本地 cards 表，
  逐个 `POST /openapi/v1/item/getInfoByOnlyName`（官方契约）校验存在性；
  `web/api/sync.py::_load_cards` 优先用它（meta 里标 `enumerator=openapi`），
  内部枚举降级为老面板兜底。面板再升级也不受影响。
- **P0 加密种子跟容器走、重建即失联**：`core/crypto.py` 原来用
  `/etc/machine-id` + `os.uname().nodename` 派生密钥，容器 hostname 默认是容器 ID，
  `docker compose up` 重建后所有已加密配置永久不可解（实测 `/api/config` 500 InvalidTag）。
  现在种子优先取 `UGNAS_BRIDGE_SEED` 环境变量，其次状态目录 `seed` 文件（0600，随 state 卷持久化），
  再退老的 machine-id + hostname 算法；同进程内缓存，避免状态目录不可写时反复换种子。
- 删除不再阻断整批：删除仍走内部接口，不可用时只在结果里标失败（原逻辑已如此，本次加以说明）。
- 版本号 `2.0.2`。

### 新增
- `tests/test_enumerate_openapi.py`：official-OpenAPI 枚举的单元测试（命中/缺失/异常/空候选）。
- `docs/28-SunPanel2.0.2适配.md`：本次改动的背景、接口对照、部署与回滚。

### 部署提示
- 源码挂载部署（不重建镜像）时：`/app` 挂源码（只读）即可，`PYTHONDONTWRITEBYTECODE=1`；
  state/logs 仍各自挂卷；`seed` 文件必须与 `ugnas_bridge.db` 一起留在 state 卷里。
## v2.0.1（2026-10-31）
### 修复
- **四态误判 P0**：四态判定接入 `discover/host_probe.py` 宿主 TCP 探测（tailscale 容器 netns=host 跳板）+ `health` up 端口第三层兜底；宿主网络/容器扫描漏网端口不再被误判 `expired`。
- **v1 遗产保护**：`state/cards_state.json` 中的 v1 `ugnas-<port>` 卡纳入 protected 池，不判过期、不删除；`ugnas-desktop` 与非 `ugnas-<port>` 用户卡不进入四态管理。
- **同步 apply 验证**：真实面板创建/更新卡到指定 QA 分组并回读通过（`create/update ok1/fail0`）；修正 `apply` 响应与前端成功提示。
- 版本号 `2.0.1`。
- 详见 `docs/27-四态三层兜底修复.md`。

## v2.0.0（2026-10-31）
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
- Sun-Panel 同步链路补验 PASS（四态 new24/update2/expired14/same11 实时面板；3 卡同步/回滚演练）
- QA 3 P0 真实面板复验 PASS（见 docs/22）；QA 复测 13/14 项关闭、P1-6 已复修（见 docs/24）

### 已知限制
- **arm64 运行验证：v2.1 补**（NAS SSH 通道受限）
- **ghcr.io 在部分国内云默认网络不可达**（如华为云）；此类环境请用裸机安装或自配镜像源
- **面板若未开启公开访问，需配置管理员账号**才能枚举卡片做四态预览（不配则仅本地快照且禁止 apply）

## v1.x
- 见 main 分支归档（免登录桥接 + 26 卡改写，生产运行）

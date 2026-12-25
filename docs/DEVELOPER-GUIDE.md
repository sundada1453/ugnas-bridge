# 二次开发与第三方导航页对接指南

本指南面向希望基于 `ugnas-bridge` 做二次开发、或将其接入其他导航面板（如 Homepage、Dashy、Homer、Heimdall、Homarr、1Panel 等）的开发者。

文内所有路径、类名、函数名、路由与数据表均基于当前 `v2.1.1` 代码结构。如果你关注的是多发现源、多图标源、告警通知等更宏大的插件化规划，请同时参考仓库内的 [`docs/36-扩展架构与插件化设计.md`](36-扩展架构与插件化设计.md)。

---

## 一、架构分层与复用边界

整个项目的核心链路可以拆成三层：

```text
┌────────────────────────────────────────────────────────────────┐
│ 面板适配与前端层（二开主要改动区）                              │
│ sunpanel/client.py  sunpanel/internal.py  sunpanel/enumerate.py│
│ web/api/sync.py     web/api/config.py     web/static/*         │
└───────────────────────────────▲────────────────────────────────┘
                                │
┌───────────────────────────────┴────────────────────────────────┐
│ 编排与四态差异层（与具体面板无关，可直接复用）                  │
│ sunpanel/diff.py    sunpanel/ownership.py  sunpanel/icon.py    │
│ service/sync_service.py  service/discover_service.py           │
│ service/health_service.py                                      │
└───────────────────────────────▲────────────────────────────────┘
                                │
┌───────────────────────────────┴────────────────────────────────┐
│ 绿联通道与发现底座（与具体面板完全解耦）                        │
│ ugreen/client.py    discover/*    store/db.py                  │
│ web/api/open.py     web/security.py                            │
└────────────────────────────────────────────────────────────────┘
```

### 模块复用对照表

| 模块 / 文件 | 是否绑定 Sun-Panel | 说明 |
| --- | --- | --- |
| `ugreen/` | 否 | 绿联 UGOS 登录、RSA 加密与 `dockerToken` 交换 |
| `discover/` | 否 | UGOS Docker API、容器终端扫描、宿主监听探测、落地路径识别 |
| `web/api/open.py`、`web/security.py` | 否 | `/open/<port>` 跳转、30 天 `dsb_open` 访问票、限速与白名单 |
| `store/db.py` | 否 | SQLite 数据底座（`config`、`apps`、`cards`、`sync_runs`、`health`、`audit`、`ignored_candidates`、`bookmarks`） |
| `sunpanel/diff.py` | 否 | 四态 + `unknown` 差异引擎，只处理端口与字段，不调 Sun-Panel 接口 |
| `sunpanel/ownership.py` | 否 | 按 URL 是否指向 `<UGNAS_BRIDGE_BASE>/open/<port>` 判定托管归属 |
| `sunpanel/icon.py` | 否 | 四级图标回退（`dashboard-icons` CDN → favicon 缓存 → 字母底图 SVG → 手动） |
| `service/sync_service.py` | 轻度耦合 | 同步计划、快照与回滚逻辑通用，仅通过鸭子类型调用 `client` 与可选 `panel` |
| `sunpanel/client.py`、`internal.py`、`enumerate.py` | 是 | Sun-Panel OpenAPI v1 客户端、删除用内部接口、按 `onlyName` 枚举 |
| `service/bookmark_service.py` | 是 | 书签独立分组同步到 Sun-Panel |
| `web/api/sync.py`、`web/api/config.py` | 是 | 路由层直接读取 `sunpanel` / `sunpanel_admin` 配置并实例化客户端 |
| `web/static/index.html`、`app.js`、`app.css` | 是 | 零构建前端，设置页卡片与文案当前面向 Sun-Panel |

> 说明：`sunpanel/diff.py`、`sunpanel/ownership.py`、`sunpanel/icon.py` 虽然放在 `sunpanel/` 目录下，但内部逻辑已经与具体面板 API 解耦，接入其他导航页时可以直接导入复用。

---

## 二、方式一：零改代码接入任意第三方导航页（最快上手）

如果你只想在 **Homepage、Dashy、Homer、Heimdall、Homarr、1Panel 或浏览器书签** 里实现「点击卡片免登录打开绿联容器」，不需要修改任何代码。

### 1. 跳转链接格式

```text
<UGNAS_BRIDGE_BASE>/open/<端口>
```

示例：

- 常规应用：`https://bridge.example.com/open/8097`
- 首页在子路径的应用（例如 Clash / Mihomo 的 `/ui`）：`https://bridge.example.com/open/9090?p=/ui`（`?p=` 仅接受以单个 `/` 开头的站内路径）
- 兼容旧式全站口令（不推荐写入公网导航页）：`<UGNAS_BRIDGE_BASE>/open/<端口>?k=<UGNAS_BRIDGE_KEY>`

浏览器首次点击 `/open/<端口>` 时会弹出访问码输入框，校验通过后签发 30 天有效的 `dsb_open` Cookie（仅限 `/open` 路径），之后再点任何托管卡片都会直接免登录跳转。

### 2. 白名单前提（防踩坑）

`web/api/open.py` 中的 `_allowed_ports()` 在数据库非空时，**只对已登记端口发票**：

```text
可发票端口 = (apps 表中的端口 ∪ cards 表中的端口) − ignored_candidates 表中的端口
```

因此，不接 Sun-Panel 时，请先在管理台执行一次以下任一操作，把需要直达的端口写入 `apps` 表：

- 前往「应用清单」点击**一键发现**（调用 `POST /api/discover/run`）
- 或使用**手动绑定端口**（调用 `POST /api/apps/manual`）

若跳过这一步，访问未登记的 `/open/<端口>` 会被审计记录并返回 `404 not found`。

### 3. 可供外部脚本 / 插件拉取的接口

除了 `/icons/*` 与 `PUBLIC_API` 白名单外，所有 `/api/*` 接口均需先通过 `POST /api/login` 获取 `dsb_session` Cookie（生产环境禁用 `UGNAS_DEMO_AUTH`）。

| 接口 | 鉴权 | 用途与关键返回 |
| --- | --- | --- |
| `GET /api/apps` | `dsb_session` | 返回 `apps` 表中全部已发现应用（`container_id`、`name`、`net`、`ports`、`source`、`state`、`discovered_at`） |
| `GET /api/cards` | `dsb_session` | 返回本地 `cards` 表最近一次同步快照 |
| `POST /api/discover/run` | `dsb_session` | 触发一次全量发现（在后台线程运行，耗时约 2–3 分钟） |
| `POST /api/apps/manual` | `dsb_session` | 批量登记手动端口，请求体如 `{"ports":[6080], "names":{"6080":"vnc"}}` |
| `GET /icons/app-<port>.png` 或 `.svg` | 公开直连 | 复用桥接已缓存的应用 favicon 或兜底字母底图 SVG |

第三方导航页也可以直接配置上述 `/icons/...` URL 作为卡片图标，或者定期调 `GET /api/apps` 自动生成自己的配置清单。

---

## 三、方式二：编写新导航页适配器（接入四态同步与快照回滚）

如果你希望在 `ugnas-bridge` 管理台里对新的导航页使用「四态差异预览 → 勾选执行 → 自动快照 → 一键回滚」，只需编写一个薄适配器并挂接到现有编排层。

### 1. 直接复用的四个核心组件

- **`sunpanel/diff.py`**：提供 `Card`、`DiscoveredApp`、`Evidence`、`diff()`、`summarize()`，产出 `new` / `update` / `expired` / `unknown` / `same` 五档结果。
- **`sunpanel/ownership.py`**：提供 `classify_url(url, bridge_base, key)`，只要目标面板某条目的 `url` 指向 `<UGNAS_BRIDGE_BASE>/open/<port>` 即判定为 `managed`，其余一律视为 `unmanaged`，保护用户在第三方导航页里手工维护的卡片。
- **`sunpanel/icon.py`**：提供 `resolve()`，自动按 `dashboard-icons` CDN → 应用 favicon 本地缓存 → 内置字母底图 SVG → 手动四级回退生成图标地址。
- **`service/sync_service.py`**：提供 `SyncService`，封装 `plan()`、`apply()`、JSON 快照落盘（`state/snapshots/cards_state_*.json`）与 `rollback()`。

### 2. 目标面板适配器最小契约

现有 `SyncService` 采用鸭子类型调用 `client` 与可选的 `panel`（删除用）。参考 `docs/36-扩展架构与插件化设计.md` 的 `DestinationProvider` 方向，新适配器建议实现以下最小方法集合：

```python
from typing import Any, Dict, List, Optional, Protocol


class NavPanelClient(Protocol):
    """目标导航页适配器最小契约（与 SyncService 鸭子类型兼容）"""

    def list_groups(self) -> List[Dict[str, Any]]:
        """返回分组列表，元素至少含 {"itemGroupID": ..., "title": ...}"""
        ...

    def create_group(self, title: str) -> Dict[str, Any]:
        """创建或获取同名分组，返回至少含 {"itemGroupID": ...}"""
        ...

    def list_cards(self) -> List[Dict[str, Any]]:
        """返回面板原始卡片列表，交由 classify_url/classify_items 过滤出托管 Card"""
        ...

    def create_item(
        self,
        only_name: str,
        title: str,
        url: str,
        icon_url: str = "",
        lan_url: str = "",
        item_group_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """新建一条托管卡片"""
        ...

    def update_item(self, only_name: str, **fields: Any) -> bool:
        """按唯一标识更新卡片（SyncService 会传入 title / iconUrl / url / itemGroupID / lanUrl）"""
        ...


class NavPanelDeleter(Protocol):
    """可选删除接口（用于清理 expired 卡片与回滚 create 操作）"""

    def delete_items_by_names(self, names: List[str]) -> Dict[str, List[str]]:
        """返回 {"deleted": [...], "missing": [...]}"""
        ...
```

> 提示：如果新导航页本身没有分组 ID 概念（例如仅按分组名划分），可在适配器内部把分组名映射为稳定的整型 ID 或在同步配置层放宽 ID 类型转换（当前 `service/sync_service.py` 中的 `_as_int()` 会把分组 ID 转为 `int`）。

### 3. 接入现有代码的 4 个位置

1. **新增适配器模块**
   - 建议新建 `panels/` 目录（如 `panels/homepage.py`、`panels/dashy.py`），实现上述 `NavPanelClient`（以及可选的 `NavPanelDeleter`）。
   - 如果目标面板是文件型，内部维护「唯一标识 ↔ 配置文件条目」映射，并在 `list_cards()` 中返回包含 `onlyName`、`title`、`url`、`iconUrl`、`itemGroupID`、`lanUrl` 的标准字典，方便直接交给 `sunpanel.ownership.classify_items()` 做归属判定。

2. **配置与分组分发（`web/api/config.py`）**
   - 在 `_FIELDS` 字典中新增面板配置键（例如 `"panel_type": ("kind",)`、`"homepage": ("config_path",)` 或 `"dashy": ("base", "token")`），即可自动复用 `put_cfg()` / `get_cfg()` 的加密落盘与 `***` 脱敏回显。
   - 修改 `list_groups_raw()` 与 `groups_create()`，按当前启用的面板类型分发到对应适配器，而不是写死 `SunPanelClient`。

3. **同步路由与编排（`web/api/sync.py`）**
   - 调整 `_panel()` 与 `_load_cards()`，根据当前配置实例化对应适配器，取代写死的 `PanelInternal` 与 `SunPanelClient`。
   - 同步路由中的 `preview()`、`apply()`、`rollback()`、`fix_icons()` 传入统一的适配器实例给 `SyncService`。
   - 如果还需要把管理台的「书签」页同步到新面板，再同步适配 `service/bookmark_service.py`（当前也直接依赖 `SunPanelClient`）。

4. **前端设置页（`web/static/index.html`、`web/static/app.js`）**
   - 前端为零构建原生三文件，无需 Node/Webpack。只需在 `index.html` 的设置页卡片中增加面板类型选择与对应表单字段，并在 `app.js` 绑定读写接口即可。

---

## 四、三类常见第三方导航页实战接入思路

### 1. API 驱动型（Sun-Panel、Homarr、1Panel 等）

- 封装 HTTP 客户端，完成鉴权头、超时与错误码转换。
- 若面板没有「列出全部卡片」接口，可参考 `sunpanel/enumerate.py` 的做法：以 `发现应用端口 ∪ 手动绑定端口 ∪ 本地 cards 表端口` 组成候选集，按约定键名（如 `ugnas-<port>`）逐个精确查询；任意一次查询报错即标记 `healthy=False`，阻止上层拿残缺数据写入。

### 2. YAML / JSON 配置文件驱动型（Homepage、Dashy、Homer 等）

这类导航页没有写卡片 API，推荐通过 Docker 挂载目录让 `ugnas-bridge` 直接维护配置文件：

```yaml
# docker-compose.yml 片段示例
volumes:
  - "./state:/app/state"
  - "./logs:/app/logs"
  - "./homepage-config:/mnt/homepage"
```

实现要点：

- **保留注释与用户内容**：Homepage `services.yaml` 建议引入 `ruamel.yaml` 做往返读写（避免普通 `yaml.safe_dump` 冲掉用户注释与缩进）。
- **只动托管项**：读取条目时用 `classify_url(href, bridge_base)` 判断；只对指向 `<UGNAS_BRIDGE_BASE>/open/<port>` 的条目做新增、更新或清理，绝不触碰用户手写的其他分组和条目。
- **原子写入与备份**：写文件前先备份到 `state/snapshots/`，先写同目录临时文件再 `os.replace()` 原子替换，防止半截文件破坏面板。

Homepage `services.yaml` 托管条目示例（以占位域名演示）：

```yaml
- 绿联NAS:
    - Emby:
        icon: https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/emby.svg
        href: https://bridge.example.com/open/8097
        description: 影音库（ugnas-8097）
    - Clash:
        icon: https://cdn.jsdelivr.net/gh/homarr-labs/dashboard-icons/svg/clash.svg
        href: https://bridge.example.com/open/9090?p=/ui
        description: 代理控制台（ugnas-9090）
```

Dashy（`conf.yml` 的 `sections[].items[]`）与 Homer（`config.yml` 的 `services[].items[]`）同理，只需把 `href` / `url` 映射到各自字段即可。

### 3. 自建静态导航页 / 导出型

如果不想维护外部面板，也可以用一个小脚本定期登录并调用 `GET /api/apps`，把返回列表结合 `/icons/app-<port>.png` 渲染成静态 HTML 或 JSON 文件，交给 Nginx 或本服务的 FastAPI 路由直接伺服。

---

## 五、四条安全与稳定性红线

编写或修改任何适配器时，请务必守住以下四条约束：

1. **严格按 URL 签名做归属隔离**：必须通过 `sunpanel.ownership.classify_url()` 确认 URL 指向本实例的 `/open/<port>` 才纳入托管，禁止按分组名或标题批量覆盖、删除用户自建卡片。
2. **枚举或解析失败时拒绝同步**：远端 API 超时、返回非 JSON 或本地 YAML 语法错误时，`list_cards()` 必须抛错或标记不健康，让 `apply()` 返回 `409` / 回退只读快照；严禁把空列表传给 `diff()` 引发全量重复建卡。
3. **不放宽 `expired` 判死规则**：`expired` 必须同时满足「发现层 / 宿主探测 / 健康探测三层活证据全死」和「发现层存在该端口的非 `running` 容器记录（正向死亡确认）」；证据不足时保持 `unknown` 默认跳过。
4. **写入前必留快照，保留 `/open` 防护**：所有变更写入前走 `SyncService._snapshot()` 留档，不要绕过 `web/api/open.py` 的访问码校验、失败限速与 `_allowed_ports()` 端口白名单。

---

## 六、常见轻量二次开发速查

- **新增应用默认落地子路径**：编辑 `web/api/open.py` 的 `ENTRY_PATHS` 字典（例如 `9090: "/ui"`、`5678: "/web/"`），卡片链接无需带 `?p=` 也会自动跳进界面。
- **新增应用图标别名**：编辑 `sunpanel/icon.py` 的 `ALIASES` 字典，把容器名映射到 `homarr-labs/dashboard-icons` 的 SVG 文件名。
- **新增发现源、图标源或告警通知**：参考 [`docs/36-扩展架构与插件化设计.md`](36-扩展架构与插件化设计.md) 中的 `DiscoveryProvider`、`IconProvider`、`Notifier`、`GatewayProvider` 分层设计。

---

## 七、本地开发环境、测试与提交规范

### 1. 安装依赖与本地启动

要求 Python 3.11+：

```bash
pip install -r requirements.txt
uvicorn web.app:app --reload --port 8770
```

> 本地开发或截图调试界面时可临时设置 `UGNAS_DEMO_AUTH=1` 跳过鉴权，**生产环境严禁设置**。

### 2. 运行核心单元测试

仓库内核心回归测试可直接使用 `python3` 运行：

```bash
python3 tests/test_diff.py
python3 tests/test_ownership.py
python3 tests/test_sync_service.py
python3 tests/test_open_redirect.py
python3 tests/test_icon.py
```

### 3. 提交前自检

- 请勿提交 `state/`、`logs/`、`.db`、`seed` 等运行期数据目录。
- 请勿在源码、文档或测试脚本中写入真实公网 IP、个人 `ug.link` 别名、域名、账号密码或 Token；示例统一使用 `192.168.1.10` 或 `bridge.example.com`。
- 修改涉及 `open.py` 或同步逻辑后，请确认 `test_diff.py`、`test_ownership.py`、`test_sync_service.py`、`test_open_redirect.py` 全部通过。

# Sun-Panel 2.0.2 适配（v2.0.2）

日期：2026-12-10。触发场景：绿联桥迁到 NAS 后，面板已是 Sun-Panel **2.0.2**，「同步任务」页一点预览就报
`面板卡片枚举失败: list_groups: Expecting value: line 1 column 1 (char 0)`，整个四态同步被锁死。

---

## 1. 两个 P0 故障

### 1.1 卡片枚举依赖非官方内部接口（2.0.2 已变）

v2.0.1 的枚举链路（`sunpanel/internal.py`）：

| 用途 | 旧接口 | 2.0.2 实测 |
|---|---|---|
| 分组列表 | `POST /api/panel/itemIconGroup/getList` | **404 `Not Found`**（9 字节纯文本，JSON 解析直接抛错） |
| 分组内卡片 | `POST /api/panel/itemIcon/getListByGroupId` | 同上 |
| 管理员登录 | `POST /api/login` | 仍可用（200） |

`getList` 这条路上游源码（hslr-s/sun-panel `v2.0.2`，`service/router/panel/itemIconGroup.go`）确实还注册着，
但实例实测返回 404，说明部署面板那侧的路由/前置代理与上游不一致。**结论：不能再依赖内部接口。**

### 1.2 加密种子绑在容器 hostname 上，容器一重建配置就报废

`core/crypto.py` 原实现：

```python
seed = /etc/machine-id + os.uname().nodename     # 容器里 machine-id 通常不存在
```

容器 hostname 默认是**容器 ID**，`docker compose up` 重建即变。实测：重建后
`GET /api/config` → 500，`_diag` 显示 4 个配置项全部 `InvalidTag`，NAS 账号 / Sun-Panel Token 全部解不开。

---

## 2. 改法

### 2.1 枚举改走官方 OpenAPI（`sunpanel/enumerate.py`）

面板没有「列出全部卡片」的官方接口，但桥本来就只管自己建的 `ugnas-<port>`，候选集可以自己算：

```
候选 = 发现到的应用端口 ∪ 手动绑定端口 ∪ v1 遗产端口( cards_state.json ) ∪ 本地 cards 表端口
     → 逐个 POST /openapi/v1/item/getInfoByOnlyName
     → 有则收录为 Card，无则记 missing
```

- 好处：只走官方契约，面板再升级也不受影响；本地 cards 表参与候选，等于自愈（面板里还在就能查回来）。
- 代价：看不到「不在候选集里」的外来卡 —— 这些本来也不归桥管（v2.0.1 的 onlyName 白名单同样跳过）。
- 任何一次查询报错即判 `healthy=false`，`_load_cards` 退回本地快照并标注 stale，apply 继续 409 拦截，不会重复建卡。
- 候选集为空（还没跑发现）视为正常态，不再误报「数据源过期」。

`web/api/sync.py::_load_cards` 的返回值新增：`enumerator=openapi / checked / missing`，前端「数据源」提示可据此排障。

### 2.2 加密种子改为状态目录文件（`core/crypto.py`）

优先级：

1. `UGNAS_BRIDGE_SEED` 环境变量（迁移/灾备时显式指定）；
2. **状态目录 `seed` 文件**（`0600`，随 state 卷持久化，容器重建/升级都不变，首次随机生成）；
3. `应用目录/seed`（源码挂载部署时用于指定种子，本次迁移即用它复用旧种子的历史数据）；
4. 兜底才回落老算法（裸机部署兼容）。

同进程内缓存种子，避免状态目录不可写时每次调用都换种子。

---

## 3. 本次迁移实测（2026-12-10）

| 项 | 结果 |
|---|---|
| `/api/health` | `{"ok":true,"version":"2.0.2","configured":{"ugreen":true,"sunpanel":true,"health":true}}` |
| `/api/discover/run` | `count=39`（container-scan 9 / portMapping 23 / unknown 7） |
| `/api/sync/preview` | `source=panel, stale=false, enumerator=openapi, checked=41, missing=6`；四态 `new 6 / update 7 / expired 0 / same 28` |
| `/api/sync/apply`（选了 7 条 update） | `ok 7 / fail 0`，快照 `state/snapshots/cards_state_20261210_064728.json` |
| 再预览 | `new 6 / update 0 / expired 0 / same 35`（更新落地生效） |
| 26 个 `/open/<port>?k=` | 带口令 302、无口令 401 |

`new 6` 是真实新增容器（tailscale:443、douk-downloader:5555、tvbox 5678、onlyoffice-portal 8090、
ugnas-bridge-src:8770 自身、omnibox 9534），未自动建卡，等人工勾选。

## 4. 部署形态（NAS 上当前跑法）

面板里的 compose 是只读的，所以用「源码挂载」拿代码、`state/logs` 各自挂卷，改动无需重建镜像：

```yaml
services:
  ugnas-bridge:
    image: ghcr.io/sundada1453/ugnas-bridge:latest
    container_name: ugnas-bridge-src
    hostname: ugnas-bridge          # 仅用于依赖 hostname 的老种子兜底；新逻辑以 seed 文件为准
    restart: unless-stopped
    ports: ["8770:8770"]
    environment:
      UGNAS_BRIDGE_PORT: "8770"
      UGNAS_BRIDGE_BASE: "http://192.168.5.10:8770"
      UGNAS_BRIDGE_KEY: "<32位口令>"
      UGNAS_BRIDGE_DB: "/app/state/ugnas_bridge.db"
      UGNAS_LOG_DIR: "/app/logs"
      PYTHONDONTWRITEBYTECODE: "1"
    volumes:
      - "/volume1/work/ugnas-bridge-src:/app:ro"
      - "/volume1/docker/ugnas-bridge/state:/app/state"
      - "/volume1/docker/ugnas-bridge/logs:/app/logs"
```

- 改代码 = 改 `/volume1/work/ugnas-bridge-src`（容器内 `/app`）→ 面板「停止 → 启动」即生效。
- **`/app/state/seed` 与 `ugnas_bridge.db` 必须一起备份**，缺一个就再也解不开配置。
- 正式发布应把源码烘进镜像（`v2.0.2` tag）后去掉 `/app` 挂载，同时把 seed 留在 state 卷。

## 5. 回滚

1. 面板「同步任务」→「回滚上次」用 `state/snapshots/cards_state_*.json` 还原卡片；
2. 代码回滚：`/volume1/work/ugnas-bridge-src` 换回 `v2.0.1` 内容 + 面板重启；
3. 不要把 `seed` 文件删掉再启动，否则历史配置永久不可解。

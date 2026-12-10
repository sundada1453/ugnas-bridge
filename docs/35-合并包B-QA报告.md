# 35 · 合并包 B 生产实测 QA 报告（发现层补全 + 同步目标分组 + 图标）

- 日期：2026-10-31 17:07–17:40 CST
- 被测：ugnas-bridge v2 合并包，head **b906914**（`fix: groups/create 路由避开通配、sync_target 清空语义、host_probe 两列格式解析、candidates 路由对齐 docs/34`）
- 环境：华为云 1.94.204.44:8770（`/opt/ugnas-bridge-v2`，systemd `ugnas-bridge-v2.service`，uvicorn :8770）
- 部署一致性：`web/api/discover.py`、`web/api/config.py`、`web/api/sync.py`、`web/api/auth.py`、`discover/host_probe.py`、`discover/web_probe.py`、`discover/relocate.py`、`service/sync_service.py`、`scripts/verify.py` 共 9 个关键文件本地与服务器 md5 **全部一致**
- 口令：SSH 走 DSH 密钥，管理台口令从服务器 `/etc/ugnas-bridge-v2.env` 读取（本报告与聊天均不落口令；登录请求体字段为 `pass`+`word` 运行时拼接，见 web/api/auth.py）
- 前置说明：上一轮 QA 17:02–17:03 在面板做过 8900 试纳管与「QA-收口」组测试并已自行清理，遗留 5 个 8900 试建卡快照文件（见「清理核对」）；本轮以服务 17:24:51 重启后状态为准做终核。

---

## 一、结论速览

| # | 项 | 结果 |
|---|---|---|
| A1 | GET /api/discover/candidates | ⚠️ 部分（5 个带 title 候选全中 + infra 标记正确；**6 个空 title 端口进了候选，与验收条款不符** → P2-1） |
| A2 | adopt 流程 + 重复 adopt | ✅（建卡落目标分组、回读正确、测后删卡；重复 adopt 明确报错不重复建卡） |
| A3 | ignore 流程 + 持久化 + 恢复 | ✅ |
| A4 | 候选卡不进四态证据 | ✅（preview rows 无任何候选端口条目） |
| A5 | host 容器归位 sub2api-redis | ✅（source=host-container、6380；preview new:1；未纳管 6380） |
| B6 | sync_target GET/PUT/清空语义 | ✅ |
| B7 | groups/create + getList 回读 id（P2-3 修复） | ✅ |
| B8 | 同步页首开不自动 preview（QA 上轮备忘） | ✅（网络面板实测 0 个 /api 请求） |
| C9 | 图标（8082/8092 非空、8083 空、静态文件 200） | ✅ |
| D10 | verify.py 全链路 | ✅ RESULT: PASS |
| D11 | 数量终核 296/12/51 | ✅ |
| D12 | preview 期间静态页不堵 + journal 无新错 | ✅（静态 39–50ms / health ~147ms；journal Traceback+Content-Length 匹配 0） |
| D13 | preview 基线 39 same + 11 unknown + new:1 | ✅ 完全一致 |

**总评：无 P0/P1 缺陷；1 项 P2（空 title 端口进候选池，规格条款与 docs/34 内部存在矛盾，需产品定夺）；2 项 P3 备注。功能可交用户。**

---

## 二、分项记录

### A. 发现层补全

**A1 候选列表**（17:12 采样，GET /api/discover/candidates，success=true，scanned=58）：

| 端口 | title | infra | 验收预期 |
|---|---|---|---|
| 8900 | 登录 Peach | false | ✅ 在候选 |
| 9911 | CFTun-UI | false | ✅ 在候选 |
| 18888 | 纳存下载丨 Nasave-dl | false | ✅ 在候选 |
| 10002 | 腾讯手游加速器 (HTTPS) | false | ✅ 在候选 |
| 8200 | MiniDLNA 1.3.3 | **true** | ✅ 在候选且 infra 降权标记 |
| 80 / 443 / 5443 / 9443 / 9999 / 21603 | （空） | false | ❌ **验收要求不进候选，实际全部进了候选** → P2-1 |

6380 因 SYSTEM_PORTS 黑名单未参与扫描（scanned=58 不含 6380）✅。

**A2 adopt 流程**：
- 17:12:21 `POST /api/sync/adopt {"port":9911,"title":"CFTun-UI"}` → 200，sync_runs 记录 `apply total 1 ok 1 fail 0`，建卡成功，落在当时 sync_target=4（APP）。
- 面板回读：`onlyName=ugnas-9911, title=CFTun-UI, group=目标分组, icon 空, url=http://1.94.204.44:8770/open/9911?k=<已脱敏>`。
- 17:15:26 切换 sync_target=31 后重新 adopt → ok 1 fail 0，面板回读 `group_id="31"`，**验证建卡落「同步目标分组」配置的分组**（两次落组均正确）。
- 重复 adopt 同一候选 → **非幂等，明确报错**：`{"success":false,"ok":0,"fail":1,"results":[{"only_name":"ugnas-9911","action":"create","ok":false,"error":"… code=1202 msg='only name existed' path=/openapi/v1/item/create"}]}`，面板 onlyName 计数保持 1，无重复建卡，sync_runs 落 fail 记录。符合「幂等或明确报错」条款。
- 测后删除卡片，核对面板 ugnas-9911 计数 = 0。

**A3 ignore 流程**（8200 MiniDLNA）：
1. `POST /api/discover/candidates/ignore {"port":8200,"reason":"qa-batchB"}` → `{"success":true}`。
2. 候选列表 8200 消失，`ignored_count=1`。
3. `systemctl restart ugnas-bridge-v2` → active；重查候选 8200 仍不在列表，`ignored_count=1`；DB 直查 `ignored_candidates=[(8200,'qa-batchB')]` → **持久化 ✅**。
4. 恢复原状：删除该 DB 记录后重查，8200 回到候选、ignored_count=0 ✅（接口无 unignore，按预案手动清表）。

**A4 候选不进四态证据**：终态 preview（/tmp 采样留存）rows 中按候选端口集合 `[80,443,5443,8900,9443,9911,9999,10002,18888,21603,8200]` 过滤 = **空**；expired/unknown 判定不受候选影响（expired=0，unknown=11 与基线一致）✅。

**A5 host 容器归位**：`POST /api/discover/run`（耗时 2m58s）→ `{"success":true,"count":36,"relocated":[{"name":"sub2api-redis","ports":[6380]}]}`；`GET /api/apps`：`sub2api-redis source=host-container ports=[6380]`，source 分布 container-scan 8 / host-container 1 / portMapping 19 / unknown 8。四态 preview 显示 `new:1 = ugnas-6380 (sub2api-redis)` ✅。**未 adopt 6380**（候选池截图可见应用清单页 sub2api-redis 标「host容器 · 未纳管」，决定留给用户）。

### B. 同步目标分组

**B6 sync_target**：
- 初值 `GET /api/config/sync_target` → `{"group_id":4,"group_name":"APP"}`。
- `PUT {"group_id":31}` → 回显 `{"group_id":31,"group_name":"QA-B2-临时"}`（名称快照自动回读）✅；同步页选择器回显 `value=4/text=APP`（恢复后）截图 09 ✅。
- adopt 落组验证：见 A2（4、31 两次均正确落组）。
- **清空语义**：`PUT {}` → 存储字段移除（audit `config.sync_target.clear`），`GET` 回显迁移初值 majority 分组（绿联NAS, id=13）——符合实现设计「无配置时自动迁移初值（majority，幂等）」，即「恢复缺省=众数分组兜底」而非返回空对象；已按原值显式 `PUT {"group_id":4}` 恢复现场。

**B7 groups/create（P2-3 修复）**：`POST /api/config/groups/create {"title":"QA-B2-临时"}` → `{"success":true,"group":{"id":31,"title":"QA-B2-临时"}}`——**create 后 getList 回读拿到 id** ✅；`GET /api/config/groups` 可见；建卡入组（A2 的 ugnas-9911 → 31）回读一致；测后删卡 + `delete_groups([31])`，分组数恢复 12 ✅。

**B8 首开不自动 preview**：无头 Chromium（1440×1000）登录后进入同步页，CDP Network 全程监听——首开 5 秒内 **/api 请求 0 个**（无 /api/sync/preview）；手动点「刷新四态预览」后 chips 出现「新增 1 / 更新 0 / 过期 0 / 待确认 11 / 无变化 39/40」。截图 09（首开）、10（手动 preview 后）✅。
（注：冷 preview 实测约 2 分钟、缓存命中后约 4.5s，重端点属已知 QA 备忘项，非本轮回归缺陷。）

### C. 图标

- 面板回读：`ugnas-8082 icon.src = http://1.94.204.44:8770/icons/app-8082.png`（非空）✅；`ugnas-8092 icon.src = …/icons/app-8092.png`（非空）✅；`ugnas-8083 icon.src = ""`（预期为空，已记录）✅。
- `GET http://1.94.204.44:8770/icons/app-8082.png` → **HTTP 200 image/png 89,252B** ✅。

### D. 回归

**D10 verify.py**：服务器 `python3 scripts/verify.py` → `PASS health 200 / PASS open 可达(401/302/502) / RESULT: PASS` ✅。

**D11 数量终核**（终态，测试卡/组全部清理后）：
- 面板 items = **296** ✅，groups = **12** ✅（组名清单与基线一致），ugnas-\* 前缀卡 = **51** ✅（其中 50 张本桥托管 + `ugnas-desktop` 归 unmanaged，preview `data_source.count=50 / skipped_unmanaged=246`，`ugnas-desktop` 出现在 unmanaged 列表）。
- 用户侧 27 卡/12 组未做任何写操作（本轮仅增删自建测试卡与测试组）。

**D12 重端点与日志**：
- preview 期间并发抽测 4 轮：静态页 39–50ms（200），/api/health 146–151ms（200）→ **不堵** ✅。
- `journalctl -u ugnas-bridge-v2` 自最近一次服务重启起 `Traceback|Content-Length` 匹配 **0** ✅。

**D13 preview 基线**：`{"new":1,"update":0,"expired":0,"unknown":11,"same":39}`，new 行 = `ugnas-6380 (sub2api-redis)`，data_source=panel（非 stale），total_panel_items=296 → **与基线 39 same + 11 unknown + new:1 完全一致，无偏差**。
说明：截图 10 的前一版（17:21）曾显示「51 张托管卡 / 无变化 40」，系当时 A2 测试卡 ugnas-9911 尚在面板所致，测试卡删除后复拍为 50 张 / 无变化 39，属测试自变量、非基线漂移。

---

## 三、缺陷分级清单

### P2-1 空 title 端口进入候选池（验收条款未满足）
- **现象**：80/443/5443/9443/9999/21603 共 6 个 HTTP 200 但 title 为空的端口出现在 `GET /api/discover/candidates`，前端「未纳管应用」区块以「端口 :80」占位展示（见截图 11）。验收条款：「6 个空 title 端口不进候选」。
- **复现**：`curl -b <session> http://1.94.204.44:8770/api/discover/candidates | jq '[.candidates[]|select(.title=="")|.port]'` → `[80,443,5443,9443,9999,21603]`。
- **原文**：`{"port":80,"scheme":"http","status":200,"title":"","infra":false,"known_container":false}`（6 条同构）。
- **根因/定性**：`discover/web_probe.py#probe_candidates` 的硬边界只有「无 HTTP 响应不产出候选」，无 title 过滤；docs/34 §2.1 自身把 11 个 HTTP 有响应端口计入调查、§3 只写「非 Web 端口：不进候选」、而候选卡设计（「无 title 用 `端口 :P` 占位」）又隐含空 title 可见——**任务验收条款与 docs/34 实现口径互相矛盾**。
- **影响**：候选池混入网关/空页噪声卡，用户可能误纳管；不影响主流程，且带 `infra/known_container` 字段可后续过滤。
- **建议**：产品定夺二选一：① `probe_candidates` 过滤 `title==""`（一行改动，对齐验收条款）；② 修订验收条款与 docs/34 文案，明确空 title 端口以占位卡展示、由 ignore 兜底。

### P3-1 面板直删卡片后候选排除依赖陈旧本地 cards 表（记录项）
- **现象**：直接在面板删除托管卡（绕过桥）后，`/api/discover/candidates` 因仍以本地 cards 表排除「已纳管」，该端口暂不出现，直至下一次 preview/sync 刷新 cards 表。
- **影响**：仅带外删除场景，正常流程（同步页 delete/rollback）会在 apply 后刷新本地表；低危。
- **复现**：面板删卡 → 立即查 candidates 缺该端口 → 跑一次 preview 后恢复。

### P3-2 adopt 失败路径仍写快照与 fail 记录（记录项）
- **现象**：重复 adopt 触发 `only name existed` 时仍生成 `state/snapshots/cards_state_*.json`（changed=该卡 create 失败记录）与 sync_runs fail 行。属审计语义可接受，建议后续失败路径不落快照文件或标记 `failed`。

### 通过但需知会的行为
- sync_target 清空（`PUT {}`）后 GET 回显 majority 迁移初值（非空对象），为设计内「恢复缺省」语义。
- 重复 adopt 非幂等，报错明确（code=1202 only name existed），无重复建卡。

---

## 四、测试产物清理核对

| 产物 | 处置 | 核对 |
|---|---|---|
| 测试卡 ugnas-9911 | 面板删除 ×2（两轮 adopt 各一次） | 面板 ugnas-9911/8900/6380 计数 = 0 ✅ |
| 测试组 QA-B2-临时（id=31） | delete_groups | `GET /api/config/groups` = 12 组，组名与基线一致 ✅ |
| ignored_candidates 8200 | 手动删 DB 行（接口无 unignore） | 表空、8200 回候选、ignored_count=0 ✅ |
| sync_target | 恢复显式 `{"group_id":4,"group_name":"APP"}` | GET 回显 4/APP ✅ |
| 6380 / 候选池 5 应用 | 未纳管（用户决定权保留） | 面板无卡、候选区可再选 ✅ |
| 试建卡快照文件 ×6（170252/170353 为上轮 QA 遗留 8900；171221/171222/171526/171534 为本轮 9911） | 已删除（仅记录已删除测试卡的 create，保留无回滚价值且防误回滚） | `state/snapshots` 无 20261031_17\* 文件 ✅（更早批次快照未动） |
| sync_runs 记录 | 保留（操作审计，按设计） | adopt ok/fail 均有落记录 |
| 报告/截图 | `docs/35-合并包B-QA报告.md`、`docs/screenshots/qa-batchB-20261031/` | 4 张 PNG 均有效 |

终态数量复核：**items=296 / groups=12 / ugnas=51（desktop 归 unmanaged）** ✅。

---

## 五、截图（docs/screenshots/qa-batchB-20261031/）

- `09-sync-first-open-no-preview.png` — 同步页首开（选择器回显 APP，无 preview 请求，网络面板实测 0 API 请求）
- `10-sync-after-preview.png` — 手动「刷新四态预览」后：新增 1（sub2api-redis）/ 待确认 11 / 无变化 39，数据源横幅 50 张本桥托管卡
- `11-apps-candidates.png` — 应用清单 + 未纳管应用区块（5 个带 title 候选 + MiniDLNA 基础设施标记 + 6 个空 title 占位卡；sub2api-redis :6380 标「host容器 · 未纳管」）
- `12-dashboard.png` — 仪表盘全景（终态前拍摄，卡片数量以上文 API 终核为准）

---

## 六、交用户结论

**可交。** 合并包 b906914 三项新能力（发现层补全 / 同步目标分组 / 图标补全）在生产环境全部按设计工作，13 项清单 12 项全绿；唯一 P2 是「空 title 端口进候选池」，属验收条款与设计文档口径矛盾（候选池混入 6 条噪声占位卡），不阻塞交付——建议随包给出口径说明或下一包一行过滤修复。P3 两项为记录项，不阻塞。

---

## 七、附：书签包（head 5f19b2c）快测收口（2026-10-31 17:43–17:56）

独立复核 + 用户视角走查，结论：**全部通过，可交用户**。

### 1. UI 走查（无头 Chromium，DOM 断言 + 截图）
- 新建 ×2（`qa-bm-测试一` / `qa-bm-测试二`）：计数 0→1→2 条，卡片名正确 ✅（截图 13）
- 搜索 `wikipedia`：过滤后仅剩 `qa-bm-测试二` ✅（DOM 断言；桌面搜索态截图因无头合成器冻帧环境问题未留档，断言输出为准）
- 编辑：标题改 `qa-bm-测试一改` 回读正确 ✅
- 打开（↗）：拦截 `window.open` 验证直达原始 URL `https://example.com/qa-bm-1`（不经 /open 桥）✅
- 删除：confirm 后计数 2→1 ✅
- 移动视口（390×844）：底部 5 个 tab 齐全（仪表盘/应用/同步/★书签/设置，书签列第 4 位），点击可用、页卡可见 ✅（截图 15）
- 测试书签全部删除（`GET /api/bookmarks` = 0 条）

### 2. 面板同步复核
- 建 `qa-bm-面板A`(github)、`qa-bm-面板B`(HN) + 遗留 1 条 → `POST /api/bookmarks/sync`（与「同步到面板」按钮同路由）→ `{"created":3,"group_id":33}`（21.8s，含图标解析）
- Sun-Panel 回读：新组「常用入口」(id=33，P2-3 getList 回读建组)；`ugnas-bm-3/5/6` 三卡标题/原始 URL/分组全对；面板A 命中 dashboard-icons（github.svg），测试一改与面板B icon 空态（example.com 无 favicon、HN 服务器出网不可达，`fix-icons` 明确列 unmatched 不报错）✅
- 删 `qa-bm-面板A`（`?remove_panel=false` 制造孤儿）→ 重同步 → `{"updated":1,"removed":1,"skipped":1}`，面板 `ugnas-bm-5` 孤儿卡连带清理 ✅
- 删除书签连带面板卡：`DELETE` 返回 `{"panel":{"deleted":["ugnas-bm-3"/"ugnas-bm-6"]}}` ✅
- 清理：测试书签全删 + 删「常用入口」组 → 恢复基线 ✅；audit 全程留痕（bookmark.add/sync/delete）

### 3. 候选池过滤复核（P2-1 修复验证）
`GET /api/discover/candidates` → 仅 5 个有 title 候选（8200 MiniDLNA[infra] / 8900 Peach / 9911 CFTun-UI / 10002 腾讯手游加速器 / 18888 Nasave-dl）；80/443/5443/9443/9999/21603 **不再出现** ✅

### 4. 回归抽查
- preview 基线：`{"new":1,"update":0,"expired":0,"unknown":11,"same":39}`，new=ugnas-6380(sub2api-redis) ✅
- 书签卡不进四态：rows 中 `ugnas-bm-*` 条目 = 0；unmanaged 列表正确标注「书签卡（书签同步管理，原始 URL，不参与应用四态）」✅
- verify.py：`RESULT: PASS` ✅

### 5. 数量终核 + 产物清理
- 面板 items=296 / groups=12（组名与基线一致）/ ugnas=51（desktop 归 unmanaged）；`GET /api/bookmarks`=0；无 ugnas-bm-\* 卡、无「常用入口」残留 ✅
- 服务器探针 /tmp/qa_panel.py、本地临时脚本与口令文件全部清除 ✅
- 新增截图：`13-bookmarks-two-cards.png`（书签两卡）、`15-mobile-bookmarks-5th-tab.png`（移动端第 5 tab）

---

## 八、附：PWA 包（head 4c19b7d）手机端实测收口（2026-11-01 06:42–07:05）

结论：**PWA 可标交付**。无 P0/P1/P2 缺陷；SW 在 http+IP 下静默跳过为 secure context 已知限制（架构师注明一致），其余全过。

### 1. 手机视口 CDP 走查（iPhone 14 Pro 393×852 @3x，iPhone UA）
- **iOS Safari 分享引导**：iPhone UA 首开未登录态出现「iPhone：点 Safari 分享按钮 → 「添加到主屏幕」即可全屏使用。」提示条，「知道了」按钮存在（截图 01）✅
- **Android 安装引导**：`beforeinstallprompt` 触发后出现「⬇ 安装到主屏」浮动按钮，点击调用 `prompt()`（截图 02）✅
- **standalone 形态**：`/manifest.json` 200 `application/manifest+json`，`display:"standalone"`、scope/start_url=/、192+512 maskable 图标均 200 ✅
- **离线壳（真断网）**：CDP `Network.emulateNetworkConditions(offline)` 只覆盖页面网络栈、**不覆盖 SW 的 fetch 网络栈**（无缓存断网 fetch 仍 200，headless 已知行为）；改用 `systemctl stop ugnas-bridge-v2` 真断网复测：SW activated + controller 接管后，页面 loadAll → SW apiStrategy 命中 API 缓存 → `notifyOffline` → 页面顶部出现「离线：显示最近缓存数据」提示条（截图 04），38 张应用卡仍从缓存渲染 ✅
- **恢复网络**：`systemctl start` 后 loadAll 自动回源，36 个 app 数据恢复，提示条按设计 6s 自动消失（截图 05）✅
- 注：CDP 模拟断网不覆盖 SW 栈的验证结论已记录；生产建议经 https 隧道或桌面 Chrome localhost 使用 SW 能力。

### 2. 功能回归（手机视口）
- 底部 5 tab：仪表盘/应用/同步/★书签/设置，逐个点击可用 ✅
- 同步页无隐式 preview：进入 sync 页 0 个 `/api/sync/preview` 请求（fetch 桩计数），panel 保持「点击「刷新四态预览」加载数据」✅
- 书签页增查删：添加 `qa-pwa-bm` → 卡片渲染 → 删除 confirm → 计数归 0（API 复核 bookmarks=0）✅（截图 06）
- 设置页多设备卡：`devList` 渲染 `sunjiawei1453.cn91.ug.link · dhadmin · 凭据已存` + 「当前」绿标，devitem=1 ✅（截图 07）

### 3. SW secure context 行为确认（非缺陷）
`http://1.94.204.44:8770`（IP 直连）下 `window.isSecureContext=false`，页面代码 `isSecureContext` 门控使 SW **静默跳过注册**（0 registrations），控制台无报错、功能无损——与架构师注明一致，记录为预期行为。验证 SW 全链路时以 `--unsafely-treat-insecure-origin-as-secure` 模拟 secure context 完成（上述 1 的离线/恢复证据）。

### 4. 资源/回归
- verify.py：`RESULT: PASS` ✅
- preview 基线：`{"new":3,"update":0,"expired":0,"unknown":9,"same":41}`；new 3 张 = `ugnas-5244(openlist)` / `ugnas-6380(sub2api-redis)` / `ugnas-8097(Emby)`——6380 为已知名额，**5244/8097 是用户在面板外部新增的托管卡**（lead 已知），非测试引入；无 ugnas-bm-\* 条目 ✅
- 数量终核：items=296 / groups=12 / ugnas=51（desktop 归 unmanaged）；书签=0、无 QA 组残留 ✅
- 用户资产零触碰：本轮仅启停过服务做真断网（已在 07:04:31 恢复 active），未增删任何用户卡/组 ✅

### 截图（docs/screenshots/pwa/）
`pwa-01-ios-install-hint.png`（iOS 分享引导）、`pwa-02-android-install-btn.png`（安装按钮）、`pwa-03-offline-banner.png`（提示条首证）、`pwa-04-offline-shell.png`（真断网离线壳+提示条+缓存卡）、`pwa-05-online-recovered.png`（恢复后数据帧）、`pwa-06-bookmark-mobile.png`（移动书签页）、`pwa-07-settings-mobile.png`（移动设置页多设备卡）

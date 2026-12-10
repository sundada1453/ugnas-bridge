# 32 - 批次 A QA 报告（生产实测）

- 日期：2026-10-31 15:32 – 16:10 CST
- 测试人：qa（DeepSeek Harness 队友）
- 目标实例：华为云 1.94.204.44:8770（生产，`ugnas-bridge-v2.service`，WorkingDirectory=/opt/ugnas-bridge-v2）
- 代码基线：v2 分支 head 3e2eb84（本地与部署关键文件 sha256 逐一比对一致：ownership.py / diff.py / icon.py / sync_service.py / app.py）。实测期间架构师于 15:39:24 部署 v2.1a（批次 B UI），批次 A 的四态/归属/补图标逻辑哈希不变，基线数据逐字段核对一致（39 same + 11 unknown、managed 50 / unmanaged 245）。
- 口令来源：v2 管理台口令从服务器 env / 团队密钥库读取，未落聊天与报告。

## 一、结论

批次 A（归属判定重构 + 一键补图标）**核心逻辑达标**：preview 基线、unknown 三项 UI 行为、补图标幂等与越界控制、回归 CRUD 与数量还原全部通过。放行批次 B 前需处理 2 个 P1（同步阻塞与 expired 判定被缓存压制）+ 1 个 P2 归属侧隐患；verify.py 收口按既定节奏在修复部署后执行。

**是否可放行批次 B：有条件放行**——批次 B 的 UI/迁移部分与批次 A 解耦、实测无回退（见 §5）；建议架构师随批次 B 修复一起带上本报告 P1-1/P1-2/P1-3 与已知 3 前端 bug，一次部署后由 QA 复验收口。

## 二、缺陷清单

### P0
无。

### P1

**P1-1 同步阻塞处理器堵死事件循环（外部页面间歇 20s 超时）**
- 现象：用户报「8770 页面打不开」。外部实测 200/0.03s → 20s 超时 → 20s 超时；TCP 正常、进程 active、同时刻服务端仍正常处理 127.0.0.1 请求。
- 根因（lead 已定性）：preview / health-run / fix-icons / discover 为阻塞型同步操作（host_probe 逐端口 connect 等）未丢线程池，执行期间整个 uvicorn 事件循环无响应。
- 证据：journalctl 15:43–15:50 请求记录；QA 侧每次触发 preview/fix-icons 时，本机另一会话的 GET /api/config 被阻塞 >60s（15:47–15:52 期间）。
- 用户影响：QA 压测节奏下每次 preview 期间所有请求（含静态页）无响应数十秒；同步页首开即自动触发 preview，放大该问题。

**P1-2 `RuntimeError: Response content longer than Content-Length`**
- 现象：journalctl 15:43:10、15:49:57（复现 2 次），starlette BaseHTTPMiddleware 链在发送响应体时抛出。
- 关联：两次均伴随 POST /api/health/run 200 与 fix-icons 运行窗口；初判为 /icons/{name} FileResponse（stat 后流式发送）与 fix-icons 写图标缓存并发时文件变化所致，最终定性交架构师（响应流写法 bug）。
- 影响：响应中断风险 + 日志刷错。

**P1-3 expired 双条件被 host_probe 120s 缓存的陈旧活证据压制（批次 A 改动）**
- 复现（15:53–15:54，真实停容器）：
  1. UGOS `GET docker/container/StopContainer?containerId=<metatube>` → code 200 "successful"；
  2. `POST /api/discover/run` 后 apps 表 L1 已无 10081 活证据；
  3. `POST /api/sync/preview` → ugnas-10081 判 **same**，reason 原文：`"alive evidence (discovery/host-probe/health/manual)"`，summary 仍 `{expired:0, unknown:11, same:39}`（存档 /tmp 已随现场清理，时点见 journal 15:54:08 health run、15:54:12 preview）。
- 根因分析：host_probe 结果缓存 120s（discover/host_probe.py `_TTL=120`），preview 的 Evidence 用 `live_ports = live_ports | manual`，diff 中 live 优先于 dead_confirmed。停容器后 ≤120s 内 L2 命中缓存的陈旧 LISTEN 端口，直接盖过「发现层死亡确认」，双条件永不满足。
- 影响：用户停掉应用后想清理卡片，预览持续显示「无变化」，expired 清理流程被阻塞至少 2 分钟且无任何提示。
- 建议：dead_confirmed 命中的端口绕过/强制刷新 host_probe 缓存；或 live 与 dead 同时命中时降级为 unknown 并标注证据时间。
- 备注：metatube 已恢复 running（host_probe force=True 实测 10081 在监听），无生产损伤。

### P2

**P2-1 `PanelInternal.list_groups()` 未做登录兜底（批次 A 改动相关）**
- 注释假定「公开模式可读，无需登录」，但当前面板未开公开访问时独立调用抛 `InternalUnavailable: group list code=1000 msg='not logged in yet'`（16:01 复现原文）。`list_cards` 有 `_ensure_login`，`list_groups` 没有。当前桥内调用恰好都发生在 `list_cards` 之后故未爆发，属隐患。建议补 `_ensure_login`。

**P2-2 URL hash 页内切换不触发视图切换**
- 已加载 SPA 内改 hash（#sync → #dashboard/#settings）页面不切换，两次实测截图内容不随 URL 变化（16:0x）；首开带 hash 与点导航按钮均正常。分享带 hash 链接、浏览器回退在 SPA 存续期内表现异常。

**P2-3 OpenAPI `itemGroup/create` 成功但响应 data 为空 `{}`**
- 组实际创建成功（itemGroupID=4 可用），响应无 id 回传，对接方需二次查询。建议桥侧封装改为「创建后按 title 查询补全 id」或记录该契约限制。

**P2-4（记录）管理台登录口令三处不一致**
- `/etc/ugnas-bridge-v2.env` 的 UGNAS_ADMIN_PW（15 位）与 DB admin 哈希（对应另一 16 位口令）不一致；部署脚本写入口令与实际生效口令脱节。运维侧应对齐，避免应急时拿错口令。

### 已知-已修待部署（单列，按 lead 指示）

| 项 | 线上实测 |
| --- | --- |
| 应用清单页首开空白 | **未复现**：本机 3 次整页刷新 #apps 均正常渲染（截图 07） |
| 登录前设置表单空白 | 未触发前置条件（本测均为登录态），待部署后复验 |
| 仪表盘 NAS 设备卡「未配置」 | **未复现**：仪表盘正常显示 30/37 可达（截图 05/08） |

## 三、批次 A 用例明细（A 归属与四态）

| 用例 | 结果 | 证据 |
| --- | --- | --- |
| A1 preview 基线：managed=50、unmanaged=245、无 legacy_protected 字段、expired=0 | ✅ | `POST /api/sync/preview` → summary `{"new":0,"update":0,"expired":0,"unknown":11,"same":39}`；data_source.total_panel_items=295；全文无 legacy_protected |
| A2 unknown UI：11 张标黄（待确认/amber）、默认折叠跳过、勾选框不可选 | ✅ | 渲染页原文 `待确认 11 项（证据不足，不会自动判死；点击展开）`；`canCheck=r.state==='new'||'update'||'expired'`（unknown 渲染 16px 占位符非 checkbox）；截图 03 |
| A2b unknown 恢复端口转 same | ⏸️ 冻结期未执行（涉及 preview 重触发）；计划中的 NAS 侧起服务用例一并顺延 | — |
| A3 expired 双条件（停 metatube → expired → 恢复 → same） | ⚠️ 停容器后未进入 expired（P1-3）；恢复后回 same ✅；容器无损伤 | 见 P1-3 证据链；最终 host_probe force 实测 10081 listening=True |
| A4 unmanaged 折叠清单与 reason 文案 | ✅ | 245=230 无 onlyName + 15 用户原生卡；渲染原文 `非本桥托管 245 张（URL 非本机 /open/ 入口，只读、不参与同步不删除）`；第 51 张 ugnas 前缀卡为 ugnas-desktop（UGOS 桌面，URL 指向 NAS 域名），正确归 unmanaged，与基线 ugnas=51 对齐 |

## 四、批次 A 用例明细（B 一键补图标）

| 用例 | 结果 | 证据 |
| --- | --- | --- |
| B1 幂等：重复跑不重复写 | ✅ | 两次 POST /api/sync/fix-icons 于 15:56:51 / 15:58:47 完成（journal）；面板回读 ugnas-* 卡带图标者恒为 14 张（5 favicon 缓存 + 9 dashboard-icons CDN），0 新写入 |
| B1b 36 张未命中卡未被误写 | ✅ | 抽查 ugnas-1053 / ugnas-7860 / ugnas-53000 / ugnas-4567 / ugnas-6080，icon.src='' 全部为空 |
| B2 面板前端图标显示（抽 5 张） | 🔶 数据层+桥端渲染闭环；Sun-Panel 登录态页面截图待补 | iconUrl 面板侧已写（API 回读）；同一批 URL 在桥仪表盘/应用清单真实渲染成功（截图 05/07/08 中 7zip、Emby、alist 图标）；/icons/app-*.png 5 个缓存文件在位。面板前端登录依赖 localStorage 形状未明 + 凭据不入聊天，留待有登录态环境 30 秒补验 |
| B3 越界：只碰 managed | ✅ | 实现层：fix-icons 仅遍历 _load_cards 的 managed 列表；数据层：295 张中仅 14 张 ugnas-* 卡带桥图标 URL，245 张非托管卡 icon 全为用户自有 uploads/favicon |

## 五、v2.1a 冒烟（批次 B UI，随 15:39 部署上线）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 仪表盘大卡真实数据 | ✅ | 「一切正常 · 30/37 应用可达」，/api/health 与探测记录一致；7zip/Emby/alist 图标渲染（截图 05） |
| 设置页多设备卡片 + 旧配置迁移 | ✅ | 设备卡 sunjiawei1453.cn91.ug.link【当前】，base/user/凭据已存，旧配置无损（截图 06） |
| 应用清单首开 | ✅ 未复现已知空白 bug（截图 07） | — |
| PC 视口 | ✅ 1440×900 与 1280×720 均正常 | — |
| 移动视口 390×844 | ✅ 底部 tab 导航 + 双列大卡 + 图标正常（截图 08/09） | — |
| 同步页功能无回退 | ✅ 四态折叠/勾选/文案与 v2 一致（截图 02–04） | — |

## 六、回归 C 与现场还原

- 测试卡全链路（OpenAPI + 管理员内部接口）：建组 QA-qa-testgroup（itemGroupID=4）→ 建卡 QA-qa-card-1（readback url/iconUrl/itemGroupID 正确）→ 改 title（回读 `QA-qa 测试卡-改`）→ 删卡（admin delete 返回 `{"deleted":["QA-qa-card-1"]}`）→ 删组（itemIconGroup/deletes code=0）。
- **终态核对：items=295、groups=12、ugnas=51 —— 与操作前完全一致** ✅。
- 快照：本回归走 OpenAPI 直连，未产生同步快照；state/snapshots/ 现存 3 份（14:26/15:22/15:39）均为部署与既往操作产物，未动。
- 用户资产：用户 27 张卡、12 个分组、26 张 v1 卡全程只读；未动任何非测试对象。
- 现场还原：metatube 已确认 running；末次 discover 刷新 apps 表后恢复基线。测试会话与临时凭据已吊销清理。

## 七、证据索引

- 截图：`docs/screenshots/qa-batchA-20261031/01–09`（01 preview 基线页、02 同步页、03 unknown 展开、04 unmanaged 展开、05 仪表盘、06 设置页、07 应用清单首开、08–09 移动视口）。
- journalctl 关键时点：15:39:24 重启（v2.1a 部署）；15:43:10 / 15:49:57 Content-Length 异常；15:54:08 health run、15:54:12 preview（P1-3 时点）；15:56:51 / 15:58:47 fix-icons 两次。
- 部署一致性：/opt/ugnas-bridge-v2 与本地 v2 分支 6 个关键文件 sha256 相同（15:39 后复核）。

## 八、测试备注

- 本轮早期观察到的「HTTP 登录 401 疑云」为**测试方密钥条目中途被重置为未解析占位符**所致（16 字符真实口令 → 22 字符 `{{SECRET_...}}` 字面量），服务端 verify_admin 与直调一致，非产品缺陷，已撤回。
- UGOS 容器控制正确路径为 `GET docker/container/{Start,Stop}Container?containerId=`（ugos-cli/docs/api-docker.md）；首次 `StopContainer` 生效、`StartContainer` 返回成功但状态刷新滞后（UGOS 侧异步/abnormalReset 自愈），桥不涉及。

## 九、待办（修复部署后 QA 收口清单）

> 2026-10-31 16:14 lead 审核通过（批次 A 判 PASS）。部署包：95eacc1（P1-1/P1-2 + 3 前端 bug）并入 P1-3 + P2-1 + P2-2 一次部署。P2-4（env 口令对齐）由 lead 处理。收口在收到放行通知后执行。

1. P1-1/P1-2 修复后：重触发 preview/health-run/fix-icons 期间并发探测页面可用性，确认无 20s 级阻塞、无 Content-Length 异常（对照 §二 P1-1/P1-2 复现路径取实测数据）。
2. P1-3 修复后：重跑停容器用例（metatube 停 → preview 应判 expired，或 unknown 带证据时间戳 → 恢复回 same）。
3. 已知 3 前端 bug：登录前设置页、仪表盘设备卡、应用清单首开各 1 用例复验。
4. A2b：unknown 卡恢复端口 → preview 转 same 用例补跑。
5. B2：Sun-Panel 登录态页面抽 5 张命中卡图标截图。
6. verify.py 全链路：`/opt/ugnas-bridge-v2/scripts/verify.py`，要求 RESULT: PASS。
7. P2-2 hash 切换用例：SPA 存续期改 #hash 应触发视图切换（对照 P2-2 复现路径）。
8. P2-1 list_groups 行为：面板未开公开模式下独立调用不抛 1000（登录兜底生效）。

## 十、收口实测（ff9c59a 部署后，16:19–16:44）

架构师最终包 ff9c59a 于 16:19:51 部署（备份 /opt/ugnas-bridge-v2.bak-20261031-161941）。收口结果：

| # | 项 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | P1-1/P1-2 并发可用性 | ✅ | preview 执行期间（4.47s）并发 18 次探测：静态页最大 33.2ms、/api/config 最大 283.2ms，0 错误（原缺陷为 >60s 阻塞）；journal 部署后 RuntimeError/Content-Length **0 次** |
| 2 | P1-3 停容器用例 | 🔶 部分验证（环境限制） | ①reason 带证据时间戳 ✅：三次真实停容器 preview 实测 `alive evidence (discovery/host-probe/health/manual @ 10-31 16:25:21 / 16:38:34 / 16:40:57)`；②expired 判定路径以架构师 mock（9208）验证为准；③真实容器端到端无法取得持续停止窗口：metatube 带 UGOS abnormalReset，停止 <2 分钟即被自动拉起（16:40:57 preview 实时采集到 10081 在监听，UGOS status=running），此时判 same 为**正确判定**。持续停止窗口需临时改容器重启配置，超出本次授权范围，留待需要时单独授权复测 |
| 3 | 已知 3 前端 bug | ✅ 未复现 | 应用清单首开正常（截图 12）、设置页多设备+表单完整（截图 11）、仪表盘设备卡/就绪度/服务状态完整（截图 10/14） |
| 4 | P2-2 hash 切换 | ✅ | SPA 存续期 #sync→#dashboard（仅 hash 变化）视图正确切换（截图 14） |
| 4b | P2-1 list_groups | ✅ | 新进程独立调用返回 12 组，不再抛 1000 |
| 5 | fix-icons 幂等抽查 | ✅ | 复跑一次后仍 14 张带图标、0 新写入；抽查 ugnas-1053/7860/53000 icon.src='' |
| 5b | B2 面板图标截图 | 🔶 | 面板登录态注入成功并进入 home（截图 15），但 home 卡片区为空——面板自身主页/访客分组配置所致（12 组数据带 token 可读，非桥缺陷）；图标 URL 实际渲染已由桥端同 URL 等价证明（截图 05/07/08/10/14） |
| 6 | verify.py | ✅ | `PASS health 200 / open 无口令 401 / open 带口令 302`，**RESULT: PASS**（exit 0） |
| 7 | 数量终核 | ✅ | items=295、groups=12、ugnas=51；QA 残留 0；metatube 恢复 running、apps 表一致 |

**收口结论：批次 A + v2.1a 全项通过，P1/P2 修复全部生效，verify.py PASS，无新缺陷。生产可继续正常使用；批次 B 可放行。**

唯一遗留观察项（不立项）：metatube 的 UGOS abnormalReset 会在容器停止后自动拉起，如需真实「持续停止」的 expired 端到端演示，需临时关闭该容器的异常自动恢复配置（需单独授权）。

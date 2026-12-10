# 31 · 绿联通道协议调研：WebDAV/TCP 透传与四类应用分类设计

> 版本：v1（2026-10-31）· 产出：pm（实测派单）
> 目标：实测验证 `*.ugdocker.link` 公网通道能否承载非网页类应用，产出产品四类应用（网页/纯TCP/VNC/RDP）分类设计。
> 方法声明：全部结论来自本机实测原始输出（2026-10-31 15:11–15:24），不是资料推断。环境：dsh-bot-changting（tailscale userspace 模式，流量经 `127.0.0.1:1055` SOCKS5 到 NAS `100.111.245.21`）；免登录跳转走本机 v1 poc 桥 `127.0.0.1:8770/open/<port>`（该桥 OPEN_KEY 未设，可直接取票）。

---

## 0 · TL;DR 结论（先看这个）

| 应用类型 | 经 `app-<port>-xxx.ugdocker.link` 直连 | 免登录现状 | v2 产品形态 |
|---|---|---|---|
| **网页类（HTTP/HTTPS，含 WebDAV）** | ✅ 完全可透传（已实测 PROPFIND 到达应用） | ✅ 绿联层免登录；应用自身 Basic 认证仍弹窗（两层并存） | 直连卡 + 「直达」按钮（现状即是） |
| **WebSocket** | ✅ **边缘放行 101 握手**（Emby 实测） | 同网页类 | 归入网页类，无需单独处理 |
| **纯 TCP（SSH/SMB/数据库）** | ❌ 不可行（结构性：443 上只有 HTTP/WS；且本 NAS 22/445/5900/3389 内网均未开放） | ❌ 无浏览器会话概念，绿联也无 TCP 通道 | **仅登记展示**：卡片标记「需内网/VPN 访问」，v2.2 再评估网关 |
| **VNC** | ❌ 裸 VNC 协议不可直连 | UGOS 原生走自家网关（面板域 wss 已实证可用） | 同 TCP 类；或建议用户改用 UGOS 原生远程 |
| **RDP** | ❌ 裸 RDP 协议不可直连 | 同上（向日葵嵌入线索） | 同 TCP 类 |
| **WebDAV 桌面客户端**（RaiDrive/Cyberduck 直挂域名） | ⚠️ **实测不通**：无浏览器跳转拿不到票，边缘一律 302 跳登录页 | — | 卡片附提示「客户端直挂需内网地址」 |

一句话：**绿联 ugdocker.link 通道 = 「HTTPS(+WS) 反向代理 + 一次性票换会话 cookie」**。它天然承载网页类和 WS 类，天然不承载裸 TCP/VNC/RDP；WebDAV 网页浏览器可用、桌面客户端不可用。

---

## 1 · 环境与方法

| 项 | 值 |
|---|---|
| NAS | DH4300PLUS，UGOS 1.21.0.0190，内网 100.111.245.21 (tailscale) / 192.168.5.10 |
| 公网通道 | `https://app-<port>-sunjiawei1453.cn91.ugdocker.link/`（绿联 HTTPS 反代） |
| 免登录跳转 | 桥 `GET /open/<port>` → UGOS `dockerToken` → 302 → `https://app-<port>-.../api/ugreen/auth?token=<一次性票>` → 页面 JS 写 `ugreen-proxy-token` cookie |
| 测试工具 | tailscale SOCKS5 (127.0.0.1:1055) + curl + python socket（自写 SOCKS5 握手） |

**方法踩坑记录**（避免后人复现时误判）：本机 tailscale 为 userspace 模式，无 `tailscale0` 网卡；`bash /dev/tcp` 与普通 curl 的 100.x 流量走 eth0 默认网关被上游代答，**所有端口都假报 OPEN**。必须经 `--socks5-hostname 127.0.0.1:1055` 或 Python SOCKS5 才是真实探测。

---

## 2 · 实测 A：端口与协议盘点

经 SOCKS5 对 NAS 内网逐端口探测（bash /dev/tcp 结果作废）：

| 端口 | 结果 | 身份 |
|---|---|---|
| 80 | 307 → `:9999` | UGOS 入口跳转 |
| **5005** | **401 `Www-Authenticate: Basic realm="Restricted"`** | **WebDAV 服务（HTTP）** |
| **5006** | https 401 同上 | WebDAV TLS 侧 |
| 5244 | 200 | OpenList（容器） |
| 9090 | 200 `{"hello":"mihomo"}` | clash/mihomo 控制器 |
| 8080 | 200 | sub2api/peach |
| 8097 | 200 | **Emby** |
| 22 / 2222 / 445 / 5900 / 5901 / 3389 / 6080 / 6082 | **连接拒绝（reply code 1）或超时** | SSH/SMB/VNC/RDP/noVNC 均未在本 NAS 开放 |

> 结论：本 NAS 上**没有裸 TCP/VNC/RDP 服务在跑**（UGOS 的远程桌面是产品功能不是本机端口）。「TCP 类不能直连域名」的测试只能从协议结构 + 实际抓错两方面给证据（见 §4）。

容器清单（来自发现日志 `discover_hybrid_20261030_203315.json`，30 容器）：openlist(5244)、clash(9090)、Emby(8097)、sub2api/peach(8080,8900)、owjdxb-app-1(**2080,2443,9118,16880** ← 绿联中转设备容器)、sun-panel(13002)、vaultwarden(8484) 等。

---

## 3 · 实测 B：WebDAV 经公网域名透传 + 免登录两层认证

**用例（用户点名）**：`https://app-5005-sunjiawei1453.cn91.ugdocker.link/` 发 PROPFIND。

### B1 无 cookie（裸 PROPFIND）

```
HTTP/1.1 302 Found
Location: http://sunjiawei1453.cn91.ug.link/desktop/#/login/account
```
→ 绿联边缘直接拦截，302 到面板登录页。**请求没有到达 WebDAV 应用。**

### B2 带 `ugreen-proxy-token` cookie + 无 Basic

```
HTTP/1.1 401 Unauthorized
Www-Authenticate: Basic realm="Restricted"
Not authorized
```
→ **流量已透传到 WebDAV 应用本身**（401 是应用发出的，不是边缘）。绿联层免登录放行成功。

### B3 带 cookie + 错误/空 Basic（`Basic Og==`）

```
HTTP/1.1 401 Unauthorized
Www-Authenticate: Basic realm="Restricted"
```
→ 应用层 Basic 认证独立生效。

### B4 带 cookie + NAS 管理员凭据（dhadmin+密码）

```
HTTP/1.1 401 Unauthorized
```
→ **5005 的 WebDAV 账号不是 NAS 管理员账号**（该端口是独立部署的 WebDAV 应用，自有账号体系；内网直连同样 401 复证）。

### §3 结论（免登录兼容性）

1. **WebDAV（HTTP 协议）经绿联域名完全可透传** —— 浏览器路径可用。
2. 绿联 proxy cookie 与应用 Basic 认证**互不冲突、两层并存**：cookie 过绿联边缘，Basic 过应用。用户经域名在浏览器打开 WebDAV 时，**仍会弹一次 NAS/应用的 Basic 认证框**（账号是 WebDAV 应用的，不是绿联的）。「免登录」只免绿联那层。
3. 产品含义：WebDAV 卡 = 网页类直连卡，但建议在卡片描述里标注「首次访问需输入应用账号」。

---

## 4 · 实测 C：非浏览器 WebDAV 客户端（追加项，实测断链）

模拟 RaiDrive/Cyberduck 类客户端：不经过 `/open` 跳转流程，直接对域名发请求。

| 场景 | 实际返回 |
|---|---|
| 无 cookie PROPFIND | `302 → http://sunjiawei1453.cn91.ug.link/desktop/#/login/account` |
| 伪造随机 UUID cookie | `302` 同上 |
| 错误 cookie 名（`token=abc123`） | `302` 同上 |

**结论实锤**：绿联边缘对无票/坏票一律 302 跳网页登录页。票的获取方式是「浏览器打开 `/api/ugreen/auth?token=...` 页面 → 页面内 JS 写 cookie」（见 §6），**非浏览器客户端拿不到新票 → 直接断**。WebDAV 桌面客户端挂公网域名这条路在绿联通道上不通，只能挂内网地址（Tailscale/局域网）。

---

## 5 · 实测 D：纯 TCP 经域名（SSH/SMB/VNC/RDP 证据）

### D1 内网侧事实

Python SOCKS5 直连抓 banner（SSH/SMB/VNC/RDP 都需要服务器先发包或拒绝连接）：

```
100.111.245.21:22   -> FAIL connect refused (reply code 1)
100.111.245.21:2222 -> FAIL connect refused (reply code 1)
100.111.245.21:445  -> FAIL timed out
100.111.245.21:5900 -> FAIL connect refused (reply code 1)
100.111.245.21:3389 -> FAIL connect refused (reply code 1)
100.111.245.21:6080/6082 -> FAIL connect refused (noVNC 未部署)
```
→ 本 NAS 当前没有可用的裸 TCP/VNC/RDP 服务可测（也无服务可挂）。

### D2 公网域名侧结构性证据

公网通道在 TCP 443 上只提供 **HTTPS 反向代理**。实测任一 `app-<port>` 域：
- 纯 HTTP 请求（无票）→ 302 跳登录（边缘拦截）；
- 无任何「非 HTTP 协议」端口暴露，`app-<port>` 域只解析到反代。

**结构性结论**：HTTPS 反代做协议终结，裸 TCP 字节流（SSH/SMB/VNC/RDP 二进制握手）与 HTTP 语义冲突，**不可能透传**。这与「端口未开放」无关，是通道架构决定的。节点小宝区分「网页/TCP/VNC/RDP」四类，正是因为 TCP 类需要它自己的 TCP 隧道组件（客户端装 agent），不是靠 HTTPS 域名。

### D3 免登录形态（追加项结论）

纯 TCP 类没有浏览器会话概念：
- 绿联侧：无 TCP 通道、无 API 可给第三方客户端签票 → **免登录不存在**；
- 我们产品侧能做的只有：①登记展示 + 提示「需 Tailscale/局域网访问」；②v2.2 若做网关，则由我们桥自己当 TCP→WS 网关（凭据在桥侧注入），那是另一套方案。

---

## 6 · 实测 E：WebSocket 透传（追加项，v2.2 网关的钥匙）

**选 Emby(8097) 做实证**：Emby 有标准 `/embywebsocket` WS 端点，可做「upgrade vs 普通 GET」对照。

### E1 带 proxy cookie + Upgrade: websocket → `/embywebsocket`

```
HTTP/1.1 101 Switching Protocols
Connection: upgrade
Upgrade: websocket
Sec-WebSocket-Accept: vByt3zxoSxebF3a4cJNx9L45V0Y=
```
→ **101 完整握手成功，Sec-WebSocket-Accept 计算正确。绿联反代边缘放行 WebSocket 升级。**

### E2 对照：同域同路径普通 GET（无 Upgrade）

```
HTTP/1.1 404 Not Found
Connection: keep-alive
```
→ 同路径非升级请求 404（Emby 后端语义），证明 E1 的 101 来自真实后端而非边缘伪造。

### E3 无 cookie + Upgrade（5244/9090/8080 三域）

全部 `302 → 登录页` —— 边缘先鉴权再转发，WS 也不例外（cookie 前置必要）。

### §6 结论

**同一条官方域名（`app-<port>.ugdocker.link`）上，HTTPS + WebSocket 双能力可用**。这意味着：
- v2.2 若做 VNC/RDP 网关，**可以在绿联官方通道内实现**（桥挂一个 WS 网关端口 → noVNC/Guacamole 前端网页化），不违反「只走绿联官方通道」约束；
- UGOS 自己的容器终端就是这么做的（见 §7）。

---

## 7 · 实测 F：凭证机制与长效性（追加项）

### F1 auth 票（dockerToken 换来的 `?token=`）——**一次性**

```
同端口连续两次 /open → 两次 token 不同（每次签发新票）
auth?token=T 第1次使用：返回含 cookie 的 JS 页 ✅
auth?token=T 第2次使用：页面无 cookie JS ❌
auth?token=T 第3次使用：HTTP 400 ❌
```

### F2 `ugreen-proxy-token` cookie ——**会话级 + 服务端可复用**

实测 auth 页面响应体内（非 Set-Cookie 头）：

```js
document.cookie = 'ugreen-proxy-token=<uuid>; Path=/;
  Domain=app-5244-sunjiawei1453.cn91.ugdocker.link; Secure; SameSite=None'
```

- **无 `Max-Age` / `Expires` → 浏览器会话 cookie**（关浏览器即失效）——给 CEO 的数据点；
- 服务端 token **可复用**：同一 cookie 连用 3 次均 200，非一次性；
- **Domain 按 per-port 域绑定**（`app-<port>-...`），跨端口不共享 → 每个应用卡都要各自走一次跳转；
- cookie 由 JS 写入且页面带「Compatibility issues detected with your browser」检测（防隐身模式/异常浏览器）→ 进一步证明**非浏览器环境无法拿到票**。

### F3 UGOS API token —— 有 refresh 续期，无公开长效 api-key

- `PUT /v1/verify/refresh?token=` 存在且桥在用（`client.py ensure(max_age=1500)`，25 分钟保守续期）；错误码 1024=过期需重登；
- 全文档与 API 面未见长效 token / api-key / 设备凭证签发接口。**绿联通道没有官方「长效凭证」给第三方客户端用**——dockerToken 是按次签发的一次性票（F1），proxy cookie 是会话级（F2）。
- 产品含义：我们桥保持「每次卡片点击都现场调 dockerToken 换新票」的现状即是正确姿势，不存在也不需要缓存票。

---

## 8 · UGOS 原生远程服务（RDP/VNC）实现方式调研

| 证据 | 内容 |
|---|---|
| 13 号文档实测（既有） | UGOS 容器终端 = `wss://<面板域>/docker/container/Ws?...&token=`，**wss 实测通过** → UGOS 自家「远程功能」就是 WS 网关模式（浏览器内嵌终端/桌面，不是客户端转发） |
| desktop 域 CSP（本次实测，无登录可拉） | `frame-src ... embed.sdwan.oray.com ... *.ugdocker.link ...`；`onlyoffice.github.io`。**oray=贝锐/向日葵**：UGOS 远程桌面层有向日葵 SDWAN 嵌入痕迹 |
| 容器 owjdxb-app-1 | 绿联中转设备容器（2080/2443/9118/16880，2443 像网关 TLS 口），与用户截图「中转设备 ugreen-owjdxb」对应 |
| 用户截图 | UGOS「编辑服务」对话框：服务类型=网页/RDP/VNC/远程唤醒、中转设备下拉 |

**结论**：UGOS 原生 RDP/VNC = 服务端网关 + 浏览器/客户端接入的网关模式（noVNC/Guacamole 类或向日葵嵌入），**不是把 RDP/VNC 端口暴露到公网域名**。用户点 UGOS 里的 RDP/VNC 服务时在其面板内认证并经网关进桌面；我们桥的 `/open` 跳转 cookie 只作用于 `app-<port>` 容器反代域，**喂不进 UGOS 面板网关**（两套域、两套鉴权）。

---

## 9 · 四类应用可行性矩阵（产品主表）

| 类型 | 协议 | 经绿联域名直连 | 免登录 | 浏览器可用 | 桌面客户端可用 | v2 建议 |
|---|---|---|---|---|---|---|
| **网页 Web** | HTTP/HTTPS | ✅ 实测透传 | ✅ 跳转 cookie | ✅ | ✅（浏览器语义） | 直连卡+直达按钮 |
| **WebSocket 应用** | HTTP+Upgrade | ✅ 实测 101 | ✅ | ✅ | ✅ | **归入网页类**（同卡处理） |
| **WebDAV（网页用法）** | HTTP+Basic | ✅ 实测透传 | ⚠️ 绿联层免登录，应用层仍弹 Basic | ✅ | ⚠️ 文件管理器类可 | 网页类卡 + 备注「首次需输应用账号」 |
| **WebDAV（客户端直挂）** | 同上 | ❌ 无票 302 断（实测） | ❌ | — | ❌ | 卡片提示「客户端直挂请用内网地址」 |
| **纯 TCP（SSH/SMB/DB）** | 非 HTTP | ❌ 结构性不可（实测+架构） | ❌ 无会话概念 | ❌ | ❌ | **登记展示卡**：仅同步名称/图标到 Sun-Panel，附「需 Tailscale/内网」提示；v2.2 评估自建 TCP-over-WS 网关 |
| **VNC** | RFB | ❌ 同上 | UGOS 原生网关内认证 | UGOS 内 ✅ | — | 同 TCP 类；引导用 UGOS 原生远程 |
| **RDP** | MS-RDP | ❌ 同上 | 同上（向日葵嵌入痕迹） | UGOS 内 ✅ | — | 同上 |

---

## 10 · 产品设计建议

### 10.1 同步页分类标签（四类）

```
类型标签   数据类型枚举          探测行为                    Sun-Panel 卡片
网页 web   type=web (默认)      HTTP 200 探活+健康点         正常同步 URL=公网域名
网页(WS)   type=web, ws=true    同上（无需特判，已实测透传）  同上
TCP       type=tcp             仅端口登记，不做公网探活      URL=内网地址(sun-panel 原样)，卡片角标「内网」
VNC       type=vnc             同上                         同上 + 提示文案「用 UGOS 原生远程进入」
RDP       type=rdp             同上                         同上
```

### 10.2 「编辑服务」表单设计（对标 UGOS 截图字段）

| UGOS 字段 | 我们对应 | 差异设计 |
|---|---|---|
| 服务类型（网页/RDP/VNC/远程唤醒） | 类型选择（网页/TCP/VNC/RDP，暂不做远程唤醒） | 类型=网页 时才出现「免登录直达」开关；TCP/VNC/RDP 显示「登记模式」说明条 |
| 中转设备 | 固定显示当前 NAS（device_id 预留多设备） | 不可选，展示为只读设备卡 |
| 服务地址 | TCP/VNC/RDP 填 `host:port`（内网语义）；网页填 URL 或端口 | 网页类自动生成 `app-<port>` 域名预览 |
| 名称/图标 | 同现设计（自动匹配 + 候选） | 不变 |
| （UGOS 无） | 访问方式提示 | TCP/VNC/RDP 卡固定显示「🛡 需 Tailscale / 局域网 · 公网域名不可达」 |

### 10.3 TCP/VNC/RDP 在本产品的建议形态（v2.x 路线）

1. **v2.1（现在）**：仅登记展示。发现引擎识别到非 HTTP 端口时自动分类 `tcp`，同步到 Sun-Panel 时 URL 用内网地址，卡片带「内网」角标；管理台该卡不提供「直达」按钮，改为「复制内网地址」。
2. **v2.2（评估项）**：自建网关。桥新增 WS 网关端口（经绿联域名 `app-<gwport>` 暴露，本次实测 WS 透传可行）：网页端内嵌 noVNC（VNC）/Apache Guacamole（RDP+VNC+SSH 一站式），凭据由桥侧注入，复用 `/open` 免登录跳转。成本中等，收益是把 TCP/VNC/RDP 三类全部变成「网页类」体验。
3. **不建议**：任何形式的裸端口暴露或第三方穿透（违反「只走绿联官方通道」硬约束）。

### 10.4 给 CEO 的两个数据点

- `ugreen-proxy-token` cookie **无 Max-Age/Expires**（JS `document.cookie` 写入）→ **浏览器会话 cookie**，关浏览器即失效；服务端票可复用但绑 per-port 域。
- dockerToken 跳转票**一次性**（用一次即 400），每次点卡都现场签发——安全模型是「短票换会话」，与我们桥每次现场换票的现状吻合。

---

## 11 · 原始输出存档

关键原始输出摘录已内嵌上文 §2–§7；完整脚本与输出：
- `/tmp/socks_probe.py`（端口 banner 抓取）
- `/tmp/webdav_test.sh`（WebDAV T1–T3）
- `/tmp/ws_probe.py`、`/tmp/ws_probe2.py`（WS C1–C6）
- 容器清单：`docs/../logs/discover_hybrid_20261030_203315.json`（既有）
- 测试均未触碰用户面板卡片；未创建 qa-probe- 测试卡（本次全部走 CLI/curl，无面板写入）。

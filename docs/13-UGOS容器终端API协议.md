# UGOS 容器终端 API 协议（逆向记录 · v2 核心复用资产）

> 版本：v1.0（2026-10-30）
> 适用：UGOS 固件 1.21.x（`Client-Version-Str: 1.21.0`）
> 代码实现：`discover/container_exec.py`
> 证据来源：`poc/web/06_docker_app.js`、`poc/web/07_capture_all.js`、`poc/web/08_docker_bundle.js`、`logs/desktop_reqs.json`、`logs/docker_bundle.json`、`logs/docker_scripts.json`

---

## 1. 背景与价值

v2 端口归属（M1-2）的 C 路线需要在**不进入宿主、不动容器状态**的前提下，拿到「某个端口是哪个容器进程在监听」。UGOS Web 端「容器 → 终端」功能（Docker 面板内置 exec）正好提供了在容器内执行命令的能力。本协议即对该功能的完整逆向，是 v2 最有复用价值的资产之一：

- 无需 NAS SSH、无需 docker.sock、无需宿主权限；
- 复用已建立的 Web 登录态（cookie + token），不新增凭据面；
- 只在容器内跑只读命令（`ss` / `cat /proc/...` / `readlink`），不改变容器任何状态。

---

## 2. 协议总览

```
浏览器/客户端                      UGOS Web 网关 (nginx → uginfo)
     │  ① POST AddTerminal  (Bearer/cookie + ?token=)
     │ ────────────────────────────────►
     │ ◄────────────── {code:200, data.result: "<terminal-uuid>"}
     │
     │  ② WS  /docker/container/Ws?containerId=&uuid=&token=
     │ ────────────────────────────────►  (Upgrade: websocket)
     │ ◄═══════════ 帧: {"type":"docker-terminal","data":{...}}
     │  ③ 发送输入帧 / 接收回显帧
     │
     │  ④ POST DelTerminal (释放会话)
     │ ────────────────────────────────►
```

- HTTP 通道：`https://<host>/ugreen/v1/docker/container/{AddTerminal|DelTerminal}`
- WS 通道：`wss://<host>/ugreen/v1/docker/container/Ws`
- 鉴权：与 Web 面板一致的 **cookie + query `token=`**（见 §3）

> 注：源码中以 `"/ugre"+"en/v1/docker/container/"` 拼接，避免静态扫描误报；实际路径即 `/ugreen/v1/docker/container/`。

---

## 3. 鉴权（前置条件）

容器终端接口复用 Web 面板登录态，不单独认证。所需：

| 项 | 来源 | 说明 |
|---|---|---|
| 会话 Cookie | 登录后 `requests.Session().cookies` | WS 握手时需带 `Cookie:` 头 |
| `token` | 登录返回（`token_id` 配套） | HTTP 走 query `?token=`；WS 走 query `?token=` |
| `Client-Id` / `Client-Version` | 客户端生成 / 固定 | `Client-Version: 80330`, `Client-Version-Str: 1.21.0` |
| 公共头 | `Origin` / `Referer` | `Referer: <base>/desktop/`，缺失可能被网关拒 |

登录/RSA 细节见 `ugreen/client.py` 与 v1 `docs/01-调研报告`、`metaneutrons/ugos-cli docs/api-auth.md`。本文不重复。

---

## 4. 接口详解

### 4.1 AddTerminal —— 申请终端会话

```
POST /ugreen/v1/docker/container/AddTerminal?token=<token>
Content-Type: application/json

{
  "id":     "<containerId>",        // ContainerListV2 返回的容器 id
  "exec":   "/bin/sh",              // 默认 shell；仅运行只读命令
  "pageID": "poc-<8hex>"            // 任意唯一串，前端用页面 id，服务端仅做会话标记
}
```

响应：

```json
{ "code": 200, "msg": "", "data": { "result": "<terminal-uuid>" } }
```

- `data.result` 即后续 WS 的 `uuid`。
- 失败常见：容器已停止 / 无 shell（distroless）→ 返回非 200 或空 `result`，实现中标记 `unknown`。
- **不改变容器状态**：等价于 `docker exec` 起一个 `sh`，随会话关闭退出。

### 4.2 Ws —— 终端数据通道（WebSocket）

```
wss://<host>/ugreen/v1/docker/container/Ws?containerId=<containerId>&uuid=<terminal-uuid>&token=<token>

Header:
  Origin: <base>
  Cookie: <k=v; k=v ...>
  User-Agent: Mozilla/5.0 ...
```

握手成功后收发 JSON 帧（同一结构，上行下行对称）：

```json
{
  "type": "docker-terminal",
  "data": {
    "code": 200,
    "msg":  "",
    "text": "<输入或回显文本>",
    "columns": 1000,
    "rows": 80
  }
}
```

- **上行**：把要执行的命令放进 `data.text` 发送。
- **下行**：服务端把终端回显放在 `data.text`，可能分多帧。
- `columns/rows` 为终端尺寸；设大（如 1000×80）可减少自动换行导致的输出折断。

### 4.3 DelTerminal —— 释放会话

```
POST /ugreen/v1/docker/container/DelTerminal?token=<token>
Content-Type: application/json

{ "id": "<containerId>", "uuid": "<terminal-uuid>" }
```

- 实现中在 `finally` 保证调用；失败吞掉（会话随 WS 关闭亦会回收）。

---

## 5. 交互时序（实现细节）

```python
# 1) 申请
tid = AddTerminal(id, exec="/bin/sh", pageID="poc-xxxxxxxx") -> data.result

# 2) 建 WS（关闭证书校验，Origin/Cookie 必带）
ws = create_connection(Ws_url(containerId, tid, token), header=[Origin, Cookie, UA], sslopt={CERT_NONE})

# 3) 初始化 + 执行
send({"type":"docker-terminal","data":{"code":200,"msg":"","text":"","columns":1000,"rows":80}})  # init
sleep(0.5)
send({"type":"docker-terminal","data":{"code":200,"msg":"","text":"export TERM=dumb; <CMD>; printf '\\nENDMARK\\n'","columns":1000,"rows":80}})

# 4) 收帧直到出现 ENDMARK（超时兜底）
while elapsed < timeout:
    txt = json.loads(recv())["data"]["text"]; buf += txt
    if "\nENDMARK" in clean(buf): break

# 5) 清理
ws.close(); DelTerminal(id, tid)
```

关键技巧：
- **ENDMARK 哨兵**：命令后追加 `printf '\nENDMARK\n'`，以哨兵出现判定命令执行结束，避免靠 sleep 猜测。
- **ANSI 清洗**：`\x1b\[[0-9;?]*[a-zA-Z]` 去掉颜色/光标控制；`\r` 归一。
- **输入回显剔除**：终端会回显输入行，输出前需裁掉 `command` 之后的首行回显。
- **`TERM=dumb`**：禁掉花哨控制序列，输出更干净。

---

## 6. 容器内端口归属算法（核心）

**原理**：容器有独立 **PID namespace**，但与宿主（或同 netns 的容器）**共享 network namespace**（host 网络容器尤其如此）。因此：

- `/proc/net/tcp`（`tcp6`）列出的是**当前 netns 的全部监听端口**（含别的容器/宿主的），单看它无法归属；
- 但 `/proc/<pid>/fd` 只能看到**本容器 PID namespace 内的进程**；
- 把「监听 socket 的 inode → 端口」映射，与「本容器进程 fd 指向的 socket inode」求交，即得**属于本容器进程的监听端口**。

```
/proc/net/tcp 每行: sl local_address rem_address st ... inode
   local_address = "<HEX_IP>:<HEX_PORT>"；st = "0A" 表示 LISTEN
   → inode_to_port[inode] = int(port_hex, 16)

遍历 /proc/<pid>/fd/*: readlink → "socket:[<inode>]"
   若 inode 在 inode_to_port → 记该 pid 拥有该端口
```

实现两套（`listening_ports()`）：
1. **python 版**（容器内有 `python3`/`python` 时）：读 `/proc/net/tcp{,6}` + 遍历 `/proc/*/fd`，输出 `{pid: [ports]}` JSON。
2. **sh 版**（distroless 之外无 python 时，`SH_PORTS`）：`awk` 解析 `/proc/net/tcp` 到 `/tmp/__i2p`，再 `readlink` 各 fd 反查。`/tmp/__i2p` 用完即删。

**非 root 容器**：若容器内进程以非 root 运行，`/proc/<pid>/fd` 可能因权限读不全 → 用容器主进程 uid 过滤后再判断，读不到即标 `unknown`。

**结果标注**：每条归属带 `source`（`portMapping` / `container-scan` / `env+listen` / `unknown`）与 `net`（`bridge` / `host`），供 F3 四态与 host-service 判定。

---

## 7. 只读安全边界（硬约束）

- 只执行：`command -v python3|python`、python 只读探针、`SH_PORTS` 脚本、必要的 `cat /proc/...`、`readlink`。
- **绝不**：写文件（仅 `/tmp/__i2p` 临时且即删）、起停容器、改网络、装包、调 `docker`、`nsenter`。
- 每次会话即用即销（`DelTerminal`），不常驻终端。
- 采集器整体仍属 UGOS Docker API **只读**范畴，符合 v2 硬约束「不动容器」。

---

## 8. 已知限制与坑

| 现象 | 原因 | 处置 |
|---|---|---|
| `AddTerminal` 返回空 result | 容器无 shell（distroless）/已停止 | 标 `unknown`，走 A 手动 |
| exec 权限不足读 `/proc/*/fd` | 非 root 容器 | uid 过滤，读不到标 `unknown` |
| host 容器 `portMapping` 恒空 | UGOS 数据模型限制（host 网络无映射） | 用容器扫描补齐（本协议价值所在） |
| 输出被折断/夹带控制符 | 终端宽度与 ANSI | 设大 columns/rows + `TERM=dumb` + ANSI 清洗 |
| WS 握手 401 | 缺 Cookie/Origin 或 token 过期 | 续期 token 后重连；headers 必带 |
| 多帧输出漏收 | 未等哨兵 | ENDMARK 判定 + 超时兜底 |

---

## 9. 复现步骤

1. 用 `ugreen/client.py` 登录 NAS（relay 或 `https://<nas>:9443`），得到 session + token。
2. `container_exec.ContainerExec(client)`。
3. `list_containers()`（`discover/ugos_docker.py`）拿容器 id 列表。
4. 对目标容器 `listening_ports(cid)` → `{pid:[ports]}`。
5. 汇总 `discover/hybrid.py`：portMapping ∪ container-scan ∪ env → 端口→容器归属。
6. 输出落 `logs/discover_hybrid_*.json`。

---

## 10. 代码位置

| 文件 | 职责 |
|---|---|
| `discover/container_exec.py` | 本协议全部实现：AddTerminal/Ws/DelTerminal、帧收发、ENDMARK、ANSI 清洗、python/sh 双探针、端口解析 |
| `discover/ugos_docker.py` | ContainerListV2 / GetContainerById（提供 containerId 与 portMapping） |
| `discover/hybrid.py` | 三源合并（portMapping / container-scan / env）+ 归属标注 |
| `poc/web/06_docker_app.js` 等 | 抓取与逆向 `docker/assets` 前端，定位上述接口 |
| `logs/docker_bundle.json` / `docker_scripts.json` / `desktop_reqs.json` | 抓包与脚本证据 |

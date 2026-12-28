# QQ 多群每日零点自动打卡（NapCat Node 版）

常驻后台运行，每天 **00:00:00**（北京时间）自动执行：

1. 群原生打卡（QQ 群签到）；
2. 向所有配置的群发送消息（消息内容见 `config.json`）；
3. 向联系人发送私聊消息；
4. 向 **fufu喵** 机器人发送 `/sign`、`/update`、`/pgr`；
5. 在 **IMC.SB** 群执行 `/sign` 验证码签到。

> **2026-12-25 现状：协议端使用免注入的 NapCat Node 版。**
> QQ 9.9.36 自动下载更新后，旧的注入式 `napcat\NapCatWinBootMain.exe` 会让 QQ 在启动时崩溃
> （`QQNT.dll`，异常 `0x80000003`，QQ 进程直接退出）。现已改用 `napcat-node\`
> （**NapCat.Shell.Windows.Node v4.18.42**，自带 node.exe，不注入、不修改已安装的 QQ）。
> 启动方式：双击 `start_checkin.bat`；首次使用 Node 版时在弹出的 NapCat 窗口里用手机 QQ 扫码。
> 旧的 `napcat\` 与 SnowCat 相关脚本仅作历史备份，不要再使用。下文已按当前实际情况更新。

---

## 目录结构

```text
qqautocheck/
├─ main.py                     # 定时 + 打卡 + 发送主程序
├─ config.json                 # 群、联系人、机器人、IMC 签到配置
├─ requirements.txt            # Pillow / numpy（验证码字形识别）
├─ start_checkin.bat           # 启动 NapCat 窗口 + 前台运行 main.py
├─ scripts/
│  ├─ start_napcat.bat         # 启动 NapCat Node 版（显示二维码窗口）
│  ├─ run_napcat.bat           # 隐藏启动 NapCat（开机自启用，日志 logs\napcat.log）
│  ├─ start_all.vbs            # 开机自启：NapCat(隐藏) + main.py
│  ├─ start_checkin_hidden.vbs # 隐藏启动 main.py
│  ├─ stop_checkin.bat         # 只停止 main.py
│  ├─ stop_all.bat             # 停止 main.py + NapCat Node
│  ├─ restart_checkin.bat      # 重启 main.py
│  └─ live_log.bat             # 实时查看 logs\qqcheck.log
├─ napcat-node/                # NapCat.Shell.Windows.Node v4.18.42 自包含运行时
│  ├─ node.exe / index.js / wrapper.node ...
│  ├─ napcat/config/           # 账号配置（quick_login.txt、onebot11_61992011.json、webui.json…）
│  └─ qqdata/                  # 隔离的内置 QQ 数据目录（NAPCAT_QQ_DATA_DIR；保存登录态和 OneBot 配置）
├─ napcat/                     # 旧注入式 NapCat（QQ 9.9.36 更新后闪退，仅保留备份）
├─ tools/                      # 7-Zip 解包工具
├─ assets/
│  └─ MinecraftDefault-Regular.ttf  # Mojangles 字体（验证码模板）
├─ tests/                      # 53 项测试 + 真实验证码样本
└─ logs/                       # qqcheck.log、napcat-node-console.log、napcat.log
```

---

## 快速开始

### 第 -1 步：解压部分文件

将`napcat_node/!!LARGE_FILE_ARCHIVE.7z`中的两个文件移至`/napcat-node`下

### 第 0 步：安装 Python 依赖

```powershell
python -m pip install -r requirements.txt
```

只用于 IMC 验证码的字形识别；不装会退回 NapCat OCR，识别率较低。

### 第 1 步：双击 `start_checkin.bat`

它会：

1. 弹出一个标题为 `NapCat` 的窗口，启动 `napcat-node\` 的 Node 版协议端（不需要先启动 QQ，也不会修改 QQ）；
2. 前台运行 `python main.py`；登录完成前它每 5 秒重试连接 OneBot，连上后等待零点；
3. 日志写入 `logs\qqcheck.log`。

**首次使用 Node 版、或登录记录失效时**，NapCat 窗口会显示二维码（同时保存到
`napcat-node\qqdata\NapCat\cache\qrcode.png`），用手机 QQ 扫码登录即可；登录成功后
OneBot HTTP `127.0.0.1:3000` 才会就绪，`main.py` 会自动连上。之后一般可以快速登录。

> 关闭 `NapCat` 窗口会停止协议端，关闭 `start_checkin.bat` 的窗口会停止 `main.py`。
> 旧 `napcat\` 的注入启动器已不可用（QQ 9.9.36 更新后会导致 QQ 闪退），无需再运行 QQ 客户端。

### 连接重试

`main.py` 启动时如果连不上 OneBot，会每 5 秒重试，**一直重试到成功**，实时日志里会看到：

```log
OneBot 连接失败（第 1 次）... 5 秒后重试…
OneBot 连接成功：zyc2024（61992011），继续执行
```

运行中连接断开也会自动重试，恢复后继续，不需要手动重启。

### 发送超时 / EventChecker Failed（QQ 收到但没给回执）

NapCat 控制台出现下面这种错误，**不是脚本连不上 OneBot**：

```log
Timeout: NTEvent serviceAndMethod:NodeIKernelMsgService/sendMsg
ListenerName:NodeIKernelMsgListener/onMsgInfoListUpdate EventRet: {"result": 0, "errMsg": ""}
```

它表示 QQ 内核已经受理了 `sendMsg`（`result: 0`），但 NapCat 一直没等到
`onMsgInfoListUpdate` 的成功事件，等到 `onebot11_*.json` 里 `timeout.baseTimeout`
（10000ms）就报超时。此时发送通道往往已经卡住，后面所有消息也会超时。

- `onebot.timeout_seconds` 必须**大于** `timeout.baseTimeout`（默认 20 秒 > 10 秒），
  这样脚本才能收到 NapCat 返回的错误，而不是自己先超时；
- 发送超时、`Timeout: NTEvent ...`、`EventChecker Failed` 且 `result: 120`
  都视为“**结果未知**”（消息可能已经送达），**不会自动重试**，以免群里收到重复消息；
- `result: 110`（已被移出该群）等明确失败也不会白白重试；
- `EventChecker Failed` 且 `result: 0`（QQ 回执超时）和 `Timeout: NTEvent` 一样计入连续失败；
  连续 3 次后判定发送通道卡死，本轮剩余消息、打卡和 IMC 签到直接记为失败并结束，不再一个一个等超时。

遇到这种情况请**重启 NapCat**：运行 `scripts\stop_all.bat`（或关闭 NapCat 窗口）后重新双击 `start_checkin.bat`。
重启后可执行 `python main.py --continue` 只补做断点里未成功的步骤，之前已成功的消息不会重发。
`python main.py --now` 是整轮重新执行，会让已经成功的群再收到一次，逐条重试前请留意。

### `result: 1006514`「网络连接异常!」（QQ 登录态失效 / 假在线）

`EventChecker Failed ... EventRet: {"result": 1006514,"errMsg":"网络连接异常!"}` 或
`getBknFromSKey` / `Cannot read properties of undefined (reading 'length')` 表示 **QQ 会话已经失效**。
这时 NapCat 的 HTTP 端口还在、`get_status` 甚至仍返回 `online: true`（假在线），但消息发不出去；
快速登录也会提示“你的用户身份已失效，请重新登录”。**这不是脚本连不上 OneBot，重试没有意义。**

- 脚本一旦在发送/打卡中识别到 `1006514` 或会话失效查询错误，会立刻把本轮剩余所有群、联系人和 IMC
  记为失败并结束，不再对后面每个目标重试；
- 处理方式是重新扫码：运行 `scripts\stop_all.bat` 停掉旧的 NapCat，再双击 `start_checkin.bat`，
  用手机 QQ 扫控制台/`logs\qq-login-qr.png` 的新二维码；
- 恢复登录后先别急着立刻 `--now` 群发：短时间大量相同消息可能触发 QQ 风控，建议间隔一段时间再补；
- 脚本只能发现“发送时已失效”并止损，无法代替你重新扫码，也不能保证阻止 QQ 服务端让登录态失效。

### 断点续跑：`python main.py --continue`

每次完整执行（零点调度或 `--now`）都会把本轮拆成一步步（每条群消息、每个群的打卡、每条联系人/机器人消息、
IMC 签到）记录到 `logs\checkin_state.json`：

- 每一步开始时先写盘，成功后立即更新；全部成功时状态文件自动删除；
- **中途失败、被 Ctrl+C 中断或进程退出**时状态文件保留。修复问题（重新扫码登录、重启 NapCat、网络恢复等）后运行
  `python main.py --continue`，只补做 `pending` / `failed` / `uncertain` 的步骤，已完成的步骤直接跳过，不重发已成功的消息；
- `python main.py --continue --dry-run` 只列出待继续的步骤，不发送；
- 续跑必须使用与中断时相同的配置和消息文本，不一致会被拒绝并保留断点，避免发错内容；
  不同 `--config` 使用不同的状态文件（如 `--config config2.json` → `logs\checkin_state.config2.json`）；
- `--now` 始终是新一轮整轮执行；如果还留着上次的断点，旧状态会被另存为
  `logs\checkin_state.abandoned-<时间>.json`，但**不会自动续跑**，只有带 `--continue` 才续跑；
- 上次中断时正在发送、还没记录到结果的那一步，续跑会当作失败重试；**超时/回执异常等“结果未知”的步骤也可能已经送达，
  `--continue` 会重试它们，可能造成重复**。请在确认需要补发时再续跑；
- 常驻调度进程不会自动读取旧断点续跑；需要补做时手动执行 `python main.py --continue`。

### 实时反馈

- `scripts\live_log.bat` 单独打开实时日志窗口；
- 心跳每 5 秒一行，带 `OneBot 正常 / 断开（重试中）` 状态；
- 连接断开/恢复、整轮发送完成时会播放系统提示音（可在 `logging.sound_notify` 关闭）。

全部停止：运行 `scripts\stop_all.bat`。

### 手动启动（可选）

```powershell
scripts\start_napcat.bat                     # 只启动 NapCat Node 版（会弹出二维码窗口）
wscript scripts\start_checkin_hidden.vbs     # 只启动打卡进程
```

### 第 2 步：检查并测试

```powershell
python main.py --check      # 检查账号、群、联系人、机器人、IMC 群
python main.py --sign       # 只执行 QQ 原生群打卡
python main.py --imc-sign   # 只执行 IMC 验证码签到
python main.py --now        # 立即整轮执行全部流程（会真的发消息）
python main.py --continue   # 继续上次未完成的执行（只补做未成功步骤）
python main.py --continue --dry-run   # 只查看待续跑的步骤，不发送
```

### 第 3 步：常驻 / 开机自启

开机自启由 `scripts\start_all.vbs` 负责（`scripts\setup_autostart.ps1` 注册）：它会隐藏运行
`scripts\run_napcat.bat`（NapCat Node，日志写到 `logs\napcat.log`）和 `main.py`（定时等待零点执行）。
自启使用的是 Node 版的登录态，需要先用 `start_checkin.bat` 扫码登录成功过一次。

只重启打卡进程：

```powershell
wscript scripts\start_checkin_hidden.vbs
```

只停止打卡（不影响 NapCat）：

```bat
scripts\stop_checkin.bat
```

全部停止（`main.py` + NapCat Node）：

```bat
scripts\stop_all.bat
```

---

## 配置说明（config.json）

```json
{
  "onebot": {
    "api_base": "http://127.0.0.1:3000",
    "access_token": "",
    "timeout_seconds": 20,
    "connect_retry_seconds": 5
  },
  "groups": [
    { "group_id": 1126608630, "name": "动物园超级正式版" }
  ],
  "contacts": [
    { "user_id": 3623635720, "name": "vidrovidia" }
  ],
  "bots": [
    {
      "user_id": 2854214528,
      "name": "fufu喵",
      "messages": ["/sign", "/update", "/pgr"]
    }
  ],
  "imc_sign": {
    "enabled": true,
    "group_id": 974564351,
    "name": "IMC.SB",
    "command": "/sign",
    "timeout_seconds": 90,
    "poll_interval_seconds": 2,
    "code_wait_seconds": 5
  },
  "schedule": {
    "time": "00:00:00",
    "native_sign": true,
    "messages": ["早", "泡"],
    "message_interval_seconds": 0.5,
    "retry_times": 3,
    "retry_interval_seconds": 2
  },
  "logging": {
    "directory": "logs",
    "level": "INFO",
    "keep_days": 30,
    "heartbeat_seconds": 5,
    "sound_notify": true
  }
}
```

| 字段 | 说明 |
| --- | --- |
| `onebot.api_base` | NapCat 的 OneBot 11 HTTP 地址 |
| `onebot.access_token` | 与 NapCat 网络配置一致；当前为空 |
| `onebot.timeout_seconds` | 单次 OneBot 请求的超时秒数；必须大于 NapCat `timeout.baseTimeout`（默认 20 秒） |
| `onebot.connect_retry_seconds` | 连接失败后的重试间隔（一直重试到成功） |
| `groups` | 群列表，按顺序逐群发送 |
| `groups[].messages` | 该群单独的消息，不填用全局 |
| `groups[].native_sign` | 该群是否执行 QQ 原生打卡 |
| `contacts` | 联系人私聊列表 |
| `bots` | 机器人指令列表 |
| `imc_sign.group_id` | IMC 签到群（`974564351`） |
| `imc_sign.command` | 签到指令，默认 `/sign` |
| `imc_sign.code_wait_seconds` | 发送验证码后等待确认的秒数；超时没确认就重发 |
| `schedule.time` | 每天执行时间，北京时间 |
| `schedule.messages` | 全局默认消息 |
| `logging.heartbeat_seconds` | 心跳间隔，0 关闭 |
| `logging.sound_notify` | 连接变化/发送完成时播放提示音 |

---

## IMC 验证码签到

流程：

1. 在 IMC.SB 群发送 `/sign`；
2. 轮询机器人 `Reg_BOT` 的回复；
3. 如果是图片，下载后用 **Mojangles 字体模板匹配**识别验证码；
4. 同时调用 NapCat 的 `ocr_image` 做交叉校验；
5. 发送 `/sign <验证码>`，并等待机器人回复“签到成功”或“今日已经签过”。
   如果 5 秒内没有回复，会**重发同一条 `/sign <验证码>`**，一直重复到收到确认；
   如果机器人重新发来验证码图片，会自动识别新码并改用新码。

已经签过到时，机器人会回“下次签到时间: ...”，程序会直接判定完成。

字体模板匹配专门解决普通 OCR 对 `u/v`、`w/u`、`c/o`、`n/v`、`0/o` 的混淆。

---

## 运行机制

- **常驻进程**：启动后一直挂着，00:00:00 触发（`python main.py --now` 可立即执行）。
- **断点续跑**：每轮步骤状态保存在 `logs\checkin_state.json`，全成功后删除；失败或中断后可用 `--continue` 只补做剩余/失败项，详见上文。
- **单线程顺序**：① DLCE 群打卡 → ② DLCE 群发消息 → ③ 其他群逐群发消息 → ④ 其他群打卡 → 附加：联系人 / 机器人 / IMC 签到。
- **单目标隔离**：某个群/联系人失败不会中断其他目标；发送通道连续超时卡死时跳过剩余步骤并报告。
- **失败重试**：接口明确报错时按 `retry_times` 重试；发送超时/回执丢了的消息不自动重试（可能已送达，重试会重复）。
- **回执确认**：原生群打卡接口成功后只轮询今日签到列表确认，不再重复调用打卡接口。
- **心跳日志**：默认每 1 秒一行，包含 `OneBot 正常 / 断开（重试中）` 状态。
- **连接重试**：启动和发送阶段连不上会一直重试，直到连接成功。
- **消息提示**：连接断开/恢复、整轮发送完成时播放系统提示音。
- **实时日志**：`scripts\live_log.bat` 实时显示发送和连接状态。
- **日志**：`logs\qqcheck.log`，5MB 轮转，保留 30 份。

---

## 注意事项

1. **不要再用旧 `napcat\` 的注入式启动器**。QQ 9.9.36 更新后注入会被 QQ 拦截并闪退（`QQNT.dll`，`0x80000003`）；现在只用 `napcat-node\`（自带 node.exe + wrapper.node，不注入也不修改 QQ）。
2. `napcat-node\` 是自包含的 Node 版，**不需要也不依赖**本机安装的 QQ 进程；`start_checkin.bat` 不再结束 QQ 进程。
3. 不要随手删除 `napcat-node\napcat\config\`：里面保存账号 `61992011` 的 OneBot/WebUI 配置；登录态失效时重新扫码即可。
4. 内置 QQ 的登录态和数据通过 `NAPCAT_QQ_DATA_DIR` 隔离在 `napcat-node\qqdata\`（`scripts\start_napcat.bat` 和 `scripts\run_napcat.bat` 都会设置），**不要删除**。之前与桌面 QQ 共用默认数据目录导致内核卡在初始化；OneBot 配置的副本在 `qqdata\NapCat\config\onebot11_61992011.json`。
5. 如果 NapCat 窗口的二维码过期：关闭 NapCat 窗口，重新双击 `start_checkin.bat` 生成新二维码。
6. `main.py` 访问本机 OneBot 时显式绕过系统代理：开着 Veee 等本地代理时，`urllib` 默认会把 `127.0.0.1` 的请求也交给代理，表现为 `HTTP 503（get_login_info）` / 超时。

---

## 测试

```powershell
python -m unittest discover -s tests -v
```

53 项测试，覆盖多群、原生打卡、私聊、机器人指令、IMC 全流程、Mojangles 字形识别、单目标隔离、重试、发送超时/回执异常处理、1006514 会话失效快速止损、回环代理绕过、零点触发以及断点保存/续跑跳过已完成步骤/中断步骤重试/配置变更拒跑。

---

## 免责声明

本项目仅用于个人群内定时问候/打卡。第三方 QQ 协议端可能违反腾讯用户协议，存在账号被限制的风险，请自行评估并承担后果。

`assets/MinecraftDefault-Regular.ttf` 来自 [tryashtar/minecraft-ttf](https://github.com/tryashtar/minecraft-ttf)，仅用于本地字形识别；Mojangles 字体版权归 Mojang 所有。

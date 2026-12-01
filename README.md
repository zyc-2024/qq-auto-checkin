# QQ 多群每日零点自动打卡（SnowCat 版）

常驻后台运行，每天 **00:00:00**（北京时间）自动执行：

1. 群原生打卡（QQ 群签到）；
2. 向所有配置的群发送消息（默认「早」「泡」）；
3. 向联系人发送私聊消息；
4. 向 **fufu喵** 机器人发送 `/sign`、`/update`、`/pgr`；
5. 在 **IMC.SB** 群执行 `/sign` 验证码签到。

协议端已从已删库的 NapCat 切换为 **SnowCatQQ（V8 通道）**，运行在官方 QQ `9.9.37-54395` 上，不需要 Auth Token，也不会再触发 NapCat 的“QQ 文件损坏”。

---

## 目录结构

```
qqautocheck/
├─ main.py                     # 定时 + 打卡 + 发送主程序
├─ config.json                 # 群、联系人、机器人、IMC 签到配置
├─ requirements.txt            # Pillow / numpy（验证码字形识别）
├─ 一键启动.bat                # 一键启动 SnowCat + 打卡进程
├─ 一键停止.bat                # 一键停止打卡进程 + SnowCat
├─ 实时日志.bat                # 打开实时日志窗口
├─ start_checkin.bat           # 前台启动打卡
├─ scripts/
│  ├─ start_snowcat.bat        # 启动 SnowCat（便携 QQ + OneBot）
│  ├─ stop_snowcat.bat         # 停止 SnowCat / 便携 QQ
│  ├─ start_checkin_hidden.vbs # 隐藏启动 main.py
│  ├─ stop_checkin.bat         # 只停止 main.py
│  └─ restart_checkin.bat      # 重启 main.py
├─ snowcat/                    # SnowCat 源码 + 启动脚本
│  └─ run-local.ps1            # 本机路径适配后的启动器
├─ snowcat_runtime/Files/      # 解包后的便携 QQ 9.9.37-54395
├─ tools/                      # 7-Zip 解包工具
├─ assets/
│  └─ MinecraftDefault-Regular.ttf  # Mojangles 字体（验证码模板）
├─ tests/                      # 28 项测试 + 真实验证码样本
├─ logs/                       # qqcheck.log、SnowCat 日志
└─ downloads/                  # QQ 官方安装包（可删）
```

---

## 快速开始

### 第 0 步：安装 Python 依赖

```powershell
python -m pip install -r requirements.txt
```

只用于 IMC 验证码的字形识别；不装会退回 NapCat OCR，识别率较低。

### 第 1 步：双击 `一键启动.bat`

它会自动完成：

1. 检查 SnowCat 是否已运行；
2. 没运行则清理 QQ Code Cache、启动便携 QQ `9.9.37-54395` 并部署 V8 通道；
3. 等待 OneBot 11 `127.0.0.1:3000` 就绪；
4. 后台启动 `main.py`；
5. 打开一个**实时日志窗口**，持续显示连接状态、心跳和每条发送结果；
6. 打印 WebUI 地址和日志位置。

账号 `61992011` 会使用本机已有登录信息快速登录。如果没有自动登录，在 QQ 窗口或 WebUI 里扫码即可。

### 连接重试

`main.py` 启动时如果连不上 OneBot，会每 5 秒重试，**一直重试到成功**，实时日志里会看到：

```
OneBot 连接失败（第 1 次）... 5 秒后重试…
OneBot 连接成功：zyc2024（61992011），继续执行
```

运行中连接断开也会自动重试，恢复后继续，不需要手动重启。

### 实时反馈

- `实时日志.bat` 单独打开实时日志窗口；
- 心跳每 5 秒一行，带 `OneBot 正常 / 断开（重试中）` 状态；
- 连接断开/恢复、整轮发送完成时会播放系统提示音（可在 `logging.sound_notify` 关闭）。

停止时双击 `一键停止.bat`。

### 手动启动（可选）

```powershell
scripts\start_snowcat.bat                    # 只启动 SnowCat
wscript scripts\start_checkin_hidden.vbs     # 只启动打卡进程
```

### 第 2 步：检查并测试

```powershell
python main.py --check      # 检查账号、群、联系人、机器人、IMC 群
python main.py --sign       # 只执行 QQ 原生群打卡
python main.py --imc-sign   # 只执行 IMC 验证码签到
python main.py --now        # 立即执行全部流程（会真的发消息）
```

### 第 3 步：启动常驻打卡

一键启动脚本已经包含这一步。如果只想单独重启打卡进程：

```powershell
wscript scripts\start_checkin_hidden.vbs
```

后台隐藏运行 `main.py`，每 20 秒输出心跳，等到 00:00:00 执行。

停止打卡（不影响 SnowCat/QQ）：

```bat
scripts\stop_checkin.bat
```

停止 SnowCat（会结束便携 QQ）：

```bat
scripts\stop_snowcat.bat
```

全部停止：

```bat
一键停止.bat
```

---

## 配置说明（config.json）

```json
{
  "onebot": {
    "api_base": "http://127.0.0.1:3000",
    "access_token": "",
    "timeout_seconds": 10,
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
| `onebot.api_base` | SnowCat 的 OneBot 11 HTTP 地址 |
| `onebot.access_token` | 与 SnowCat 网络配置一致；当前为空 |
| `onebot.connect_retry_seconds` | 连接失败后的重试间隔（一直重试到成功） |
| `groups` | 群列表，到点并发执行 |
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
4. 同时调用 SnowCat 的 `ocr_image` 做交叉校验；
5. 发送 `/sign <验证码>`，并等待机器人回复“签到成功”或“今日已经签过”。
   如果 5 秒内没有回复，会**重发同一条 `/sign <验证码>`**，一直重复到收到确认；
   如果机器人重新发来验证码图片，会自动识别新码并改用新码。

已经签过到时，机器人会回“下次签到时间: ...”，程序会直接判定完成。

字体模板匹配专门解决普通 OCR 对 `u/v`、`w/u`、`c/o`、`n/v`、`0/o` 的混淆。

---

## 运行机制

- **常驻进程**：启动后一直挂着，00:00:00 触发。
- **多目标并发**：群、联系人、机器人、IMC 签到同时执行。
- **单目标隔离**：某个目标失败不影响其他目标。
- **失败重试**：打卡和消息默认各重试 3 次。
- **心跳日志**：默认每 5 秒一行，包含 `OneBot 正常 / 断开（重试中）` 状态。
- **连接重试**：启动和发送阶段连不上会一直重试，直到连接成功。
- **消息提示**：连接断开/恢复、整轮发送完成时播放系统提示音。
- **实时日志**：`实时日志.bat` 或一键启动自动打开的窗口，实时显示发送和连接状态。
- **日志**：`logs\qqcheck.log`，5MB 轮转，保留 30 份。

---

## 注意事项

1. **不要更新 QQ**。SnowCat 的 V8 通道只适配 `9.9.37-54395`；QQ 更新后可能再次失效。
2. **不要同时运行官方 QQ**。便携 QQ 和官方 QQ 共用 `%APPDATA%\QQ`，同时启动会互相挤占。
3. SnowCat 仓库已归档（但仍可下载、源码可用）。它能解决当前 54395 的兼容问题，但不保证后续 QQ 版本。
4. LLBot 无头模式本来更长期，但官方关闭了新用户 Auth Token 注册，暂时无法使用。
5. NapCat 已删库，`napcat/` 和旧脚本仅作应急备用，不再推荐。

---

## 测试

```powershell
python -m unittest discover -s tests -v
```

28 项测试，覆盖多群、原生打卡、私聊、机器人指令、IMC 全流程、Mojangles 字形识别、单目标隔离、重试和零点触发。

---

## 免责声明

本项目仅用于个人群内定时问候/打卡。第三方 QQ 协议端可能违反腾讯用户协议，存在账号被限制的风险，请自行评估并承担后果。

`assets/MinecraftDefault-Regular.ttf` 来自 [tryashtar/minecraft-ttf](https://github.com/tryashtar/minecraft-ttf)，仅用于本地字形识别；Mojangles 字体版权归 Mojang 所有。

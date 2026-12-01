#!/usr/bin/env python3
"""把 NapCat 的 OneBot 11 HTTP 服务器配置成 config.json 里约定的地址。

NapCat 首次登录后会生成 napcat/config/onebot11_<QQ号>.json。
本脚本会找到该文件，写入/更新一个名为 qqcheck 的 HTTP 服务器（默认 127.0.0.1:3000），
然后提示重启 NapCat。

用法:
    python scripts/configure_onebot.py
    python scripts/configure_onebot.py --port 3000 --token 你的token
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAPCAT_CONFIG_DIR = ROOT / "napcat" / "config"
APP_CONFIG = ROOT / "config.json"

SERVER_NAME = "qqcheck"


def load_app_config() -> dict:
    try:
        return json.loads(APP_CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"[警告] 读取 {APP_CONFIG} 失败：{exc}")
        return {}


def find_onebot_configs() -> list[Path]:
    if not NAPCAT_CONFIG_DIR.exists():
        return []
    return sorted(NAPCAT_CONFIG_DIR.glob("onebot11_*.json"))


def patch_config(path: Path, host: str, port: int, token: str) -> None:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise SystemExit(f"{path} 内容不是 JSON 对象")

    network = data.setdefault("network", {})
    servers = network.setdefault("httpServers", [])

    entry = {
        "name": SERVER_NAME,
        "enable": True,
        "port": port,
        "host": host,
        "enableCors": True,
        "enableWebsocket": False,
        "messagePostFormat": "array",
        "token": token,
        "debug": False,
    }

    for index, server in enumerate(servers):
        if isinstance(server, dict) and server.get("name") == SERVER_NAME:
            servers[index] = {**server, **entry}
            break
    else:
        servers.append(entry)

    data.setdefault("musicSignUrl", "")
    data.setdefault("enableLocalFile2Url", False)
    data.setdefault("parseMultMsg", False)
    data.setdefault("imageDownloadProxy", "")
    data.setdefault("timeout", {"baseTimeout": 10000, "uploadSpeedKBps": 256, "downloadSpeedKBps": 256, "maxTimeout": 1800000})

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    app_cfg = load_app_config()
    onebot = app_cfg.get("onebot", {})
    default_port = 3000
    default_token = str(onebot.get("access_token", "") or "")

    parser = argparse.ArgumentParser(description="配置 NapCat 的 OneBot HTTP 服务器")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--token", default=default_token)
    args = parser.parse_args()

    configs = find_onebot_configs()
    if not configs:
        print("❌ 还没有找到 napcat/config/onebot11_<QQ号>.json")
        print("   请先运行 scripts\\start_napcat.bat，并用手机 QQ 扫码登录一次，")
        print("   登录成功后再运行本脚本。")
        return 1

    token_note = "（未设置 token）" if not args.token else "（已设置 token，需与 config.json 保持一致）"
    for path in configs:
        patch_config(path, args.host, args.port, args.token)
        # 记录 QQ 号，供开机自启时快速登录使用
        uin = path.stem.split("_", 1)[1] if "_" in path.stem else ""
        if uin.isdigit():
            (NAPCAT_CONFIG_DIR / "quick_login.txt").write_text(uin, encoding="utf-8")
            print(f"   已记录快速登录账号：{uin}")
        print(f"✅ 已写入 {path.name}：http://{args.host}:{args.port} {token_note}")

    print("\n请重启 NapCat（关闭 NapCat 窗口后重新运行 scripts\\start_napcat.bat），")
    print("然后运行：python main.py --check")
    return 0


if __name__ == "__main__":
    sys.exit(main())

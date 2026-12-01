#!/usr/bin/env python3
"""从 QQ 拉取当前账号加入的所有群，导出为 config.json 的 groups 格式。

用法:
    python scripts/export_groups.py

输出:
    groups_all.json  —— 纯 JSON，包含全部群，可直接复制进 config.json 的 groups 数组。
    同时在终端打印出来，方便整段复制。

注意：config.json 是纯 JSON，不支持注释；不用的群直接删掉对应条目即可。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import main as app  # noqa: E402

OUTPUT = ROOT / "groups_all.json"


def main() -> int:
    cfg = app.load_config(app.DEFAULT_CONFIG_PATH)
    client = app.OneBotClient(cfg.onebot)
    groups = client.call("get_group_list") or []
    if not isinstance(groups, list):
        raise SystemExit("get_group_list 返回格式异常")

    existing = {g.group_id: g for g in cfg.groups}
    entries: list[dict] = []
    for item in sorted(groups, key=lambda x: int(x.get("group_id", 0))):
        gid = int(item.get("group_id", 0))
        if not gid:
            continue
        entry: dict = {"group_id": gid, "name": item.get("group_name", "")}
        old = existing.get(gid)
        if old and old.messages:
            entry["messages"] = old.messages
        entries.append(entry)

    OUTPUT.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"共 {len(entries)} 个群，已写入 {OUTPUT.name}\n")
    print("可直接放进 config.json 的 groups：\n")
    for entry in entries:
        print("    " + json.dumps(entry, ensure_ascii=False) + ",")
    print("\n不需要的群直接删掉对应条目即可（config.json 是纯 JSON，不能注释）。")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""QQ 多群每日零点自动冒泡/打卡（常驻进程）。

一直挂在后台，检测到每天 00:00:00（北京时间）就立刻向所有配置的群发送消息。
默认：向群 1126608630（动物园超级正式版）依次发送「早」「泡」两条独立消息。

用法:
    python main.py                 # 常驻，等待每天 00:00:00
    python main.py --check         # 检查 OneBot 连接、账号、所有群
    python main.py --now           # 立即向所有群发送一次（测试用）
    python main.py --now --dry-run # 只打印，不真正发送

仅依赖 Python 标准库。
"""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, time as dtime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

try:
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    GLYPH_OCR_AVAILABLE = True
except Exception:  # 缺少 Pillow/numpy 时退回 NapCat OCR
    GLYPH_OCR_AVAILABLE = False

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG_PATH = ROOT / "config.json"
LOCK_PATH = ROOT / ".qqcheck.lock"

# 中国标准时间，无夏令时，不依赖 tzdata
CN_TZ = timezone(timedelta(hours=8), name="Asia/Shanghai")

log = logging.getLogger("qqautocheck")


# --------------------------------------------------------------------------- #
# 配置
# --------------------------------------------------------------------------- #
@dataclass
class OneBotConfig:
    api_base: str = "http://127.0.0.1:3000"
    access_token: str = ""
    timeout_seconds: float = 10.0
    # 连接失败后每隔多少秒重试（直到成功）
    connect_retry_seconds: float = 5.0


@dataclass
class GroupConfig:
    group_id: int = 0
    name: str = ""
    # 不填则使用 schedule.messages
    messages: list[str] | None = None
    # 不填则使用 schedule.native_sign；false 表示这个群不执行 QQ 原生打卡
    native_sign: bool | None = None


@dataclass
class ContactConfig:
    user_id: int = 0
    name: str = ""
    # 不填则使用 schedule.messages
    messages: list[str] | None = None


@dataclass
class BotConfig:
    user_id: int = 0
    name: str = ""
    # 机器人指令列表，不填则使用 schedule.messages
    messages: list[str] | None = None


@dataclass
class ImcSignConfig:
    enabled: bool = False
    group_id: int = 0
    name: str = ""
    command: str = "/sign"
    timeout_seconds: int = 90
    poll_interval_seconds: float = 2.0
    # 发送验证码后等待机器人确认的秒数；没确认就重发
    code_wait_seconds: float = 5.0


@dataclass
class ScheduleConfig:
    time: str = "00:00:00"
    native_sign: bool = True
    messages: list[str] = field(default_factory=lambda: ["早", "泡"])
    message_interval_seconds: float = 0.5
    retry_times: int = 3
    retry_interval_seconds: float = 2.0

    def parsed_time(self) -> dtime:
        parts = str(self.time).split(":")
        if len(parts) == 2:
            parts.append("0")
        if len(parts) != 3:
            raise ValueError(f"schedule.time 格式应为 HH:MM:SS，实际为 {self.time!r}")
        h, m, s = (int(p) for p in parts)
        return dtime(hour=h, minute=m, second=s)


@dataclass
class LoggingConfig:
    directory: str = "logs"
    level: str = "INFO"
    keep_days: int = 30
    # 每隔多少秒输出一次心跳日志；设为 0 关闭
    heartbeat_seconds: int = 20
    # 连接成功/失败、发送完成时播放系统提示音
    sound_notify: bool = True


@dataclass
class FlowConfig:
    # DLCE 群：先单独打卡，再单独冒泡
    dlce_group_id: int = 0
    # 其他群依次打卡时的间隔（秒）
    checkin_interval_seconds: float = 1.0


@dataclass
class Config:
    onebot: OneBotConfig = field(default_factory=OneBotConfig)
    groups: list[GroupConfig] = field(default_factory=list)
    contacts: list[ContactConfig] = field(default_factory=list)
    bots: list[BotConfig] = field(default_factory=list)
    imc_sign: ImcSignConfig = field(default_factory=ImcSignConfig)
    flow: FlowConfig = field(default_factory=FlowConfig)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


def _build(cls: type, data: dict[str, Any], section: str):
    allowed = {f for f in cls.__dataclass_fields__}
    unknown = set(data) - allowed
    if unknown:
        log.warning("配置 [%s] 中有未知字段，已忽略: %s", section, ", ".join(sorted(unknown)))
    return cls(**{k: v for k, v in data.items() if k in allowed})


def _validate_messages(messages: list[str], where: str) -> None:
    if not messages:
        raise SystemExit(f"配置 {where} 至少需要一条消息")
    for msg in messages:
        if not isinstance(msg, str) or not msg.strip():
            raise SystemExit(f"配置 {where} 中存在空消息")


def _load_groups(raw: dict[str, Any]) -> list[GroupConfig]:
    if "groups" in raw:
        items = raw.get("groups")
        if not isinstance(items, list) or not items:
            raise SystemExit("配置 [groups] 必须是非空数组")
        groups = []
        for index, item in enumerate(items):
            if not isinstance(item, dict):
                raise SystemExit(f"配置 [groups] 第 {index + 1} 项必须是对象")
            groups.append(_build(GroupConfig, item, f"groups[{index}]"))
    elif "group" in raw:
        # 兼容旧的单群配置
        groups = [_build(GroupConfig, raw.get("group") or {}, "group")]
    else:
        raise SystemExit("配置中缺少 [groups]（或旧版 [group]）")

    seen: set[int] = set()
    for group in groups:
        if not group.group_id:
            raise SystemExit("每个群的 group_id 都不能为空")
        if not isinstance(group.group_id, int):
            raise SystemExit(f"group_id 必须是数字：{group.group_id!r}")
        if group.group_id in seen:
            raise SystemExit(f"group_id 重复：{group.group_id}")
        seen.add(group.group_id)
        if group.messages is not None:
            _validate_messages(group.messages, f"groups[{group.group_id}].messages")
    return groups


def _load_contacts(raw: dict[str, Any]) -> list[ContactConfig]:
    items = raw.get("contacts", [])
    if items is None:
        return []
    if not isinstance(items, list):
        raise SystemExit("配置 [contacts] 必须是数组")

    contacts = []
    seen: set[int] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise SystemExit(f"配置 [contacts] 第 {index + 1} 项必须是对象")
        contact = _build(ContactConfig, item, f"contacts[{index}]")
        if not contact.user_id or not isinstance(contact.user_id, int):
            raise SystemExit(f"联系人 user_id 必须是数字：{contact.user_id!r}")
        if contact.user_id in seen:
            raise SystemExit(f"联系人 user_id 重复：{contact.user_id}")
        seen.add(contact.user_id)
        if contact.messages is not None:
            _validate_messages(contact.messages, f"contacts[{contact.user_id}].messages")
        contacts.append(contact)
    return contacts


def _load_bots(raw: dict[str, Any]) -> list[BotConfig]:
    items = raw.get("bots", [])
    if items is None:
        return []
    if not isinstance(items, list):
        raise SystemExit("配置 [bots] 必须是数组")

    bots = []
    seen: set[int] = set()
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            raise SystemExit(f"配置 [bots] 第 {index + 1} 项必须是对象")
        bot = _build(BotConfig, item, f"bots[{index}]")
        if not bot.user_id or not isinstance(bot.user_id, int):
            raise SystemExit(f"机器人 user_id 必须是数字：{bot.user_id!r}")
        if bot.user_id in seen:
            raise SystemExit(f"机器人 user_id 重复：{bot.user_id}")
        seen.add(bot.user_id)
        if bot.messages is not None:
            _validate_messages(bot.messages, f"bots[{bot.user_id}].messages")
        bots.append(bot)
    return bots


def _load_flow(raw: dict[str, Any]) -> FlowConfig:
    section = raw.get("flow", {})
    if section is None:
        return FlowConfig()
    if not isinstance(section, dict):
        raise SystemExit("配置 [flow] 必须是对象")
    cfg = _build(FlowConfig, section, "flow")
    if cfg.dlce_group_id and not isinstance(cfg.dlce_group_id, int):
        raise SystemExit("配置 [flow].dlce_group_id 必须是数字")
    if cfg.checkin_interval_seconds < 0:
        raise SystemExit("配置 [flow].checkin_interval_seconds 不能为负数")
    return cfg


def _load_imc_sign(raw: dict[str, Any]) -> ImcSignConfig:
    section = raw.get("imc_sign", {})
    if section is None:
        return ImcSignConfig()
    if not isinstance(section, dict):
        raise SystemExit("配置 [imc_sign] 必须是对象")
    cfg = _build(ImcSignConfig, section, "imc_sign")
    if cfg.enabled:
        if not cfg.group_id or not isinstance(cfg.group_id, int):
            raise SystemExit("配置 [imc_sign].group_id 必须是数字")
        if not cfg.command:
            raise SystemExit("配置 [imc_sign].command 不能为空")
        if cfg.timeout_seconds <= 0:
            raise SystemExit("配置 [imc_sign].timeout_seconds 必须大于 0")
        if cfg.poll_interval_seconds <= 0:
            raise SystemExit("配置 [imc_sign].poll_interval_seconds 必须大于 0")
        if cfg.code_wait_seconds <= 0:
            raise SystemExit("配置 [imc_sign].code_wait_seconds 必须大于 0")
    return cfg


def load_config(path: Path) -> Config:
    if not path.exists():
        raise SystemExit(f"找不到配置文件: {path}\n请确认 config.json 与 main.py 在同一目录。")
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as exc:
        raise SystemExit(f"配置文件 JSON 解析失败（第 {exc.lineno} 行第 {exc.colno} 列）: {exc.msg}") from exc

    cfg = Config(
        onebot=_build(OneBotConfig, raw.get("onebot", {}), "onebot"),
        groups=_load_groups(raw),
        contacts=_load_contacts(raw),
        bots=_load_bots(raw),
        imc_sign=_load_imc_sign(raw),
        flow=_load_flow(raw),
        schedule=_build(ScheduleConfig, raw.get("schedule", {}), "schedule"),
        logging=_build(LoggingConfig, raw.get("logging", {}), "logging"),
    )

    _validate_messages(cfg.schedule.messages, "schedule.messages")
    if cfg.schedule.retry_times < 1:
        raise SystemExit("配置 [schedule].retry_times 至少为 1")
    if cfg.schedule.message_interval_seconds < 0:
        raise SystemExit("配置 [schedule].message_interval_seconds 不能为负数")
    if cfg.logging.heartbeat_seconds < 0:
        raise SystemExit("配置 [logging].heartbeat_seconds 不能为负数")
    try:
        cfg.schedule.parsed_time()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    cfg.onebot.api_base = cfg.onebot.api_base.rstrip("/")
    return cfg


def messages_for(cfg: Config, group: GroupConfig) -> list[str]:
    return group.messages if group.messages else cfg.schedule.messages


def native_sign_for(cfg: Config, group: GroupConfig) -> bool:
    return cfg.schedule.native_sign if group.native_sign is None else group.native_sign


def messages_for_contact(cfg: Config, contact: ContactConfig) -> list[str]:
    return contact.messages if contact.messages else cfg.schedule.messages


def messages_for_bot(cfg: Config, bot: BotConfig) -> list[str]:
    return bot.messages if bot.messages else cfg.schedule.messages


def find_dlce_group(cfg: Config) -> GroupConfig | None:
    if cfg.flow.dlce_group_id:
        for group in cfg.groups:
            if group.group_id == cfg.flow.dlce_group_id:
                return group
    for group in cfg.groups:
        if "DLCE" in group.name.upper():
            return group
    return None


# --------------------------------------------------------------------------- #
# 日志
# --------------------------------------------------------------------------- #
def setup_logging(cfg: LoggingConfig) -> None:
    level = getattr(logging, str(cfg.level).upper(), logging.INFO)
    log_dir = ROOT / cfg.directory
    log_dir.mkdir(parents=True, exist_ok=True)

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:
            pass

    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S")
    root = logging.getLogger()
    root.setLevel(level)
    root.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(fmt)
    root.addHandler(console)

    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "qqcheck.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=max(1, int(cfg.keep_days)),
        encoding="utf-8",
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)


# --------------------------------------------------------------------------- #
# OneBot 客户端
# --------------------------------------------------------------------------- #
class OneBotError(Exception):
    pass


class OneBotConnectionError(OneBotError):
    """连接层失败（服务未启动/端口拒绝/超时），需要一直重试。"""


class OneBotClient:
    def __init__(self, cfg: OneBotConfig):
        self.cfg = cfg
        self.base = cfg.api_base.rstrip("/")

    def call(self, action: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base}/{action}"
        body = json.dumps(params or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, method="POST")
        req.add_header("Content-Type", "application/json; charset=utf-8")
        if self.cfg.access_token:
            req.add_header("Authorization", f"Bearer {self.cfg.access_token}")

        try:
            with urllib.request.urlopen(req, timeout=self.cfg.timeout_seconds) as resp:
                text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise OneBotError(f"HTTP {exc.code}（{action}）: {detail}") from exc
        except urllib.error.URLError as exc:
            raise OneBotConnectionError(
                f"无法连接 OneBot 服务 {self.base}：{exc.reason}"
            ) from exc
        except (TimeoutError, OSError) as exc:
            raise OneBotConnectionError(f"请求 {action} 超时或失败: {exc}") from exc

        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise OneBotError(f"{action} 返回了非 JSON 内容: {text[:300]!r}") from exc

        status = payload.get("status")
        retcode = payload.get("retcode")
        if status != "ok" or retcode not in (0, None):
            msg = payload.get("message") or payload.get("msg") or payload.get("wording") or ""
            raise OneBotError(f"{action} 失败: status={status!r} retcode={retcode!r} msg={msg!r}")
        return payload.get("data")

    def get_login_info(self) -> dict[str, Any]:
        return self.call("get_login_info") or {}

    def get_group_info(self, group_id: int) -> dict[str, Any]:
        return self.call("get_group_info", {"group_id": group_id}) or {}

    def send_group_text(self, group_id: int, text: str) -> Any:
        # 使用消息段数组，避免消息里的特殊字符被 OneBot 当作 CQ 码解析
        return self.call(
            "send_group_msg",
            {
                "group_id": group_id,
                "message": [{"type": "text", "data": {"text": text}}],
            },
        )

    def send_group_sign(self, group_id: int) -> Any:
        """执行 QQ 原生群打卡（群签到）。"""
        return self.call("send_group_sign", {"group_id": str(group_id)})

    def get_group_signed_list(self, group_id: int) -> list[dict[str, Any]]:
        """获取群今日签到列表，用于确认自己是否已打卡。"""
        data = self.call("get_group_signed_list", {"group_id": str(group_id)})
        return data if isinstance(data, list) else []

    def send_private_text(self, user_id: int, text: str) -> Any:
        """给联系人发送一条私聊文本。"""
        return self.call(
            "send_private_msg",
            {
                "user_id": user_id,
                "message": [{"type": "text", "data": {"text": text}}],
            },
        )

    def get_stranger_info(self, user_id: int) -> dict[str, Any]:
        return self.call("get_stranger_info", {"user_id": user_id, "no_cache": False}) or {}

    def get_group_msg_history(self, group_id: int, count: int = 20) -> list[dict[str, Any]]:
        data = self.call("get_group_msg_history", {"group_id": group_id, "count": count})
        if isinstance(data, dict):
            data = data.get("messages", [])
        return data if isinstance(data, list) else []

    def ocr_image(self, image_path: str | Path) -> str:
        """调用 NapCat/QQ 本地 OCR，返回识别到的文本。"""
        data = self.call("ocr_image", {"image": str(image_path)})
        if isinstance(data, list):
            return "\n".join(
                str(item.get("text", "")) for item in data if isinstance(item, dict)
            )
        return str(data or "")


# --------------------------------------------------------------------------- #
# 多群 / 多联系人发送
# --------------------------------------------------------------------------- #
def play_sound(ok: bool = True) -> None:
    if os.name != "nt":
        return
    try:
        import winsound

        winsound.MessageBeep(winsound.MB_ICONASTERISK if ok else winsound.MB_ICONHAND)
    except Exception:
        pass


@dataclass
class SendReport:
    groups: dict[int, bool] = field(default_factory=dict)
    contacts: dict[int, bool] = field(default_factory=dict)
    bots: dict[int, bool] = field(default_factory=dict)
    sign: bool | None = None

    @property
    def ok(self) -> bool:
        return (
            all(self.groups.values())
            and all(self.contacts.values())
            and all(self.bots.values())
            and self.sign is not False
        )


class Notifier:
    """群、联系人、机器人并发执行；同一个目标内按配置顺序逐条发送。"""

    def __init__(
        self,
        cfg: Config,
        client: OneBotClient,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.cfg = cfg
        self.client = client
        self.sleep = sleep
        self._self_id: int | None = None

    def notify_sound(self, ok: bool = True) -> None:
        if self.cfg.logging.sound_notify:
            play_sound(ok)

    def wait_for_connection(self) -> dict[str, Any]:
        """一直重试，直到 OneBot 真正可用。"""
        attempt = 0
        interval = max(1.0, float(self.cfg.onebot.connect_retry_seconds))
        while True:
            try:
                info = self.client.get_login_info()
                if attempt:
                    log.info(
                        "OneBot 连接成功：%s（%s），继续执行",
                        info.get("nickname", "?"), info.get("user_id", "?"),
                    )
                    self.notify_sound(True)
                return info
            except OneBotError as exc:
                attempt += 1
                log.warning(
                    "OneBot 连接失败（第 %d 次）：%s；%.0f 秒后重试…",
                    attempt, exc, interval,
                )
                if attempt == 1:
                    self.notify_sound(False)
                self.sleep(interval)

    def send_all(self) -> SendReport:
        groups = self.cfg.groups
        contacts = self.cfg.contacts
        bots = self.cfg.bots
        sign_enabled = self.cfg.imc_sign.enabled
        if not groups and not contacts and not bots and not sign_enabled:
            log.error("没有配置任何群、联系人或机器人，请检查 config.json")
            return SendReport()

        self.wait_for_connection()
        report = SendReport()
        dlce = find_dlce_group(self.cfg)
        dlce_id = dlce.group_id if dlce else None
        other_groups = [group for group in groups if group.group_id != dlce_id]
        interval = max(0.0, float(self.cfg.flow.checkin_interval_seconds))

        log.info("开始执行：DLCE 优先 → 其他群冒泡 → 其他群打卡（单线程）")

        # 1) DLCE 群打卡
        if dlce:
            log.info("== 1/4 DLCE 群打卡：%s ==", self._label(dlce))
            sign_ok = True
            if native_sign_for(self.cfg, dlce):
                sign_ok = self.native_sign(dlce)
            else:
                log.info("[%s] native_sign=false，跳过打卡", self._label(dlce))

            # 2) DLCE 群冒泡
            log.info("== 2/4 DLCE 群冒泡：%s ==", self._label(dlce))
            msg_ok = self._send_messages_to_group(dlce)
            report.groups[dlce.group_id] = sign_ok and msg_ok
        else:
            log.warning("未找到 DLCE 群（flow.dlce_group_id 或名称包含 DLCE），跳过前两步")

        # 3) 其他群冒泡：单线程，一个群一个群来
        log.info("== 3/4 其他群冒泡（单线程，逐群）==")
        for group in other_groups:
            log.info("  -> %s", self._label(group))
            report.groups[group.group_id] = self._send_messages_to_group(group)

        # 4) 其他群打卡：单线程，群间间隔 3 秒
        sign_groups = [group for group in other_groups if native_sign_for(self.cfg, group)]
        log.info("== 4/4 其他群打卡（间隔 %.0f 秒，共 %d 个群）==", interval, len(sign_groups))
        for index, group in enumerate(sign_groups):
            log.info("  -> %s", self._label(group))
            ok = self.native_sign(group)
            report.groups[group.group_id] = report.groups.get(group.group_id, True) and ok
            if index < len(sign_groups) - 1 and interval > 0:
                log.info("     等待 %.0f 秒…", interval)
                self.sleep(interval)

        # 附加目标：联系人、机器人、IMC 签到
        if contacts or bots or sign_enabled:
            log.info("== 附加：联系人 / 机器人 / IMC ==")
        for contact in contacts:
            report.contacts[contact.user_id] = self._send_to_contact(contact)
        for bot in bots:
            report.bots[bot.user_id] = self._send_to_bot(bot)
        if sign_enabled:
            try:
                report.sign = ImcSigner(self.cfg, self.client, self.sleep).run()
            except Exception as exc:
                log.exception("IMC 签到流程异常：%s", exc)
                report.sign = False

        group_ok = sum(1 for ok in report.groups.values() if ok)
        contact_ok = sum(1 for ok in report.contacts.values() if ok)
        bot_ok = sum(1 for ok in report.bots.values() if ok)
        sign_text = "未启用" if report.sign is None else ("成功" if report.sign else "失败")
        if report.ok:
            log.info(
                "全部完成 ✅（群 %d/%d，联系人 %d/%d，机器人 %d/%d，IMC签到：%s）",
                group_ok, len(report.groups), contact_ok, len(report.contacts),
                bot_ok, len(report.bots), sign_text,
            )
            self.notify_sound(True)
        else:
            log.error(
                "部分目标失败（群 %d/%d，联系人 %d/%d，机器人 %d/%d，IMC签到：%s），详见上方日志",
                group_ok, len(report.groups), contact_ok, len(report.contacts),
                bot_ok, len(report.bots), sign_text,
            )
            self.notify_sound(False)
        return report

    def _send_messages_to_group(self, group: GroupConfig) -> bool:
        messages = messages_for(self.cfg, group)
        label = self._label(group)
        ok_all = True
        for index, text in enumerate(messages):
            if index > 0 and self.cfg.schedule.message_interval_seconds > 0:
                self.sleep(self.cfg.schedule.message_interval_seconds)
            if self._send_with_retry(
                label,
                lambda: self.client.send_group_text(group.group_id, text),
                text, index + 1, len(messages),
            ):
                log.info("[%s] 第 %d/%d 条发送成功：%s", label, index + 1, len(messages), text)
            else:
                ok_all = False
                log.error("[%s] 第 %d/%d 条发送失败：%s", label, index + 1, len(messages), text)
        return ok_all

    def _send_to_contact(self, contact: ContactConfig) -> bool:
        messages = messages_for_contact(self.cfg, contact)
        label = self._contact_label(contact)
        ok_all = True
        for index, text in enumerate(messages):
            if index > 0 and self.cfg.schedule.message_interval_seconds > 0:
                self.sleep(self.cfg.schedule.message_interval_seconds)
            if self._send_with_retry(
                label,
                lambda: self.client.send_private_text(contact.user_id, text),
                text, index + 1, len(messages),
            ):
                log.info("[%s] 第 %d/%d 条私聊发送成功：%s", label, index + 1, len(messages), text)
            else:
                ok_all = False
                log.error("[%s] 第 %d/%d 条私聊发送失败：%s", label, index + 1, len(messages), text)
        return ok_all

    def _send_to_bot(self, bot: BotConfig) -> bool:
        messages = messages_for_bot(self.cfg, bot)
        label = self._bot_label(bot)
        ok_all = True
        for index, text in enumerate(messages):
            if index > 0 and self.cfg.schedule.message_interval_seconds > 0:
                self.sleep(self.cfg.schedule.message_interval_seconds)
            if self._send_with_retry(
                label,
                lambda: self.client.send_private_text(bot.user_id, text),
                text, index + 1, len(messages),
            ):
                log.info("[%s] 第 %d/%d 条机器人指令发送成功：%s", label, index + 1, len(messages), text)
            else:
                ok_all = False
                log.error("[%s] 第 %d/%d 条机器人指令发送失败：%s", label, index + 1, len(messages), text)
        return ok_all

    def native_sign(self, group: GroupConfig) -> bool:
        """调用 QQ 原生群打卡，并确认今日签到列表里已有自己。"""
        label = self._label(group)
        attempts = max(1, int(self.cfg.schedule.retry_times))
        attempt = 0

        while True:
            try:
                self.client.send_group_sign(group.group_id)
            except OneBotConnectionError as exc:
                log.warning("[%s] QQ 群打卡连接失败，持续重试：%s", label, exc)
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
                continue
            except OneBotError as exc:
                attempt += 1
                log.warning("[%s] QQ 群打卡失败（第 %d/%d 次）：%s", label, attempt, attempts, exc)
                if attempt >= attempts:
                    log.error("[%s] QQ 原生群打卡失败", label)
                    return False
                self.sleep(self.cfg.schedule.retry_interval_seconds)
                continue

            try:
                if self._signed_today(group.group_id):
                    log.info("[%s] QQ 原生群打卡成功", label)
                    return True
                log.warning(
                    "[%s] 打卡接口已调用，但今日签到列表还没更新（第 %d/%d 次）",
                    label, attempt + 1, attempts,
                )
            except OneBotConnectionError as exc:
                log.warning("[%s] 打卡已发送，但验证时连接断开，持续重试：%s", label, exc)
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
                continue
            except OneBotError as exc:
                # 打卡接口本身已经成功，只是查询失败，不重复打卡
                log.info("[%s] QQ 原生群打卡已执行（状态查询失败：%s）", label, exc)
                return True

            attempt += 1
            if attempt >= attempts:
                log.error("[%s] QQ 原生群打卡失败", label)
                return False
            self.sleep(self.cfg.schedule.retry_interval_seconds)

    def _signed_today(self, group_id: int) -> bool:
        if self._self_id is None:
            info = self.client.get_login_info()
            self._self_id = int(info.get("user_id", 0) or 0)
        if not self._self_id:
            return True  # 拿不到账号时按成功处理，避免重复打卡

        items = self.client.get_group_signed_list(group_id)
        today = now_cn().date()
        for item in items:
            if int(item.get("user_id", 0) or 0) != self._self_id:
                continue
            timestamp = int(item.get("time", 0) or 0)
            if timestamp and datetime.fromtimestamp(timestamp, CN_TZ).date() == today:
                return True
        return False

    def _send_with_retry(self, label: str, sender: Callable[[], Any], text: str, index: int, total: int) -> bool:
        attempts = max(1, int(self.cfg.schedule.retry_times))
        attempt = 0
        while True:
            try:
                sender()
                return True
            except OneBotConnectionError as exc:
                log.warning(
                    "[%s] 第 %d/%d 条连接失败，持续重试：%s",
                    label, index, total, exc,
                )
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
            except OneBotError as exc:
                attempt += 1
                log.warning(
                    "[%s] 第 %d/%d 条发送失败（第 %d/%d 次）：%s",
                    label, index, total, attempt, attempts, exc,
                )
                if attempt >= attempts:
                    return False
                self.sleep(self.cfg.schedule.retry_interval_seconds)

    @staticmethod
    def _label(group: GroupConfig) -> str:
        return f"{group.name or '未命名'}({group.group_id})"

    @staticmethod
    def _contact_label(contact: ContactConfig) -> str:
        return f"{contact.name or '未命名'}({contact.user_id})"

    @staticmethod
    def _bot_label(bot: BotConfig) -> str:
        return f"{bot.name or '未命名'}({bot.user_id})"


# --------------------------------------------------------------------------- #
# IMC 群签到：/sign -> 识别图片验证码 -> /sign xxxx
# --------------------------------------------------------------------------- #
SIGN_CODE_PATTERNS = (
    re.compile(r"签到码是\s*([0-9A-Za-z]{1,4})"),
    re.compile(r"/sign\s*([0-9A-Za-z]{1,4})", re.IGNORECASE),
)

GLYPH_FONT_PATH = ROOT / "assets" / "MinecraftDefault-Regular.ttf"
GLYPH_CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def extract_sign_code(text: str) -> str | None:
    for pattern in SIGN_CODE_PATTERNS:
        match = pattern.search(text or "")
        if match:
            return match.group(1).lower()
    return None


class GlyphDecoder:
    """用 Mojangles 字体模板匹配验证码图片中的 4 个字符。

    比通用 OCR 更可靠：u/v、w/u、c/o、n/v、0/o 这类像素字体混淆可以正确区分。
    """

    def __init__(self, font_path: Path = GLYPH_FONT_PATH):
        self.font_path = font_path
        self._templates: dict[str, Any] | None = None
        self._height = 40
        self._width = 60
        self.last_scores: list[list[tuple[str, float]]] = []

    @property
    def available(self) -> bool:
        return GLYPH_OCR_AVAILABLE and self.font_path.exists()

    def decode(self, image_path: str | Path) -> str | None:
        if not self.available:
            return None
        self._ensure_templates()
        glyphs = self._segment(Path(image_path))
        if not (1 <= len(glyphs) <= 4):
            log.warning("验证码字形切分得到 %d 个字符（期望 1~4 个）", len(glyphs))
            return None

        chars: list[str] = []
        self.last_scores = []
        for glyph in glyphs:
            vector = self._normalize(glyph)
            scores = sorted(
                ((char, float((vector * template).sum())) for char, template in self._templates.items()),
                key=lambda item: item[1],
                reverse=True,
            )
            self.last_scores.append(scores[:3])
            chars.append(scores[0][0])
        return "".join(chars)

    def _ensure_templates(self) -> None:
        if self._templates is not None:
            return
        templates: dict[str, Any] = {}
        for char in GLYPH_CHARS:
            font = ImageFont.truetype(str(self.font_path), 100)
            bbox = font.getbbox(char)
            image = Image.new("L", (bbox[2] - bbox[0] + 8, bbox[3] - bbox[1] + 8), 255)
            ImageDraw.Draw(image).text((4 - bbox[0], 4 - bbox[1]), char, font=font, fill=0)
            templates[char] = self._normalize(np.array(image))
        self._templates = templates

    def _segment(self, image_path: Path) -> list[Any]:
        image = Image.open(image_path).convert("L")
        width, height = image.size
        # 模板图固定 568x140，按比例兼容其它尺寸
        crop = image.crop(
            (
                int(width * 195 / 568),
                int(height * 50 / 140),
                int(width * 265 / 568),
                int(height * 80 / 140),
            )
        )
        array = np.array(crop)
        ink = array < 128
        columns = ink.any(axis=0)
        runs: list[tuple[int, int]] = []
        start = None
        for x, value in enumerate(list(columns) + [False]):
            if value and start is None:
                start = x
            elif not value and start is not None:
                runs.append((start, x - 1))
                start = None
        # 去掉左侧“是”字的残余像素
        runs = [run for run in runs if not (run[0] == 0 and run[1] <= 4)]
        if len(runs) > 4:
            runs = runs[-4:]
        glyphs = []
        for x0, x1 in runs:
            part = array[:, x0 : x1 + 1]
            rows = np.where((part < 128).any(axis=1))[0]
            if len(rows) == 0:
                continue
            glyphs.append(part[rows.min() : rows.max() + 1, :])
        return glyphs

    def _normalize(self, array: Any) -> Any:
        image = Image.fromarray(array).convert("L")
        pixels = np.array(image)
        ys, xs = np.where(pixels < 250)
        if len(ys) == 0:
            return np.zeros((self._height, self._width), dtype=np.float32)
        image = image.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
        ratio = image.width / image.height
        new_width = max(1, int(round(self._height * ratio)))
        image = image.resize((new_width, self._height), Image.LANCZOS)
        canvas = Image.new("L", (self._width, self._height), 255)
        canvas.paste(image, ((self._width - new_width) // 2, 0))
        vector = 1.0 - np.array(canvas, dtype=np.float32) / 255.0
        vector -= vector.mean()
        std = vector.std()
        return vector / std if std > 1e-6 else vector


class ImcSigner:
    def __init__(
        self,
        cfg: Config,
        client: OneBotClient,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.cfg = cfg
        self.client = client
        self.sleep = sleep
        self._decoder = GlyphDecoder()
        if not self._decoder.available:
            log.warning("Pillow/numpy 或 Mojangles 字体不可用，将退回 NapCat 自带 OCR")

    def run(self) -> bool:
        icfg = self.cfg.imc_sign
        if not icfg.enabled:
            return True

        label = f"{icfg.name or 'IMC'}({icfg.group_id})"
        attempt = 0
        while True:
            try:
                self_id = int(self.client.get_login_info().get("user_id", 0) or 0)
                break
            except OneBotError as exc:
                attempt += 1
                log.warning(
                    "[%s] 获取登录账号失败（第 %d 次）：%s；%.0f 秒后重试…",
                    label, attempt, exc, max(1.0, float(self.cfg.onebot.connect_retry_seconds)),
                )
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))

        log.info("[%s] 发送签到指令：%s", label, icfg.command)
        while True:
            try:
                sent = self.client.send_group_text(icfg.group_id, icfg.command)
                break
            except OneBotConnectionError as exc:
                log.warning("[%s] 发送签到指令连接失败，持续重试：%s", label, exc)
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
            except OneBotError as exc:
                log.error("[%s] 发送签到指令失败：%s", label, exc)
                return False
        command_id = sent.get("message_id") if isinstance(sent, dict) else None

        started_at = int(time.time())
        deadline = time.time() + icfg.timeout_seconds
        while time.time() < deadline:
            self.sleep(icfg.poll_interval_seconds)
            try:
                messages = self.client.get_group_msg_history(icfg.group_id, 20)
            except OneBotConnectionError as exc:
                log.warning("[%s] 读取群消息连接失败，延长等待时间：%s", label, exc)
                deadline = time.time() + icfg.timeout_seconds
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
                continue
            except OneBotError as exc:
                log.warning("[%s] 读取群消息失败：%s", label, exc)
                continue

            reply = self._find_reply(messages, started_at, self_id, command_id)
            if reply is None:
                continue

            for segment in reply.get("message", []):
                if segment.get("type") != "image":
                    continue
                url = str(segment.get("data", {}).get("url", ""))
                if not url:
                    continue
                try:
                    image_path = self._download(url)
                except (urllib.error.URLError, OSError) as exc:
                    log.warning("[%s] 下载签到图片失败：%s", label, exc)
                    continue

                glyph_code = None
                if self._decoder.available:
                    try:
                        glyph_code = self._decoder.decode(image_path)
                        if glyph_code:
                            log.info("[%s] 字形识别结果：%s", label, glyph_code)
                            if log.isEnabledFor(logging.DEBUG):
                                for index, scores in enumerate(self._decoder.last_scores):
                                    log.debug(
                                        "  第 %d 位：%s",
                                        index + 1,
                                        ", ".join(f"{char}:{score:.0f}" for char, score in scores),
                                    )
                    except Exception as exc:
                        log.warning("[%s] 字形识别失败：%s", label, exc)

                try:
                    ocr_text = self.client.ocr_image(image_path)
                except OneBotError as exc:
                    log.warning("[%s] NapCat OCR 失败：%s", label, exc)
                    ocr_text = ""

                ocr_code = extract_sign_code(ocr_text)
                if ocr_text:
                    log.info("[%s] NapCat OCR：%s", label, ocr_text.replace("\n", " | "))
                if glyph_code and ocr_code and glyph_code.lower() != ocr_code.lower():
                    log.warning(
                        "[%s] 字形识别 %s 与 OCR %s 不一致，采用字形结果",
                        label, glyph_code, ocr_code,
                    )
                code = glyph_code or ocr_code
                if not code:
                    log.error("[%s] 没有提取到签到码", label)
                    return False

                log.info("[%s] 使用签到码：%s", label, code)
                return self._send_code_until_ok(label, self_id, icfg, code)

            raw = str(reply.get("raw_message", ""))
            if any(word in raw for word in ("已签到", "已经签到", "签到成功", "下次签到时间", "今日已经签过", "今天已经签过")):
                log.info("[%s] 机器人表示今天已经签到，跳过", label)
                return True

        log.error("[%s] 等待签到图片超时（%d 秒）", label, icfg.timeout_seconds)
        return False

    def _find_reply(
        self,
        messages: list[dict[str, Any]],
        started_at: int,
        self_id: int,
        command_id: Any,
    ) -> dict[str, Any] | None:
        for message in reversed(messages):
            if int(message.get("time", 0) or 0) < started_at - 2:
                continue
            if int(message.get("sender", {}).get("user_id", 0) or 0) == self_id:
                continue
            if command_id is not None and not self._is_reply_to(message, command_id):
                continue
            return message
        return None

    @staticmethod
    def _is_reply_to(message: dict[str, Any], command_id: Any) -> bool:
        for segment in message.get("message", []):
            if segment.get("type") == "reply" and str(segment.get("data", {}).get("id")) == str(command_id):
                return True
        return f"[CQ:reply,id={command_id}]" in str(message.get("raw_message", ""))

    def _download(self, url: str) -> Path:
        path = ROOT / "logs" / f"imc_sign_{int(time.time())}.png"
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(request, timeout=30) as response:
            path.write_bytes(response.read())
        return path

    def _send_code_until_ok(self, label: str, self_id: int, icfg: ImcSignConfig, code: str) -> bool:
        """发送 /sign 验证码；5 秒内没收到确认就重发，直到成功。"""
        wait = max(1.0, float(icfg.code_wait_seconds))
        first_sent_at = int(time.time())
        code_ids: set[str] = set()
        attempt = 0
        success_words = ("签到成功", "已签到", "已经签到", "下次签到时间", "今日已经签过", "今天已经签过")

        while True:
            attempt += 1
            try:
                sent = self.client.send_group_text(icfg.group_id, f"{icfg.command} {code}")
            except OneBotConnectionError as exc:
                log.warning("[%s] 发送签到码连接失败，持续重试：%s", label, exc)
                self.sleep(max(1.0, float(self.cfg.onebot.connect_retry_seconds)))
                continue
            except OneBotError as exc:
                log.error("[%s] 发送签到码失败：%s", label, exc)
                return False

            code_id = sent.get("message_id") if isinstance(sent, dict) else None
            if code_id is not None:
                code_ids.add(str(code_id))
            log.info("[%s] 第 %d 次发送签到码：%s %s，等待 %.0f 秒确认…", label, attempt, icfg.command, code, wait)
            self.sleep(wait)

            try:
                messages = self.client.get_group_msg_history(icfg.group_id, 20)
            except OneBotConnectionError as exc:
                log.warning("[%s] 读取签到结果连接失败，准备重发：%s", label, exc)
                continue
            except OneBotError as exc:
                log.warning("[%s] 读取签到结果失败，准备重发：%s", label, exc)
                continue

            retry = False
            for message in reversed(messages):
                if int(message.get("time", 0) or 0) < first_sent_at - 2:
                    continue
                if int(message.get("sender", {}).get("user_id", 0) or 0) == self_id:
                    continue
                if code_ids:
                    if not any(self._is_reply_to(message, cid) for cid in code_ids):
                        continue

                raw = str(message.get("raw_message", ""))
                if any(word in raw for word in success_words):
                    log.info("[%s] 签到成功 ✅（第 %d 次发送确认）", label, attempt)
                    return True

                for segment in message.get("message", []):
                    if segment.get("type") != "image":
                        continue
                    url = str(segment.get("data", {}).get("url", ""))
                    if not url:
                        continue
                    try:
                        image_path = self._download(url)
                        text = self.client.ocr_image(image_path)
                    except (OneBotError, urllib.error.URLError, OSError) as exc:
                        log.warning("[%s] 重新识别验证码失败：%s", label, exc)
                        retry = True
                        break

                    if any(word in text for word in success_words):
                        log.info("[%s] 签到成功 ✅（图片确认）", label)
                        return True

                    new_code = extract_sign_code(text)
                    if new_code:
                        if new_code.lower() != code.lower():
                            log.warning("[%s] 机器人返回新验证码：%s → %s", label, code, new_code)
                            code = new_code
                        else:
                            log.warning("[%s] 机器人重新发来同一验证码，准备重发", label)
                    retry = True
                    break
                if retry:
                    break

            if retry:
                continue
            log.warning("[%s] %.0f 秒内没有收到签到成功/已签到回复，重发签到码…", label, wait)


# --------------------------------------------------------------------------- #
# 零点调度器
# --------------------------------------------------------------------------- #
def target_datetime(day: date, at: dtime) -> datetime:
    return datetime.combine(day, at, tzinfo=CN_TZ)


def now_cn() -> datetime:
    """当前北京时间。"""
    return datetime.now(tz=CN_TZ)


class MidnightScheduler:
    """常驻循环：平时休眠，墙钟到达 00:00:00 时立刻触发一次发送。"""

    def __init__(
        self,
        cfg: Config,
        notifier: Notifier,
        clock: Callable[[], datetime] = now_cn,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.cfg = cfg
        self.notifier = notifier
        self.clock = clock
        self.sleep = sleep
        self._was_down = False

    def next_target(self, now: datetime) -> datetime:
        target = target_datetime(now.date(), self.cfg.schedule.parsed_time())
        if target <= now:
            target += timedelta(days=1)
        return target

    def run_forever(self) -> None:
        info = self.notifier.wait_for_connection()
        log.info("OneBot 已连接：%s（%s）", info.get("nickname", "?"), info.get("user_id", "?"))

        groups = self.cfg.groups
        contacts = self.cfg.contacts
        bots = self.cfg.bots
        log.info(
            "常驻启动：每天 %s 执行 %d 个群 + %d 个联系人 + %d 个机器人%s（QQ 原生打卡：%s）",
            self.cfg.schedule.time,
            len(groups),
            len(contacts),
            len(bots),
            " + IMC 签到" if self.cfg.imc_sign.enabled else "",
            "开" if self.cfg.schedule.native_sign else "关",
        )
        if bots:
            log.info("  机器人：%s", "、".join(self._bot_label(bot) for bot in bots))
        if self.cfg.imc_sign.enabled:
            log.info(
                "  IMC 签到：%s(%d)，指令 %s",
                self.cfg.imc_sign.name or "IMC",
                self.cfg.imc_sign.group_id,
                self.cfg.imc_sign.command,
            )
        log.info(
            "  流程：DLCE 打卡 → DLCE 冒泡 → 其他群冒泡（单线程）→ 其他群打卡（间隔 %.0f 秒）",
            self.cfg.flow.checkin_interval_seconds,
        )
        # if groups:
        #     log.info("  群列表：%s", "、".join(self._label(g) for g in groups))
        for group in groups:
            # log.info(
            #     "  - %s：打卡=%s，消息=%s",
            #     self._label(group),
            #     "开" if native_sign_for(self.cfg, group) else "关",
            #     "、".join(f"「{m}」" for m in messages_for(self.cfg, group)),
            # )
            log.info(
                "  - %s",
                self._label(group)
            )
            # pass

        # if contacts:
        #     log.info("  联系人列表：%s", "、".join(self._contact_label(c) for c in contacts))
        for contact in contacts:
            # log.info(
            #     "  - 联系人 %s：消息=%s",
            #     self._contact_label(contact),
            #     "、".join(f"「{m}」" for m in messages_for_contact(self.cfg, contact)),
            # )
            log.info(
                "  - 联系人 %s",
                self._contact_label(contact),
            )
            # pass

        last_fired_day: date | None = None
        started_at = self.clock()
        stop = threading.Event()
        interval = int(self.cfg.logging.heartbeat_seconds)
        if interval > 0:
            threading.Thread(
                target=self._heartbeat_loop,
                args=(stop, started_at, interval),
                daemon=True,
                name="heartbeat",
            ).start()

        try:
            now = self.clock()
            today_target = target_datetime(now.date(), self.cfg.schedule.parsed_time())
            if timedelta(0) <= now - today_target <= timedelta(seconds=600):
                # 启动/重连时刚好错过零点 10 分钟内，立即补发
                target = today_target
            else:
                target = self.next_target(now)
            while True:
                self._sleep_until(target)
                now = self.clock()
                if now < target:
                    continue
                if last_fired_day != target.date():
                    self.notifier.send_all()
                    last_fired_day = target.date()
                target = self.next_target(now)
        finally:
            stop.set()

    def _heartbeat_loop(self, stop: threading.Event, started_at: datetime, interval: int) -> None:
        while not stop.wait(interval):
            now = self.clock()
            target = self.next_target(now)
            total = int((now - started_at).total_seconds())
            hours, remainder = divmod(total, 3600)
            minutes, seconds = divmod(remainder, 60)
            remaining = max(0.0, (target - now).total_seconds())

            try:
                self.notifier.client.get_login_info()
                if self._was_down:
                    log.info("[连接] OneBot 已恢复")
                    self.notifier.notify_sound(True)
                    self._was_down = False
                status = "OneBot 正常"
            except OneBotError as exc:
                if not self._was_down:
                    log.warning("[连接] OneBot 断开，自动重试：%s", exc)
                    self.notifier.notify_sound(False)
                    self._was_down = True
                status = "OneBot 断开（重试中）"

            log.info(
                "[心跳] 运行中 | 已运行 %d:%02d:%02d | 下次执行 %s（约 %.1f 秒后） | %s",
                hours, minutes, seconds,
                target.strftime("%Y-%m-%d %H:%M:%S"),
                remaining,
                status,
            )

    def _sleep_until(self, target: datetime) -> None:
        logged = False
        while True:
            remaining = (target - self.clock()).total_seconds()
            if remaining <= 0:
                return
            if remaining > 2:
                if not logged:
                    log.info("下次发送时间：%s（约 %.1f 秒后）", target.strftime("%Y-%m-%d %H:%M:%S"), remaining)
                    logged = True
                self.sleep(remaining - 1.0)
            else:
                # 最后一秒改为 5ms 轮询，命中 00:00:00.000
                self.sleep(0.005)

    @staticmethod
    def _label(group: GroupConfig) -> str:
        return f"{group.name or '未命名'}({group.group_id})"

    @staticmethod
    def _contact_label(contact: ContactConfig) -> str:
        return f"{contact.name or '未命名'}({contact.user_id})"

    @staticmethod
    def _bot_label(bot: BotConfig) -> str:
        return f"{bot.name or '未命名'}({bot.user_id})"


# --------------------------------------------------------------------------- #
# 单实例锁
# --------------------------------------------------------------------------- #
class SingleInstanceLock:
    def __init__(self, path: Path):
        self.path = path
        self._handle = None

    def acquire(self) -> None:
        self._handle = open(self.path, "a+")
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("已有一个打卡进程在运行，请不要重复启动。")

    def release(self) -> None:
        if self._handle is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                self._handle.seek(0)
                msvcrt.locking(self._handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._handle.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            self._handle.close()
            self._handle = None


# --------------------------------------------------------------------------- #
# 命令
# --------------------------------------------------------------------------- #
def cmd_check(cfg: Config, client: OneBotClient) -> int:
    print("正在检查 OneBot 服务…")
    try:
        info = client.get_login_info()
    except OneBotError as exc:
        print(f"❌ {exc}")
        return 1
    print(f"✅ 已连接，当前账号：{info.get('nickname', '?')}（{info.get('user_id', '?')}）")

    failed = 0
    for group in cfg.groups:
        print(f"正在查询群 {group.group_id}…")
        try:
            detail = client.get_group_info(group.group_id)
        except OneBotError as exc:
            print(f"❌ 群 {group.group_id} 查询失败：{exc}")
            failed += 1
            continue
        actual = detail.get("group_name", "?")
        if group.name and group.name != actual:
            print(f"⚠️  群名称与配置不一致：配置为「{group.name}」，实际为「{actual}」")
        sign_state = "开" if native_sign_for(cfg, group) else "关"
        print(f"✅ 群存在：{actual}（{group.group_id}），QQ 原生打卡：{sign_state}，消息：{messages_for(cfg, group)}")

        if native_sign_for(cfg, group):
            try:
                signed = client.get_group_signed_list(group.group_id)
                uin = int(info.get("user_id", 0) or 0)
                today = now_cn().date()
                is_signed = any(
                    int(item.get("user_id", 0) or 0) == uin
                    and int(item.get("time", 0) or 0)
                    and datetime.fromtimestamp(int(item["time"]), CN_TZ).date() == today
                    for item in signed
                )
                print(f"   今日打卡状态：{'已打卡 ✅' if is_signed else '未打卡'}")
            except OneBotError as exc:
                print(f"   今日打卡状态：查询失败（{exc}）")

    for contact in cfg.contacts:
        print(f"正在查询联系人 {contact.user_id}…")
        try:
            detail = client.get_stranger_info(contact.user_id)
        except OneBotError as exc:
            print(f"❌ 联系人 {contact.user_id} 查询失败：{exc}")
            failed += 1
            continue
        actual = detail.get("nickname") or detail.get("nick") or "?"
        if contact.name and contact.name != actual:
            print(f"ℹ️  联系人昵称：配置为「{contact.name}」，QQ 显示为「{actual}」")
        print(f"✅ 联系人存在：{actual}（{contact.user_id}），消息：{messages_for_contact(cfg, contact)}")

    for bot in cfg.bots:
        print(f"正在查询机器人 {bot.user_id}…")
        try:
            detail = client.get_stranger_info(bot.user_id)
        except OneBotError as exc:
            print(f"❌ 机器人 {bot.user_id} 查询失败：{exc}")
            failed += 1
            continue
        actual = detail.get("nickname") or detail.get("nick") or "?"
        if bot.name and bot.name != actual:
            print(f"ℹ️  机器人昵称：配置为「{bot.name}」，QQ 显示为「{actual}」")
        print(f"✅ 机器人存在：{actual}（{bot.user_id}），指令：{messages_for_bot(cfg, bot)}")

    if cfg.imc_sign.enabled:
        icfg = cfg.imc_sign
        print(f"正在查询 IMC 签到群 {icfg.group_id}…")
        try:
            detail = client.get_group_info(icfg.group_id)
        except OneBotError as exc:
            print(f"❌ IMC 签到群查询失败：{exc}")
            failed += 1
        else:
            actual = detail.get("group_name", "?")
            print(f"✅ IMC 签到群：{actual}（{icfg.group_id}），指令：{icfg.command}")

    decoder = GlyphDecoder()
    print(f"字形识别（Mojangles 模板匹配）：{'可用 ✅' if decoder.available else '不可用（将退回 NapCat OCR）'}")

    if failed:
        print(f"有 {failed} 个目标检查失败。")
        return 1
    print("配置正常，可以启动常驻打卡。")
    return 0


def cmd_now(cfg: Config, client: OneBotClient, dry_run: bool) -> int:
    groups = cfg.groups
    contacts = cfg.contacts
    bots = cfg.bots
    print(f"立即执行：{len(groups)} 个群 + {len(contacts)} 个联系人 + {len(bots)} 个机器人")
    for group in groups:
        sign_state = "打卡 + 消息" if native_sign_for(cfg, group) else "仅消息"
        print(f"  - 群 {group.name or '未命名'}（{group.group_id}）：{sign_state} {messages_for(cfg, group)}")
    for contact in contacts:
        print(f"  - 联系人 {contact.name or '未命名'}（{contact.user_id}）：{messages_for_contact(cfg, contact)}")
    for bot in bots:
        print(f"  - 机器人 {bot.name or '未命名'}（{bot.user_id}）：{messages_for_bot(cfg, bot)}")
    if cfg.imc_sign.enabled:
        print(f"  - IMC 签到：{cfg.imc_sign.name or ''}（{cfg.imc_sign.group_id}）")
    if dry_run:
        print("（dry-run：未真正打卡/发送）")
        return 0
    try:
        info = client.get_login_info()
        print(f"当前账号：{info.get('nickname', '?')}（{info.get('user_id', '?')}）")
    except OneBotError as exc:
        print(f"❌ {exc}")
        return 1

    report = Notifier(cfg, client).send_all()
    return 0 if report.ok else 1


def cmd_imc_sign(cfg: Config, client: OneBotClient) -> int:
    if not cfg.imc_sign.enabled:
        print("配置 [imc_sign].enabled 为 false，未启用。")
        return 1
    ok = ImcSigner(cfg, client).run()
    print("✅ IMC 签到完成" if ok else "❌ IMC 签到失败")
    return 0 if ok else 1


def cmd_sign(cfg: Config, client: OneBotClient) -> int:
    groups = [g for g in cfg.groups if native_sign_for(cfg, g)]
    if not groups:
        print("没有任何群启用 QQ 原生打卡。")
        return 1

    print(f"立即对 {len(groups)} 个群执行 QQ 原生打卡（不发送消息）：")
    notifier = Notifier(cfg, client)
    failed = 0
    for group in groups:
        print(f"  - {group.name or '未命名'}（{group.group_id}）…", end="", flush=True)
        if notifier.native_sign(group):
            print("成功 ✅")
        else:
            print("失败 ❌")
            failed += 1

    return 0 if failed == 0 else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="QQ 多群每日零点自动打卡（OneBot 11）")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG_PATH, help="配置文件路径")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--check", action="store_true", help="检查 OneBot 连接和所有群后退出")
    group.add_argument("--now", action="store_true", help="立即打卡并发送消息（测试用）")
    group.add_argument("--sign", action="store_true", help="只执行 QQ 原生群打卡，不发送消息")
    group.add_argument("--imc-sign", action="store_true", help="只执行 IMC 群签到流程")
    parser.add_argument("--dry-run", action="store_true", help="配合 --now 使用，只打印不执行")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    cfg = load_config(args.config)
    setup_logging(cfg.logging)
    client = OneBotClient(cfg.onebot)

    if args.check:
        return cmd_check(cfg, client)
    if args.sign:
        return cmd_sign(cfg, client)
    if args.imc_sign:
        return cmd_imc_sign(cfg, client)
    if args.now:
        return cmd_now(cfg, client, args.dry_run)

    lock = SingleInstanceLock(LOCK_PATH)
    lock.acquire()
    try:
        notifier = Notifier(cfg, client)
        MidnightScheduler(cfg, notifier).run_forever()
    except KeyboardInterrupt:
        log.info("收到 Ctrl+C，已停止。")
        return 0
    finally:
        lock.release()
    return 0


if __name__ == "__main__":
    sys.exit(main())

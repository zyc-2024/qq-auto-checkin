"""核心逻辑测试：用本地假 OneBot 服务验证多群发送、重试和零点调度。"""

from __future__ import annotations

import json
import sys
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main as app  # noqa: E402


class FakeOneBot:
    def __init__(
        self,
        fail_times: int = 0,
        fail_group_ids: set[int] | None = None,
        fail_sign: bool = False,
        fail_private_ids: set[int] | None = None,
    ):
        self.requests: list[tuple[str, dict]] = []
        self.fail_times = fail_times
        self.fail_group_ids = fail_group_ids or set()
        self.fail_sign = fail_sign
        self.fail_private_ids = fail_private_ids or set()
        self._lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # 静默
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                action = self.path.lstrip("/")
                with fake._lock:
                    fake.requests.append((action, body))

                if action == "get_login_info":
                    payload = {"status": "ok", "retcode": 0, "data": {"user_id": 1, "nickname": "tester"}}
                elif action == "get_group_info":
                    payload = {
                        "status": "ok",
                        "retcode": 0,
                        "data": {"group_id": body.get("group_id"), "group_name": f"群{body.get('group_id')}"},
                    }
                elif action == "send_group_sign":
                    group_id = int(body.get("group_id", 0))
                    if fake.fail_sign or group_id in fake.fail_group_ids:
                        payload = {"status": "failed", "retcode": 100, "msg": "mock sign failure"}
                    else:
                        payload = {"status": "ok", "retcode": 0, "data": None}
                elif action == "get_group_signed_list":
                    group_id = int(body.get("group_id", 0))
                    if group_id in fake.fail_group_ids:
                        payload = {"status": "failed", "retcode": 100, "msg": "mock sign list failure"}
                    else:
                        now_ts = int(datetime.now(app.CN_TZ).timestamp())
                        payload = {
                            "status": "ok",
                            "retcode": 0,
                            "data": [{"user_id": 1, "nick": "tester", "time": now_ts, "rank": 1}],
                        }
                elif action == "send_private_msg":
                    user_id = int(body.get("user_id", 0))
                    if user_id in fake.fail_private_ids:
                        payload = {"status": "failed", "retcode": 100, "msg": "mock private failure"}
                    else:
                        payload = {"status": "ok", "retcode": 0, "data": {"message_id": len(fake.requests)}}
                elif action == "get_stranger_info":
                    user_id = int(body.get("user_id", 0))
                    payload = {
                        "status": "ok",
                        "retcode": 0,
                        "data": {"user_id": user_id, "nickname": f"用户{user_id}"},
                    }
                else:
                    with fake._lock:
                        should_fail = body.get("group_id") in fake.fail_group_ids or fake.fail_times > 0
                        if should_fail and fake.fail_times > 0:
                            fake.fail_times -= 1
                    if should_fail:
                        payload = {"status": "failed", "retcode": 100, "msg": "mock failure"}
                    else:
                        payload = {"status": "ok", "retcode": 0, "data": {"message_id": len(fake.requests)}}

                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def sent(self) -> list[tuple[int, str]]:
        return [
            (body["group_id"], body["message"][0]["data"]["text"])
            for action, body in self.requests
            if action == "send_group_msg"
        ]

    def sent_private(self) -> list[tuple[int, str]]:
        return [
            (body["user_id"], body["message"][0]["data"]["text"])
            for action, body in self.requests
            if action == "send_private_msg"
        ]


def make_config(base_url: str):
    cfg = app.Config()
    cfg.onebot.api_base = base_url
    cfg.onebot.timeout_seconds = 5
    cfg.groups = [
        app.GroupConfig(group_id=1126608630, name="动物园超级正式版"),
        app.GroupConfig(group_id=222222222, name="二群"),
    ]
    cfg.contacts = [
        app.ContactConfig(user_id=3623635720, name="vidrovidia"),
    ]
    cfg.schedule.messages = ["早", "泡"]
    cfg.schedule.message_interval_seconds = 0
    cfg.schedule.retry_interval_seconds = 0
    cfg.schedule.retry_times = 3
    cfg.logging.heartbeat_seconds = 0  # 测试时不启动心跳线程
    cfg.logging.sound_notify = False
    cfg.flow = app.FlowConfig(dlce_group_id=1126608630, checkin_interval_seconds=0)
    return cfg


class OneBotClientTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOneBot()
        self.addCleanup(self.fake.close)
        self.client = app.OneBotClient(make_config(self.fake.base_url).onebot)

    def test_send_text_uses_message_segment(self):
        self.client.send_group_text(1126608630, "早")
        action, body = self.fake.requests[-1]
        self.assertEqual(action, "send_group_msg")
        self.assertEqual(body["message"], [{"type": "text", "data": {"text": "早"}}])

    def test_error_payload_raises(self):
        bad = FakeOneBot(fail_times=1)
        self.addCleanup(bad.close)
        client = app.OneBotClient(make_config(bad.base_url).onebot)
        with self.assertRaises(app.OneBotError):
            client.send_group_text(1126608630, "早")

    def test_closed_port_raises_connection_error(self):
        cfg = app.OneBotConfig(api_base="http://127.0.0.1:1", timeout_seconds=1)
        client = app.OneBotClient(cfg)
        with self.assertRaises(app.OneBotConnectionError):
            client.get_login_info()


class NotifierTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOneBot()
        self.addCleanup(self.fake.close)
        self.cfg = make_config(self.fake.base_url)
        self.client = app.OneBotClient(self.cfg.onebot)

    def test_sends_to_all_groups(self):
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertEqual(report.groups, {1126608630: True, 222222222: True})
        self.assertEqual(report.contacts, {3623635720: True})
        sent = self.fake.sent()
        for gid in (1126608630, 222222222):
            self.assertEqual([t for g, t in sent if g == gid], ["早", "泡"])

    def test_private_messages_sent(self):
        app.Notifier(self.cfg, self.client).send_all()
        self.assertEqual(self.fake.sent_private(), [(3623635720, "早"), (3623635720, "泡")])

    def test_contact_messages_override(self):
        self.cfg.contacts[0].messages = ["冒泡"]
        app.Notifier(self.cfg, self.client).send_all()
        self.assertEqual(self.fake.sent_private(), [(3623635720, "冒泡")])

    def test_contact_failure_does_not_block_groups(self):
        self.fake.fail_private_ids = {3623635720}
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertFalse(report.contacts[3623635720])
        self.assertTrue(all(report.groups.values()))
        self.assertIn((1126608630, "早"), self.fake.sent())

    def test_bot_commands_sent(self):
        self.cfg.bots = [
            app.BotConfig(user_id=2854214528, name="fufu喵", messages=["/sign", "/update", "/pgr"]),
        ]
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertTrue(report.bots[2854214528])
        sent = [text for uid, text in self.fake.sent_private() if uid == 2854214528]
        self.assertEqual(sent, ["/sign", "/update", "/pgr"])

    def test_wait_for_connection_retries_until_success(self):
        class FlakyClient:
            def __init__(self):
                self.calls = 0

            def get_login_info(self):
                self.calls += 1
                if self.calls < 3:
                    raise app.OneBotConnectionError("mock down")
                return {"user_id": 1, "nickname": "tester"}

        flaky = FlakyClient()
        sleeps: list[float] = []
        notifier = app.Notifier(self.cfg, flaky, sleep=lambda seconds: sleeps.append(seconds))  # type: ignore[arg-type]
        info = notifier.wait_for_connection()
        self.assertEqual(info["nickname"], "tester")
        self.assertEqual(flaky.calls, 3)
        self.assertEqual(len(sleeps), 2)

    def test_per_group_messages_override(self):
        self.cfg.groups[1].messages = ["冒泡"]
        app.Notifier(self.cfg, self.client).send_all()
        self.assertEqual([t for g, t in self.fake.sent() if g == 222222222], ["冒泡"])
        self.assertEqual([t for g, t in self.fake.sent() if g == 1126608630], ["早", "泡"])

    def test_retry_then_success(self):
        self.fake.fail_times = 1
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertTrue(report.ok)
        self.assertEqual(len(self.fake.sent()), 5)  # 4 条成功 + 1 次失败尝试

    def test_one_group_failure_does_not_block_others(self):
        self.fake.fail_group_ids = {222222222}
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertTrue(report.groups[1126608630])
        self.assertFalse(report.groups[222222222])
        self.assertIn((1126608630, "早"), self.fake.sent())
        self.assertIn((1126608630, "泡"), self.fake.sent())

    def test_flow_order_dlce_first_then_others(self):
        app.Notifier(self.cfg, self.client).send_all()
        dlce_actions = [a for a, b in self.fake.requests if b.get("group_id") in (1126608630, "1126608630")]
        other_actions = [a for a, b in self.fake.requests if b.get("group_id") in (222222222, "222222222")]
        self.assertIn("send_group_sign", dlce_actions)
        self.assertIn("send_group_msg", dlce_actions)
        self.assertLess(dlce_actions.index("send_group_sign"), dlce_actions.index("send_group_msg"))
        self.assertLess(other_actions.index("send_group_msg"), other_actions.index("send_group_sign"))

        indexed = [(i, b.get("group_id")) for i, (a, b) in enumerate(self.fake.requests) if b.get("group_id") is not None]
        last_dlce = max(i for i, gid in indexed if gid in (1126608630, "1126608630"))
        first_other = min(i for i, gid in indexed if gid in (222222222, "222222222"))
        self.assertLess(last_dlce, first_other)

    def test_checkin_interval_between_other_groups(self):
        self.cfg.groups.append(app.GroupConfig(group_id=333333333, name="三群"))
        self.cfg.flow.checkin_interval_seconds = 3
        sleeps: list[float] = []
        app.Notifier(self.cfg, self.client, sleep=lambda seconds: sleeps.append(seconds)).send_all()
        self.assertIn(3, sleeps)

    def test_native_sign_can_be_disabled_globally(self):
        self.cfg.schedule.native_sign = False
        app.Notifier(self.cfg, self.client).send_all()
        self.assertNotIn("send_group_sign", [a for a, _ in self.fake.requests])
        self.assertEqual(len(self.fake.sent()), 4)

    def test_native_sign_can_be_disabled_per_group(self):
        self.cfg.groups[1].native_sign = False
        app.Notifier(self.cfg, self.client).send_all()
        signs = [b.get("group_id") for a, b in self.fake.requests if a == "send_group_sign"]
        self.assertEqual(signs, ["1126608630"])

    def test_sign_failure_still_sends_messages(self):
        self.fake.fail_sign = True
        report = app.Notifier(self.cfg, self.client).send_all()
        self.assertFalse(report.groups[1126608630])
        self.assertEqual(len(self.fake.sent()), 4)


class SchedulerTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeOneBot()
        self.addCleanup(self.fake.close)
        self.cfg = make_config(self.fake.base_url)
        self.client = app.OneBotClient(self.cfg.onebot)

    def test_next_target_before_and_after_midnight(self):
        notifier = app.Notifier(self.cfg, self.client)
        scheduler = app.MidnightScheduler(self.cfg, notifier)
        before = datetime(2026, 11, 9, 23, 59, 0, tzinfo=app.CN_TZ)
        self.assertEqual(scheduler.next_target(before), datetime(2026, 11, 10, 0, 0, tzinfo=app.CN_TZ))
        after = datetime(2026, 11, 10, 0, 0, 1, tzinfo=app.CN_TZ)
        self.assertEqual(scheduler.next_target(after), datetime(2026, 11, 11, 0, 0, tzinfo=app.CN_TZ))

    def test_run_forever_fires_exactly_at_midnight(self):
        class FakeClock:
            def __init__(self, start):
                self.now = start
                self.fire_time = None
                self.fired = False

            def clock(self):
                if self.fired:
                    raise StopIteration
                return self.now

            def sleep(self, seconds):
                self.now += timedelta(seconds=seconds)

        clock = FakeClock(datetime(2026, 11, 9, 23, 59, 58, tzinfo=app.CN_TZ))
        notifier = app.Notifier(self.cfg, self.client, sleep=clock.sleep)

        original = notifier.send_all

        def send_all():
            clock.fire_time = clock.now
            clock.fired = True
            return original()

        notifier.send_all = send_all  # type: ignore[method-assign]
        scheduler = app.MidnightScheduler(self.cfg, notifier, clock=clock.clock, sleep=clock.sleep)
        with self.assertRaises(StopIteration):
            scheduler.run_forever()

        self.assertEqual(clock.fire_time, datetime(2026, 11, 10, 0, 0, tzinfo=app.CN_TZ))
        self.assertEqual(len(self.fake.sent()), 4)


class ConfigTests(unittest.TestCase):
    def test_load_default_config(self):
        cfg = app.load_config(Path(__file__).resolve().parents[1] / "config.json")
        # 群列表由用户自行增删，这里只校验能正常解析
        self.assertGreaterEqual(len(cfg.groups), 1)
        for group in cfg.groups:
            self.assertGreater(group.group_id, 0)
            self.assertTrue(app.messages_for(cfg, group))

    def test_legacy_single_group(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "group": {"group_id": 123, "name": "旧群"},
                "schedule": {"messages": ["早"]},
            }), encoding="utf-8")
            cfg = app.load_config(path)
            self.assertEqual([g.group_id for g in cfg.groups], [123])

    def test_multi_group_and_override(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "groups": [
                    {"group_id": 1, "name": "A"},
                    {"group_id": 2, "name": "B", "messages": ["冒泡", "打卡"]},
                ],
                "schedule": {"messages": ["早", "泡"]},
            }), encoding="utf-8")
            cfg = app.load_config(path)
            self.assertEqual(app.messages_for(cfg, cfg.groups[0]), ["早", "泡"])
            self.assertEqual(app.messages_for(cfg, cfg.groups[1]), ["冒泡", "打卡"])

    def test_duplicate_group_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "groups": [{"group_id": 1}, {"group_id": 1}],
            }), encoding="utf-8")
            with self.assertRaises(SystemExit):
                app.load_config(path)

    def test_contacts_parse_and_override(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "groups": [{"group_id": 1}],
                "contacts": [
                    {"user_id": 3623635720, "name": "vidrovidia"},
                    {"user_id": 42, "name": "B", "messages": ["冒泡"]},
                ],
                "schedule": {"messages": ["早", "泡"]},
            }), encoding="utf-8")
            cfg = app.load_config(path)
            self.assertEqual([c.user_id for c in cfg.contacts], [3623635720, 42])
            self.assertEqual(app.messages_for_contact(cfg, cfg.contacts[0]), ["早", "泡"])
            self.assertEqual(app.messages_for_contact(cfg, cfg.contacts[1]), ["冒泡"])

    def test_duplicate_contact_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "groups": [{"group_id": 1}],
                "contacts": [{"user_id": 2}, {"user_id": 2}],
            }), encoding="utf-8")
            with self.assertRaises(SystemExit):
                app.load_config(path)

    def test_time_parse(self):
        self.assertEqual(app.ScheduleConfig(time="00:00:00").parsed_time(), app.dtime(0, 0, 0))

    def test_bots_and_imc_sign_parse(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({
                "groups": [{"group_id": 1}],
                "bots": [{"user_id": 2854214528, "name": "fufu喵", "messages": ["/sign", "/update", "/pgr"]}],
                "imc_sign": {"enabled": True, "group_id": 974564351, "name": "IMC.SB"},
            }), encoding="utf-8")
            cfg = app.load_config(path)
            self.assertEqual(cfg.bots[0].user_id, 2854214528)
            self.assertEqual(app.messages_for_bot(cfg, cfg.bots[0]), ["/sign", "/update", "/pgr"])
            self.assertTrue(cfg.imc_sign.enabled)
            self.assertEqual(cfg.imc_sign.group_id, 974564351)
            self.assertEqual(cfg.imc_sign.command, "/sign")


class ImcSignTests(unittest.TestCase):
    def test_extract_sign_code(self):
        self.assertEqual(app.extract_sign_code("你今天的签到码是uywz"), "uywz")
        self.assertEqual(app.extract_sign_code("发送/sign uywz完成今天的签到！"), "uywz")
        self.assertEqual(app.extract_sign_code("发送 /sign ab12 完成"), "ab12")
        self.assertIsNone(app.extract_sign_code("签到成功"))

    @unittest.skipUnless(app.GLYPH_OCR_AVAILABLE, "需要 Pillow/numpy")
    def test_glyph_decoder_on_real_captcha(self):
        fixture = Path(__file__).resolve().parent / "fixtures" / "captcha_uywz.png"
        decoder = app.GlyphDecoder()
        self.assertTrue(decoder.available)
        self.assertEqual(decoder.decode(fixture), "uywz")


class FakeSignClient:
    def __init__(self, image_path: Path, already_signed: bool = False, swallow_code_times: int = 0):
        self.image_path = image_path
        self.already_signed = already_signed
        self.swallow_code_times = swallow_code_times
        self.sent: list[str] = []
        self.after_code = False
        self.code_sends = 0
        self.last_sign_id = 0
        self.last_code_id = 0

    def get_login_info(self):
        return {"user_id": 1, "nickname": "tester"}

    def send_group_text(self, group_id, text):
        self.sent.append(text)
        message_id = 100 + len(self.sent)
        if text == "/sign":
            self.last_sign_id = message_id
        elif text.startswith("/sign "):
            self.after_code = True
            self.code_sends += 1
            self.last_code_id = message_id
        return {"message_id": message_id}

    def get_group_msg_history(self, group_id, count=20):
        if self.already_signed and len(self.sent) == 1:
            return [{
                "time": int(time.time()),
                "sender": {"user_id": 1143395841},
                "raw_message": f"[CQ:reply,id={self.last_sign_id}]今日已经签过到了",
                "message": [
                    {"type": "reply", "data": {"id": str(self.last_sign_id)}},
                    {"type": "text", "data": {"text": "今日已经签过到了"}},
                ],
            }]
        if self.after_code:
            if self.code_sends <= self.swallow_code_times:
                return []
            return [{
                "time": int(time.time()),
                "sender": {"user_id": 1143395841},
                "raw_message": f"[CQ:reply,id={self.last_code_id}]Day1 签到成功！",
                "message": [
                    {"type": "reply", "data": {"id": str(self.last_code_id)}},
                    {"type": "text", "data": {"text": "Day1 签到成功！"}},
                ],
            }]
        if len(self.sent) == 1:
            return [{
                "time": int(time.time()),
                "sender": {"user_id": 1143395841},
                "raw_message": f"[CQ:reply,id={self.last_sign_id}][CQ:image,file=x.png]",
                "message": [
                    {"type": "reply", "data": {"id": str(self.last_sign_id)}},
                    {"type": "image", "data": {"url": "http://example.invalid/x.png"}},
                ],
            }]
        return []

    def ocr_image(self, path):
        return "你今天的签到码是uywz"


class ImcSignerTests(unittest.TestCase):
    def test_full_sign_flow(self):
        fixture = Path(__file__).resolve().parent / "fixtures" / "captcha_uywz.png"
        cfg = app.Config()
        cfg.imc_sign = app.ImcSignConfig(
            enabled=True, group_id=974564351, name="IMC.SB",
            command="/sign", timeout_seconds=2, poll_interval_seconds=0.001,
            code_wait_seconds=0.001,
        )
        client = FakeSignClient(fixture)
        signer = app.ImcSigner(cfg, client, sleep=lambda seconds: None)
        signer._download = lambda url: fixture  # type: ignore[method-assign]
        self.assertTrue(signer.run())
        self.assertEqual(client.sent, ["/sign", "/sign uywz"])

    def test_already_signed_text_reply(self):
        fixture = Path(__file__).resolve().parent / "fixtures" / "captcha_uywz.png"
        cfg = app.Config()
        cfg.imc_sign = app.ImcSignConfig(
            enabled=True, group_id=974564351, name="IMC.SB",
            command="/sign", timeout_seconds=2, poll_interval_seconds=0.001,
            code_wait_seconds=0.001,
        )
        client = FakeSignClient(fixture, already_signed=True)
        signer = app.ImcSigner(cfg, client, sleep=lambda seconds: None)
        self.assertTrue(signer.run())
        self.assertEqual(client.sent, ["/sign"])

    def test_code_resends_until_success(self):
        fixture = Path(__file__).resolve().parent / "fixtures" / "captcha_uywz.png"
        cfg = app.Config()
        cfg.imc_sign = app.ImcSignConfig(
            enabled=True, group_id=974564351, name="IMC.SB",
            command="/sign", timeout_seconds=2, poll_interval_seconds=0.001,
            code_wait_seconds=0.001,
        )
        client = FakeSignClient(fixture, swallow_code_times=1)
        signer = app.ImcSigner(cfg, client, sleep=lambda seconds: None)
        signer._download = lambda url: fixture  # type: ignore[method-assign]
        self.assertTrue(signer.run())
        self.assertEqual(client.sent, ["/sign", "/sign uywz", "/sign uywz"])


if __name__ == "__main__":
    unittest.main(verbosity=2)

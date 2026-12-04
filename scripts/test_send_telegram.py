#!/usr/bin/env python3
"""Unit tests for scripts/send-telegram.py. Mocks HTTP — never posts to a real Telegram group."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]


def load_mod():
    spec = importlib.util.spec_from_file_location("sendtg", ROOT / "scripts" / "send-telegram.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


POST = {
    "id": "2026-12-04-tong-quan-1152",
    "date": "2026-12-04",
    "time": "11:52",
    "session": "Tổng quan",
    "headline": "NHẬN ĐỊNH NHANH",
    "title": "NHẬN ĐỊNH NHANH",
    "title_en": "QUICK MARKET INSIGHT",
    "headline_en": "QUICK MARKET INSIGHT",
    "url": "bai/2026-12-04-nhan-dinh-vang-tong-quan-1152.html",
    "url_en": "en/posts/2026-12-04-gold-plan-outlook-1152.html",
    "image": "img/charts/gold-2026-12-04-outlook-1152.jpg",
    "image_en": "img/charts/gold-2026-12-04-outlook-1152.jpg",
    "summary": {
        "trendText": "VANG TEST 3770-3715",
        "trendText_en": "GOLD TEST 3770-3715",
        "sell": {"zone": "3770-3715", "sl": "3794", "tp": "3600-3500-3400",
                 "zone_en": "3770-3715", "sl_en": "3794", "tp_en": "3600-3500-3400"},
        "buy": {"zone": "3441-3400", "sl": "3380", "tp": "3500-3549",
                "zone_en": "3441-3400", "sl_en": "3380", "tp_en": "3500-3549"},
    },
}

FOLLOW = "https://socialrating.cptmarkets.com/widgets/ratings/1896?widgetKey=Abc123456@&lang=en&preview=P3U9MTNiMDU3JmE9MjI1MSZwPTE4OTYmdz01"


class TgBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.td = Path(self.tmp.name)
        (self.td / "data").mkdir()
        (self.td / "img" / "charts").mkdir(parents=True)
        (self.td / "en" / "posts").mkdir(parents=True)
        self.img = self.td / "img/charts/gold-2026-12-04-outlook-1152.jpg"
        self.img.write_bytes(b"\xff\xd8\xfffakeimg")
        (self.td / "en/posts/2026-12-04-gold-plan-outlook-1152.html").write_text("<html></html>", encoding="utf-8")
        self.feat = {"telegramChartPhoto": False, "telegramEnPost": False, "telegramButtons": False, "telegramPin": False}
        self.features_path = self.td / "data/features.json"
        self.data_path = self.td / "data/strategies.json"
        self.pins_path = self.td / "data/telegram-pins.json"
        self.write_feat()
        self.write_data([dict(POST, telegram_send=True)])
        self.pins_path.write_text("{}\n", encoding="utf-8")
        self.m = load_mod()
        self.m.ROOT = self.td
        self.m.DATA = self.data_path
        self.m.FEATURES = self.features_path
        self.m.PINS = self.pins_path
        self.m.DRY = False
        self.m.CHAT = "-100111"
        self.m.EN_CHAT = "-100222"
        self.calls = []
        self.mid = 1000

        def fake_tg(method, fields, photo=None):
            self.mid += 1
            rec = {"method": method, "fields": {k: v for k, v in dict(fields).items()}, "photo": getattr(photo, "name", None)}
            self.calls.append(rec)
            if method in ("sendPhoto", "sendMessage") and rec["fields"].get("fail"):
                raise RuntimeError("forced fail")
            if method == "sendPhoto" and getattr(self, "photo_fail", False):
                raise RuntimeError("sendPhoto boom")
            if method in ("pinChatMessage", "unpinChatMessage") and getattr(self, "pin_fail", False):
                raise RuntimeError("pin boom")
            return self.mid

        self.m.tg = fake_tg
        self.wait_patch = mock.patch.object(self.m, "live", return_value=True)
        self.wait_patch.start()
        os.environ["TG_NO_WAIT"] = "1"
        os.environ["TG_NO_COMMIT"] = "1"
        os.environ["TG_ASSUME_EN"] = "1"
        os.environ.pop("TELEGRAM_BOT_TOKEN", None)

    def tearDown(self):
        self.wait_patch.stop()
        for k in ("TG_NO_WAIT", "TG_NO_COMMIT", "TG_ASSUME_EN", "DRY_RUN"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def write_feat(self, **kw):
        f = dict(self.feat, **kw)
        self.features_path.write_text(json.dumps(f), encoding="utf-8")

    def write_data(self, items):
        self.data_path.write_text(json.dumps({"strategies": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def run_main(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.m.main()
        return rc, buf.getvalue()


class MessageUnchanged(TgBase):
    def test_vn_message_shape(self):
        url = "https://h79gold.com/bai/2026-12-04-nhan-dinh-vang-tong-quan-1152.html"
        txt = self.m.message(POST, False, url)
        self.assertTrue(txt.startswith("🎯 H79 NHẬN ĐỊNH – NHẬN ĐỊNH NHANH"))
        self.assertIn("🔴 BÁN 3770–3715 | SL 3794 | TP 3600-3500-3400", txt)
        self.assertIn("🟢 MUA 3441–3400 | SL 3380 | TP 3500-3549", txt)
        self.assertIn(url, txt)
        self.assertIn("💡 Làm theo kế hoạch, đừng chạy theo nến tin.", txt)
        self.assertIn("Không phải lời khuyên đầu tư.", txt)
        self.assertLessEqual(self.m.u16len(txt), self.m.CAP_MAX)

    def test_en_message_shape(self):
        url = "https://h79gold.com/en/posts/2026-12-04-gold-plan-outlook-1152.html"
        txt = self.m.message(POST, True, url)
        self.assertTrue(txt.startswith("🎯 H79 GOLD PLAN – QUICK MARKET INSIGHT"))
        self.assertIn("🔴 SELL ", txt)
        self.assertIn("🟢 BUY ", txt)
        self.assertIn(url, txt)
        self.assertIn("💡 Trade the plan, not the noise.", txt)
        self.assertIn("Not investment advice.", txt)
        self.assertLessEqual(self.m.u16len(txt), self.m.CAP_MAX)


class ChartPhoto(TgBase):
    def test_flag_off_sends_text_only(self):
        self.write_feat(telegramChartPhoto=False)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        methods = [c["method"] for c in self.calls]
        self.assertTrue(methods)
        self.assertNotIn("sendPhoto", methods)
        self.assertIn("sendMessage", methods)
        self.assertTrue(all(c["photo"] is None for c in self.calls if c["method"] == "sendMessage"))

    def test_flag_on_short_caption(self):
        self.write_feat(telegramChartPhoto=True)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        photos = [c for c in self.calls if c["method"] == "sendPhoto"]
        self.assertTrue(photos)
        self.assertTrue(all("caption" in c["fields"] for c in photos))
        self.assertTrue(all(c["photo"] for c in photos))
        # no extra text message after a successful captioned photo
        self.assertNotIn("sendMessage", [c["method"] for c in self.calls])

    def test_flag_on_photo_fail_falls_back_to_text(self):
        self.write_feat(telegramChartPhoto=True)
        self.photo_fail = True
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("sendPhoto thất bại, gửi chữ", out)
        self.assertIn("sendMessage", [c["method"] for c in self.calls])
        sent = [c for c in self.calls if c["method"] in ("sendPhoto", "sendMessage")]
        # each language: one failed photo + one text; no double text
        self.assertTrue(any(c["method"] == "sendMessage" for c in sent))

    def test_long_text_sends_photo_then_text(self):
        self.write_feat(telegramChartPhoto=True)
        long = "A" * 1100
        url = "https://h79gold.com/x.html"
        img = self.m.image(POST, False)
        self.assertIsNotNone(img)
        mid = self.m.send(long, img, chat="-100111", markup=None)
        self.assertEqual([c["method"] for c in self.calls], ["sendPhoto", "sendMessage"])
        self.assertNotIn("caption", self.calls[0]["fields"])
        self.assertEqual(self.calls[1]["fields"]["text"], long)
        self.assertEqual(mid, self.calls[1]["fields"] and 1002 or mid)


class NoDoubleSend(TgBase):
    def test_already_sent_is_skipped(self):
        self.write_data([dict(POST, telegram_send=True, telegram_sent={"at": "x", "chat": "-100111", "msgs": {"vi": 1}})])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])
        self.assertIn("Bài chờ gửi Telegram: 0", out)


class EnGroup(TgBase):
    def test_flag_off_does_not_send_en_group(self):
        self.write_feat(telegramEnPost=False)
        self.write_data([dict(POST)])  # no telegram_send, has public EN
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])

    def test_flag_on_missing_chat_id_skips_and_does_not_mark(self):
        self.write_feat(telegramEnPost=True)
        self.m.EN_CHAT = ""
        self.write_data([dict(POST)])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])
        self.assertIn("TELEGRAM_EN_CHAT_ID", out)
        d = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.assertNotIn("telegram_en_sent", d["strategies"][0])

    def test_flag_on_sends_to_en_chat_and_marks(self):
        self.write_feat(telegramEnPost=True)
        self.m.EN_CHAT = "-100222"
        # Bài 11:52 cùng ngày; cửa sổ mặc định 8 giờ hết sau 19:52 VN, nên nới trong test này.
        self.m.EN_MAX_AGE_H = 24
        self.write_data([dict(POST)])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        en_sends = [c for c in self.calls if c["method"] == "sendMessage" and str(c["fields"].get("chat_id")) == "-100222"]
        self.assertEqual(len(en_sends), 1)
        self.assertIn("H79 GOLD PLAN", en_sends[0]["fields"]["text"])
        d = json.loads(self.data_path.read_text(encoding="utf-8"))
        marked = d["strategies"][0].get("telegram_en_sent")
        self.assertIsInstance(marked, dict)
        self.assertEqual(str(marked.get("chat")), "-100222")
        self.assertIn("en", marked.get("msgs") or {})

    def test_already_en_sent_is_skipped(self):
        self.write_feat(telegramEnPost=True)
        self.write_data([dict(POST, telegram_en_sent={"at": "x", "chat": "-100222", "msgs": {"en": 9}})])
        rc, out = self.run_main()
        self.assertEqual(self.calls, [])


class Buttons(TgBase):
    def test_flag_off_no_markup(self):
        self.write_feat(telegramButtons=False)
        self.write_data([dict(POST, telegram_send=True, title_en="", headline_en="", url_en="")])
        # force VN only
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        for c in self.calls:
            if c["method"] in ("sendMessage", "sendPhoto"):
                self.assertNotIn("reply_markup", c["fields"])

    def test_vn_and_en_labels_and_follow_url(self):
        self.write_feat(telegramButtons=True)
        vn = self.m.keyboard("https://h79gold.com/bai/x.html", False)
        en = self.m.keyboard("https://h79gold.com/en/posts/x.html", True)
        self.assertEqual(vn["inline_keyboard"][0][0]["text"], "Xem chi tiết")
        self.assertEqual(en["inline_keyboard"][0][0]["text"], "View details")
        self.assertEqual(vn["inline_keyboard"][0][1]["text"], "Follow H79")
        self.assertEqual(en["inline_keyboard"][0][1]["text"], "Follow H79")
        self.assertEqual(vn["inline_keyboard"][0][1]["url"], FOLLOW)
        self.assertEqual(vn["inline_keyboard"][0][0]["url"], "https://h79gold.com/bai/x.html")
        self.assertEqual(en["inline_keyboard"][0][0]["url"], "https://h79gold.com/en/posts/x.html")

    def test_buttons_attached_to_message_without_changing_text(self):
        self.write_feat(telegramButtons=True)
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        url = "https://h79gold.com/bai/2026-12-04-nhan-dinh-vang-tong-quan-1152.html"
        expected = self.m.message(s, False, url)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        msgs = [c for c in self.calls if c["method"] == "sendMessage"]
        self.assertTrue(msgs)
        self.assertEqual(msgs[0]["fields"]["text"], expected)
        markup = msgs[0]["fields"]["reply_markup"]
        if isinstance(markup, str):
            markup = json.loads(markup)
        self.assertEqual(markup["inline_keyboard"][0][0]["text"], "Xem chi tiết")


class Pin(TgBase):
    def test_flag_off_does_not_pin(self):
        self.write_feat(telegramPin=False)
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertNotIn("pinChatMessage", [c["method"] for c in self.calls])

    def test_pins_new_and_unpins_only_recorded_id(self):
        self.write_feat(telegramPin=True)
        self.pins_path.write_text(json.dumps({"-100111": {"message_id": 55}}) + "\n", encoding="utf-8")
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        methods = [c["method"] for c in self.calls]
        self.assertIn("unpinChatMessage", methods)
        self.assertIn("pinChatMessage", methods)
        unpin = next(c for c in self.calls if c["method"] == "unpinChatMessage")
        self.assertEqual(unpin["fields"]["message_id"], 55)
        self.assertEqual(str(unpin["fields"]["chat_id"]), "-100111")
        pin = next(c for c in self.calls if c["method"] == "pinChatMessage")
        self.assertIs(pin["fields"]["disable_notification"], True)
        self.assertNotEqual(pin["fields"]["message_id"], 55)
        saved = json.loads(self.pins_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["-100111"]["message_id"], pin["fields"]["message_id"])

    def test_no_previous_pin_does_not_unpin(self):
        self.write_feat(telegramPin=True)
        self.pins_path.write_text("{}\n", encoding="utf-8")
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertNotIn("unpinChatMessage", [c["method"] for c in self.calls])
        self.assertIn("pinChatMessage", [c["method"] for c in self.calls])

    def test_pin_failure_still_marks_sent(self):
        self.write_feat(telegramPin=True)
        self.pin_fail = True
        s = dict(POST, telegram_send=True, vi_only=True)
        self.write_data([s])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("Ghim thất bại", out)
        d = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.assertIn("telegram_sent", d["strategies"][0])
        self.assertNotIn("telegram_send", d["strategies"][0])


class DryRun(TgBase):
    def test_dry_run_does_not_call_tg(self):
        self.m.DRY = True
        self.write_feat(telegramChartPhoto=True, telegramEnPost=True, telegramButtons=True, telegramPin=True)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])
        self.assertIn("[DRY_RUN]", out)
        d = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.assertTrue(d["strategies"][0].get("telegram_send"))
        self.assertNotIn("telegram_sent", d["strategies"][0])


class FollowUrlMatchesSite(unittest.TestCase):
    def test_follow_url_is_the_site_cpt_button(self):
        m = load_mod()
        self.assertEqual(m.FOLLOW_URL, FOLLOW)
        home = (ROOT / "index.html").read_text(encoding="utf-8")
        en = (ROOT / "en/index.html").read_text(encoding="utf-8")
        # HTML may escape &
        self.assertTrue("socialrating.cptmarkets.com/widgets/ratings/1896" in home)
        self.assertTrue("socialrating.cptmarkets.com/widgets/ratings/1896" in en)


if __name__ == "__main__":
    unittest.main()

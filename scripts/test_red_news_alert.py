#!/usr/bin/env python3
"""Unit tests for scripts/red-news-alert.py. Không gửi Telegram thật, không bịa số liệu."""
import importlib.util
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
VN = ZoneInfo("Asia/Ho_Chi_Minh")

NFP = {
    "title": "Non-Farm Employment Change",
    "title_vi": "Bảng lương phi nông nghiệp (NFP)",
    "explain": "", "explain_en": "",
    "impact": "High",
    "time_utc": "2026-12-04T13:30:00Z",
    "time_vn": "20:30 04/12/2026",
    "date_vn": "2026-12-04",
    "forecast": "92K",
    "previous": "165K",
    "actual": "",
}
UNEMP = {
    "title": "Unemployment Rate",
    "title_vi": "Tỷ lệ thất nghiệp",
    "explain": "", "explain_en": "",
    "impact": "High",
    "time_utc": "2026-12-04T13:30:00Z",
    "time_vn": "20:30 04/12/2026",
    "date_vn": "2026-12-04",
    "forecast": "4.1%",
    "previous": "4.1%",
    "actual": "",
}
EARN = {
    "title": "Average Hourly Earnings m/m",
    "title_vi": "Thu nhập bình quân theo giờ",
    "explain": "", "explain_en": "",
    "impact": "High",
    "time_utc": "2026-12-04T13:30:00Z",
    "time_vn": "20:30 04/12/2026",
    "date_vn": "2026-12-04",
    "forecast": "0.3%",
    "previous": "0.4%",
    "actual": "",
}
LATER = {
    "title": "Fed Chair Speech",
    "title_vi": "Phát biểu Chủ tịch Fed",
    "explain": "", "explain_en": "",
    "impact": "High",
    "time_utc": "2026-12-04T15:00:00Z",
    "time_vn": "22:00 04/12/2026",
    "date_vn": "2026-12-04",
    "forecast": "",
    "previous": "",
    "actual": "",
}


def load_mod():
    spec = importlib.util.spec_from_file_location("rednews", ROOT / "scripts" / "red-news-alert.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def utc(*parts):
    return datetime(*parts, tzinfo=timezone.utc)


class BannerHelpers(unittest.TestCase):
    def setUp(self):
        self.m = load_mod()
        self.events = [EARN, NFP, UNEMP, LATER]
        self.now_15 = utc(2026, 12, 4, 13, 15, 0)  # 15 phút trước NFP
        self.now_10 = utc(2026, 12, 4, 13, 20, 0)
        self.now_16 = utc(2026, 12, 4, 13, 14, 0)
        self.now_5 = utc(2026, 12, 4, 13, 25, 0)
        self.now_0 = utc(2026, 12, 4, 13, 30, 0)
        self.now_after = utc(2026, 12, 4, 13, 31, 0)

    def test_window_includes_10_and_15(self):
        for now in (self.now_15, self.now_10):
            g = self.m.due_groups(self.events, now, {})
            self.assertEqual(set(g), {"2026-12-04T13:30:00Z"}, msg=now)
            self.assertEqual(len(g["2026-12-04T13:30:00Z"]), 3)
            self.assertNotIn("2026-12-04T15:00:00Z", g)

    def test_window_excludes_too_early_and_after(self):
        self.assertEqual(self.m.due_groups(self.events, self.now_16, {}), {})
        self.assertEqual(self.m.due_groups(self.events, self.now_0, {}), {})
        self.assertEqual(self.m.due_groups(self.events, self.now_after, {}), {})

    def test_late_but_still_before_is_included(self):
        g = self.m.due_groups(self.events, self.now_5, {})
        self.assertEqual(set(g), {"2026-12-04T13:30:00Z"})

    def test_dedupe_same_time_not_resent(self):
        sent = {"2026-12-04T13:30:00Z": "2026-12-04T13:15:00+00:00"}
        self.assertEqual(self.m.due_groups(self.events, self.now_10, sent), {})
        # mốc giờ khác vẫn gửi được
        now_15_later = utc(2026, 12, 4, 14, 45, 0)
        g = self.m.due_groups(self.events, now_15_later, sent)
        self.assertEqual(set(g), {"2026-12-04T15:00:00Z"})

    def test_banner_text_uses_calendar_names_no_invented_numbers(self):
        evs = [NFP, UNEMP]
        when = self.m.parse("2026-12-04T13:30:00Z")
        text = self.m.build_banner(when, 15, evs)
        self.assertEqual(
            text,
            "⚠️ 15 phút nữa (20:30 VN) ra tin đỏ Mỹ: Bảng lương phi nông nghiệp (NFP), "
            "Tỷ lệ thất nghiệp – tránh vào lệnh sát giờ tin.\n"
            "https://h79gold.com/lich-kinh-te.html",
        )
        # không đưa forecast/previous (92K, 165K, 4.1%) vào tin
        self.assertNotIn("92K", text)
        self.assertNotIn("165K", text)
        self.assertNotIn("4.1%", text)
        self.assertNotIn("92", text)

    def test_feature_off_collects_nothing(self):
        alerts = self.m.collect_pre_alerts(self.events, self.now_15, {}, enabled=False)
        self.assertEqual(alerts, [])
        alerts = self.m.collect_pre_alerts(self.events, self.now_15, {}, enabled=True)
        self.assertEqual(len(alerts), 1)
        t, mins, evs, text = alerts[0]
        self.assertEqual(t, "2026-12-04T13:30:00Z")
        self.assertEqual(mins, 15)
        self.assertEqual(len(evs), 3)
        self.assertIn("Thu nhập bình quân theo giờ", text)
        self.assertIn("Bảng lương phi nông nghiệp (NFP)", text)
        self.assertIn("Tỷ lệ thất nghiệp", text)

    def test_feature_on_reads_json(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "features.json"
            path.write_text('{"telegramRedNewsAlert": false}\n', encoding="utf-8")
            self.assertFalse(self.m.feature_on(str(path)))
            path.write_text('{"telegramRedNewsAlert": true}\n', encoding="utf-8")
            self.assertTrue(self.m.feature_on(str(path)))
            path.write_text('{"telegramRedNewsAlert": "true"}\n', encoding="utf-8")
            self.assertFalse(self.m.feature_on(str(path)))
            self.assertFalse(self.m.feature_on(str(Path(td) / "missing.json")))

    def test_upcoming_hold_waits_until_window(self):
        now = utc(2026, 12, 4, 12, 0, 0)  # 90 phút trước NFP
        hold = self.m.upcoming_hold(self.events, now, {})
        # thức lúc T-15 = 13:15, còn 75 phút
        self.assertIsNotNone(hold)
        self.assertEqual(hold, 75 * 60)
        self.assertIsNone(self.m.upcoming_hold(self.events, now, {}, hold_max=60))
        # đã vào cửa sổ thì hold = 0
        self.assertEqual(self.m.upcoming_hold(self.events, self.now_15, {}), 0)


class RunOnceFeature(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.td = Path(self.tmp.name)
        self.cal = self.td / "calendar.json"
        self.feat = self.td / "features.json"
        self.sent = self.td / "sent.json"
        self.state = self.td / "state.json"
        doc = {
            "_ghi_chu": "test",
            "source": {"name": "t", "url": "u", "feed": "f"},
            "updated_vn": "19:11 02/12/2026",
            "updated_utc": "2026-12-02T12:11:29Z",
            "has_actual": False,
            "events": [EARN, NFP, UNEMP],
        }
        self.cal.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        self.feat.write_text(json.dumps({"telegramRedNewsAlert": False}), encoding="utf-8")
        self.sent.write_text('{"sent": {}}\n', encoding="utf-8")
        self.m = load_mod()
        self.m.CAL = str(self.cal)
        self.m.FEATURES = str(self.feat)
        self.m.SENT_FILE = str(self.sent)
        self.m.STATE = str(self.state)
        self.m.DRY = False
        self.m.POLL = False

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, enabled, now="2026-12-04T13:15:00Z"):
        self.feat.write_text(json.dumps({"telegramRedNewsAlert": enabled}), encoding="utf-8")
        calls = []

        def fake_tg(text):
            calls.append(text)
            return True

        env = {"NOW_UTC": now, "TELEGRAM_BOT_TOKEN": "x", "POLL": "0"}
        with mock.patch.object(self.m, "tg_send", fake_tg), mock.patch.dict(os.environ, env, clear=False), redirect_stdout(io.StringIO()) as out:
            # post_phase có thể cố đọc ForexFactory — chặn lại
            with mock.patch.object(self.m, "post_phase", return_value=(0, False)):
                result = self.m.run_once()
        return result, calls, out.getvalue()

    def test_run_once_sends_nothing_when_feature_off(self):
        _, calls, log = self._run(False)
        self.assertEqual(calls, [])
        self.assertIn("đang tắt", log)
        self.assertEqual(json.loads(self.sent.read_text())["sent"], {})

    def test_run_once_sends_once_then_dedupes(self):
        _, calls, _ = self._run(True)
        self.assertEqual(len(calls), 1)
        self.assertIn("20:30 VN", calls[0])
        self.assertIn("Bảng lương phi nông nghiệp (NFP)", calls[0])
        self.assertIn("https://h79gold.com/lich-kinh-te.html", calls[0])
        saved = json.loads(self.sent.read_text())["sent"]
        self.assertIn("2026-12-04T13:30:00Z", saved)
        _, calls2, _ = self._run(True)
        self.assertEqual(calls2, [])


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from scripts import auto_en_analysis as m


class Numbers(unittest.TestCase):
    def test_keeps_zones(self):
        src = "BÁN 3744-3712 | SL 3754 | TP 3700-3676 MUA 3630-3614-3600 | SL 3556 | TP 3700-3744 và 3745, 3k8"
        dst = "SELL 3744-3712 | SL 3754 | TP 3700-3676 BUY 3630-3614-3600 | SL 3556 | TP 3700-3744 and 3745, 3k8"
        self.assertEqual(m.missing_numbers(src, dst), [])

    def test_accepts_3k8_as_3800(self):
        self.assertEqual(m.missing_numbers("test 3k8", "even 3800"), [])

    def test_detects_drop(self):
        miss = m.missing_numbers("vùng 3745 và 3800", "higher before falling")
        self.assertIn("3745", miss)

    def test_en_num_thousands(self):
        self.assertEqual(m.en_num("3.677 – 3.722"), "3,677 – 3,722")
        self.assertEqual(m.en_num("3744-3712"), "3744-3712")


class Apply(unittest.TestCase):
    def test_apply_sets_en_and_clears_vi_only(self):
        src = {
            "id": "2026-12-03-tong-quan-0940",
            "date": "2026-12-03",
            "time": "09:40",
            "session": "Tổng quan",
            "title": "Vàng 3745",
            "image": "img/charts/gold-2026-12-03-outlook-0940.jpg",
            "vi_only": True,
            "summary": {"trendText": "x", "sell": {"zone": "3744-3712", "sl": "3754", "tp": "3700-3676"},
                        "buy": {"zone": "3630-3614-3600", "sl": "3556", "tp": "3700-3744"}},
            "article": {"sections": [{"h": "", "p": "3745"}]},
        }
        trans = {"title_en": "Gold at 3745", "trendText_en": "wait", "physicalAdvice_en": "Follow the plan.",
                 "image_alt_en": "Gold chart", "sections": [{"h": "", "p": "3745"}],
                 "plan_en": {"sell": {"zone": "3744-3712", "sl": "3754", "tp": "3700-3676"},
                             "buy": {"zone": "3630-3614-3600", "sl": "3556", "tp": "3700-3744"}}}
        out = m.apply_translation(src, trans)
        self.assertNotIn("vi_only", out)
        self.assertEqual(out["url_en"], "en/posts/2026-12-03-gold-plan-outlook-0940.html")
        self.assertEqual(out["session_en"], "Gold Outlook")
        self.assertEqual(out["summary"]["sell"]["zone_en"], "3744-3712")
        self.assertTrue(out["sellZones_en"][0].startswith("Sell 3744-3712"))
        self.assertEqual(out["article_en"]["sections"][0]["p"], "3745")
        self.assertEqual(m.validate_translation(src, trans), [])


VI = {
    "id": "2026-12-04-tong-quan-1152", "date": "2026-12-04", "time": "11:52", "session": "Tổng quan",
    "title": "Vàng 3745", "vi_only": True,
    "summary": {"trendText": "x", "sell": {"zone": "3744-3712", "sl": "3754", "tp": "3700-3676"}},
    "article": {"sections": [{"h": "", "p": "3745"}]},
}
TRANS = {"title_en": "Gold at 3745", "trendText_en": "wait", "sections": [{"h": "", "p": "3745 3744 3712 3754 3700 3676"}]}


class Mode(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(m.en_mode({"autoEnMode": "review"}), "review")
        self.assertEqual(m.en_mode({"autoEnMode": "off", "autoEnAnalysis": True}), "off")
        self.assertEqual(m.en_mode({"autoEnAnalysis": True}), "publish")
        self.assertEqual(m.en_mode({"autoEnAnalysis": False}), "off")
        self.assertEqual(m.en_mode({"autoEnMode": "xyz", "autoEnAnalysis": True}), "publish")
        self.assertEqual(m.en_mode({}), "off")


class Flow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "data").mkdir()
        self.root = root
        vi = dict(VI, date=datetime.now(m.VN).strftime("%Y-%m-%d"))
        self.vi = vi
        self.set_features({"autoEnMode": "review"})
        (root / "data/strategies.json").write_text(json.dumps({"strategies": [vi]}), encoding="utf-8")
        p = mock.patch.multiple(m, ROOT=root, PENDING=root / "data/en-pending.json")
        p.start(); self.addCleanup(p.stop)
        t = mock.patch.object(m, "load_token", return_value="x"); t.start(); self.addCleanup(t.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def set_features(self, f):
        (self.root / "data/features.json").write_text(json.dumps(f), encoding="utf-8")

    def strat(self):
        return json.loads((self.root / "data/strategies.json").read_text(encoding="utf-8"))["strategies"][0]

    def pend(self):
        return json.loads((self.root / "data/en-pending.json").read_text(encoding="utf-8"))

    def test_review_saves_hidden(self):
        with mock.patch.object(m, "call_translate", return_value=TRANS) as ct:
            self.assertEqual(m.main([]), 0)
            self.assertEqual(ct.call_count, 1)
            self.assertEqual(m.main([]), 0)  # lần sau không dịch lại
            self.assertEqual(ct.call_count, 1)
        self.assertTrue(self.strat().get("vi_only"))
        self.assertNotIn("title_en", self.strat())
        it = self.pend()["items"][0]
        self.assertEqual(it["status"], "pending")
        self.assertEqual(it["entry"]["title_en"], "Gold at 3745")
        self.assertTrue(it["url_en"].startswith("en/posts/"))

    def test_approve_publishes_then_clears(self):
        with mock.patch.object(m, "call_translate", return_value=TRANS):
            m.main([])
        d = self.pend(); d["items"][0]["status"] = "approved"
        (self.root / "data/en-pending.json").write_text(json.dumps(d), encoding="utf-8")
        self.set_features({"autoEnMode": "off"})  # đăng vẫn chạy khi công tắc Tắt
        with mock.patch.object(m, "call_translate", side_effect=AssertionError("không được dịch")):
            self.assertEqual(m.main([]), 0)
        s = self.strat()
        self.assertEqual(s["title_en"], "Gold at 3745")
        self.assertNotIn("vi_only", s)
        self.assertEqual(self.pend()["items"], [])

    def test_reject_not_retranslated(self):
        with mock.patch.object(m, "call_translate", return_value=TRANS):
            m.main([])
        d = self.pend(); it = d["items"][0]
        it["status"] = "rejected"; it.pop("trans"); it.pop("entry")
        (self.root / "data/en-pending.json").write_text(json.dumps(d), encoding="utf-8")
        with mock.patch.object(m, "call_translate", side_effect=AssertionError("không được dịch")):
            self.assertEqual(m.main([]), 0)
        self.assertTrue(self.strat().get("vi_only"))

    def test_publish_mode_unchanged(self):
        self.set_features({"autoEnAnalysis": True})
        with mock.patch.object(m, "call_translate", return_value=TRANS):
            self.assertEqual(m.main([]), 0)
        self.assertEqual(self.strat()["title_en"], "Gold at 3745")
        self.assertFalse((self.root / "data/en-pending.json").exists())

    def test_off_does_nothing(self):
        self.set_features({"autoEnMode": "off", "autoEnAnalysis": True})
        with mock.patch.object(m, "call_translate", side_effect=AssertionError("không được dịch")):
            self.assertEqual(m.main([]), 0)

    def test_retry_once_on_422(self):
        calls = [RuntimeError("HTTP 422: mismatch"), TRANS]
        def fake(*a, **k):
            r = calls.pop(0)
            if isinstance(r, Exception): raise r
            return r
        with mock.patch.object(m, "call_translate", side_effect=fake) as ct:
            self.assertEqual(m.main([]), 0)
            self.assertEqual(ct.call_count, 2)
        self.assertEqual(self.pend()["items"][0]["status"], "pending")

    def test_number_mismatch_never_saved(self):
        bad = dict(TRANS, title_en="Gold", sections=[{"h": "", "p": "no figures"}])
        with mock.patch.object(m, "call_translate", return_value=bad) as ct:
            self.assertEqual(m.main([]), 1)
            self.assertEqual(ct.call_count, 2)  # một lần thử lại rồi thôi
        self.assertFalse((self.root / "data/en-pending.json").exists())


if __name__ == "__main__":
    unittest.main()


class DateTimeUs(unittest.TestCase):
    def test_us_dates_match(self):
        for en in ("Thursday, December 10 this week", "Dec 10", "10 December", "12/10"):
            self.assertEqual(m.missing_numbers("thứ 5 (ngày 10/12 tuần này)", en), [], en)
        self.assertEqual(m.missing_numbers("ngày 10 tháng 12", "December 10"), [])
        self.assertEqual(m.missing_numbers("cuộc họp tháng 12", "the December meeting"), [])

    def test_wrong_date_rejected(self):
        self.assertEqual(m.missing_numbers("ngày 10/12", "December 11"), ["10"])
        self.assertEqual(m.missing_numbers("ngày 10/12", "October 12"), ["10"])

    def test_vn_times_become_et(self):
        # Giờ trong bài Việt là giờ VN; bản Anh phải là giờ New York ET (EST = UTC-5 vào mùa đông).
        for en in ("at 8:30 AM ET", "at 8:30am ET", "at 08:30"):
            self.assertEqual(m.missing_numbers("lúc 20h30", en, ref="2026-12-09"), [], en)
            self.assertEqual(m.missing_numbers("lúc 20 giờ 30", en, ref="2026-12-09"), [], en)
        self.assertEqual(m.missing_numbers("lúc 20h", "at 8 AM ET", ref="2026-12-09"), [])

    def test_wrong_time_rejected(self):
        # Chép nguyên 8:30 PM (giờ VN) sang bản Anh là sai: phải là 8:30 AM ET.
        self.assertEqual(m.missing_numbers("lúc 20h30", "at 8:30 PM", ref="2026-12-09"), ["8:30 AM ET"])
        self.assertEqual(m.missing_numbers("lúc 20h30", "at 8:30 PM ET", ref="2026-12-09"), ["8:30 AM ET"])

    def test_et_conversion_and_date_shift(self):
        # 2h sáng 10/12 giờ VN = 2:00 PM ET ngày 9/12.
        src = "Fed công bố lúc 2h sáng 10/12 giờ VN"
        self.assertEqual(m.missing_numbers(src, "Fed decision at 2:00 PM ET on December 9", ref="2026-12-09"), [])
        self.assertEqual(m.missing_numbers(src, "Fed decision at 2:00 AM on December 10", ref="2026-12-09"), ["2:00 PM ET on December 9"])
        self.assertEqual(m.missing_numbers(src, "Fed decision at 2:00 PM ET on December 10", ref="2026-12-09"), ["2:00 PM ET on December 9"])
        # 20:30 VN = 8:30 AM ET cùng ngày; 02:30 VN = 2:30 PM ET ngày hôm trước.
        self.assertEqual(m.missing_numbers("CPI 20:30 ngày 10/12", "CPI at 8:30 AM ET on December 10", ref="2026-12-09"), [])
        self.assertEqual(m.missing_numbers("họp báo 02:30 ngày 10/12", "press conference 2:30 PM ET on December 9", ref="2026-12-09"), [])
        self.assertEqual(m.missing_numbers("họp báo 02:30 ngày 10/12", "press conference 2:30 PM ET on December 10", ref="2026-12-09"), ["2:30 PM ET on December 9"])

    def test_et_dst(self):
        from number_check import convert_vn_to_et
        # Mùa hè New York dùng EDT (UTC-4): 20:30 VN ngày 15/7 = 9:30 AM ET cùng ngày; 02:00 16/7 = 3:00 PM ET ngày 15/7.
        self.assertEqual(convert_vn_to_et("ngày 15/7 lúc 20:30", "2026-07-14")["expected"][0]["label"], "9:30 AM ET on July 15")
        self.assertEqual(convert_vn_to_et("2h sáng 16/7", "2026-07-15")["expected"][0]["label"], "3:00 PM ET on July 15")
        self.assertEqual(m.missing_numbers("lúc 20:30 ngày 15/7", "at 9:30 AM ET on July 15", ref="2026-07-15"), [])
        self.assertEqual(m.missing_numbers("lúc 20:30 ngày 15/7", "at 8:30 AM ET on July 15", ref="2026-07-15"), ["9:30 AM ET on July 15"])

    def test_timeframe_labels(self):
        from number_check import convert_vn_to_et
        for t in ("nến 4h", "khung 1h", "biểu đồ 4h", "chart 4h", "4h", "khung 4h, 1h"):
            self.assertEqual(convert_vn_to_et(t, "2026-12-09")["expected"], [], t)
        self.assertEqual(convert_vn_to_et("vào lúc 2h", "2026-12-09")["text"], "vào lúc ⟦2:00 PM ET⟧")
        self.assertEqual(convert_vn_to_et("lúc 20h", "2026-12-09")["text"], "lúc ⟦8:00 AM ET⟧")
        self.assertEqual(convert_vn_to_et("nến 4h và lúc 2h sáng 10/12", "2026-12-09")["text"], "nến 4h và lúc ⟦2:00 PM ET on December 9⟧")

    def test_markers_stripped(self):
        self.assertEqual(m.strip_markers({"a": ["at ⟦2:00 PM ET on December 9⟧"]}), {"a": ["at 2:00 PM ET on December 9"]})

    def test_vietnam_guard(self):
        from vi_guard import vietnam_mentions
        for bad in ("at 2:00 AM (Vietnam time)", "20:30 VN time", "at 8:30 PM VN", "UTC+7", "Hanoi", "giờ VN"):
            self.assertTrue(vietnam_mentions(bad), bad)
        for ok in ("at 2:00 PM ET on December 9", "ENVY", "CNN"):
            self.assertEqual(vietnam_mentions(ok), [], ok)

    def test_prices_stay_strict(self):
        self.assertEqual(m.missing_numbers("BÁN 3811-3830", "SELL 3812-3830"), ["3811"])
        self.assertEqual(m.missing_numbers("kì vọng 4,25%", "expected 4.5%"), ["4.25"])
        self.assertEqual(m.missing_numbers("mức 3k2", "the 3300 level"), ["3k2"])

    def test_client_timeout_covers_server_retries(self):
        # Máy Oregon: 3 lần × 60s + chờ 15s + 45s = 240s.
        self.assertGreaterEqual(m.TRANSLATE_TIMEOUT_S, 240 + 30)


VN_PLAN_POST = {
    "id": "2026-12-08-tong-quan-2037", "date": "2026-12-08", "time": "20:37", "session": "Tổng quan",
    "title": "Vàng kỉ thuật", "brief": True,
    "summary": {
        "trendText": "Xem xét và kì vọng bán",
        "buy": {"zone": "xem xét hổ trợ : 3571-3534-3458-3400", "sl": "xem xét", "tp": "xem xet"},
        "sell": {"zone": "3811-3830", "sl": "3860", "tp": "3640-3600-3400"},
    },
    "article": {"sections": [{"h": "", "p": "vàng chờ tin"}, {"h": "Kế hoạch giao dịch", "p": "BÁN 3811-3830"}]},
    "telegram_en_sent": {"at": "2026-12-08T21:49:00+07:00", "msgs": {"en": 1593}},
}
EN_PLAN_OK = {
    "title_en": "Gold technicals",
    "trendText_en": "Watching for and expecting a sell",
    "sections": [{"h": "", "p": "Gold waits for news"}, {"h": "Trading plan", "p": "SELL 3811-3830"}],
    "plan_en": {
        "sell": {"zone": "3811-3830", "sl": "3860", "tp": "3640-3600-3400"},
        "buy": {"zone": "watch support: 3571-3534-3458-3400", "sl": "TBD", "tp": "TBD"},
    },
}


class PlanTranslation(unittest.TestCase):
    def test_plan_en_used_for_zones_and_scenarios(self):
        out = m.apply_translation(VN_PLAN_POST, EN_PLAN_OK)
        self.assertEqual(out["summary"]["buy"]["zone_en"], "watch support: 3571-3534-3458-3400")
        self.assertEqual(out["summary"]["buy"]["sl_en"], "TBD")
        self.assertIn("BUY watch support: 3571-3534-3458-3400 | SL TBD | TP TBD", out["scenarios_en"][0])
        self.assertEqual(out["telegram_en_sent"]["msgs"]["en"], 1593)
        self.assertEqual(m.validate_translation(VN_PLAN_POST, EN_PLAN_OK), [])

    def test_vietnamese_left_in_plan_is_rejected(self):
        bad = dict(EN_PLAN_OK, plan_en={"sell": EN_PLAN_OK["plan_en"]["sell"],
                                        "buy": {"zone": "xem xét hổ trợ : 3571-3534-3458-3400", "sl": "xem xét", "tp": "xem xet"}})
        errs = m.validate_translation(VN_PLAN_POST, bad)
        self.assertTrue(any(e.startswith("vietnamese:") for e in errs), errs)

    def test_missing_plan_translation_is_rejected_when_plan_has_vietnamese(self):
        bad = {k: v for k, v in EN_PLAN_OK.items() if k != "plan_en"}
        errs = m.validate_translation(VN_PLAN_POST, bad)
        self.assertTrue(any("plan.buy" in e for e in errs), errs)

    def test_numbers_in_plan_are_checked(self):
        bad = dict(EN_PLAN_OK, plan_en={"sell": EN_PLAN_OK["plan_en"]["sell"],
                                        "buy": {"zone": "watch support: 3571-3534-3400", "sl": "TBD", "tp": "TBD"}})
        post = json.loads(json.dumps(VN_PLAN_POST))
        errs = m.validate_translation(post, bad)
        self.assertTrue(any(e.startswith("numbers:") and "3458" in e for e in errs), errs)

    def test_force_with_id_retranslates_existing_en(self):
        self.assertFalse(m.needs_en(dict(VN_PLAN_POST, title_en="x")))


MP_POST = dict(VN_PLAN_POST, market_picture={
    "text": "Thị trường đã tính gần 95% khả năng tăng 25bp. Vàng đã giảm 37% từ đỉnh 5.602 về 3.530 ngày 20/11.",
    "chips": [{"k": "XAU", "v": "3.783 +0,70%", "dir": "up"}, {"k": "US10Y", "v": "5,00%", "dir": "down"}],
    "sources": [{"name": "Kitco PM – Vàng lùi (08/12)", "url": "https://www.kitco.com/x"},
                {"name": "CNBC – Vàng giao ngay", "url": "https://www.cnbc.com/quotes/XAU="}],
})
MP_EN_OK = dict(EN_PLAN_OK, market_picture_en={
    "text": "The market has priced in nearly a 95% chance of a 25bp hike. Gold is down 37% from the 5,602 peak to 3,530 on November 20.",
    "sources": ["Kitco PM – Gold slips (Dec 8)", "CNBC – Spot gold"],
})


class MarketPicture(unittest.TestCase):
    def test_market_picture_en_built_with_links_and_us_chips(self):
        self.assertEqual(m.validate_translation(MP_POST, MP_EN_OK), [])
        out = m.apply_translation(MP_POST, MP_EN_OK)
        mp = out["market_picture_en"]
        self.assertEqual(mp["sources"][0], {"name": "Kitco PM – Gold slips (Dec 8)", "url": "https://www.kitco.com/x"})
        self.assertEqual(mp["chips"][0]["v"], "3,783 +0.70%")
        self.assertEqual(mp["chips"][1]["v"], "5.00%")
        self.assertEqual(mp["chips"][0]["dir"], "up")
        self.assertEqual(MP_POST["market_picture"]["chips"][0]["v"], "3.783 +0,70%")  # VN untouched

    def test_vietnamese_style_thousands_in_market_picture_become_us_style(self):
        tr = json.loads(json.dumps(MP_EN_OK))
        tr["market_picture_en"]["text"] = "Gold traded around 3.755–3.782 and the 5,602 peak."
        out = m.apply_translation(MP_POST, tr)
        self.assertEqual(out["market_picture_en"]["text"], "Gold traded around 3,755–3,782 and the 5,602 peak.")

    def test_vietnamese_style_thousands_in_other_fields_become_us_style(self):
        tr = json.loads(json.dumps(MP_EN_OK))
        tr["sections"][1]["p"] = "BUY 3.710–3.743 | SL below 3.703 | TP 3.878–3.980"
        out = m.apply_translation(MP_POST, tr)
        self.assertEqual(out["article_en"]["sections"][1]["p"], "BUY 3,710–3,743 | SL below 3,703 | TP 3,878–3,980")

    def test_missing_market_picture_is_fine(self):
        self.assertEqual(m.validate_translation(VN_PLAN_POST, EN_PLAN_OK), [])
        self.assertNotIn("market_picture_en", m.apply_translation(VN_PLAN_POST, EN_PLAN_OK))

    def test_translation_without_market_picture_rejected(self):
        errs = m.validate_translation(MP_POST, EN_PLAN_OK)
        self.assertIn("market_picture", errs)

    def test_number_mismatch_and_vietnamese_in_market_picture_rejected(self):
        bad = json.loads(json.dumps(MP_EN_OK))
        bad["market_picture_en"]["text"] = bad["market_picture_en"]["text"].replace("5,602", "5,620")
        self.assertTrue(any(e.startswith("numbers:") and "5.602" in e or "5602" in e for e in m.validate_translation(MP_POST, bad)))
        bad2 = json.loads(json.dumps(MP_EN_OK))
        bad2["market_picture_en"]["sources"][0] = "Kitco PM – Vàng lùi (Dec 8)"
        self.assertTrue(any(e.startswith("vietnamese:") for e in m.validate_translation(MP_POST, bad2)))


class SessionLabel(unittest.TestCase):
    def test_fixed_labels_for_non_session_posts(self):
        import importlib.util, sys
        spec = importlib.util.spec_from_file_location("build_seo_t", Path(__file__).with_name("build-seo.py"))
        b = importlib.util.module_from_spec(spec); spec.loader.exec_module(b)
        t = datetime(2026, 12, 9, 11, 52, tzinfo=b.ZoneInfo("Asia/Ho_Chi_Minh"))
        self.assertEqual(b.en_session_label({"session": "Nhận định chung", "time": "11:52"}, t), "Daily Outlook")
        self.assertEqual(b.en_session_label({"session": "Tổng quan", "time": "11:52"}, t), "Market Overview")
        self.assertEqual(b.en_session_label({"session": "Phiên Á", "time": "11:52"}, t), b.et_session_label(t))

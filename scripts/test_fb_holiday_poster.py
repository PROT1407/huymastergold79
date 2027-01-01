import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import fb_extra_poster as mod
import fb_free_image

VN = dt.timezone(dt.timedelta(hours=7))

class HolidayTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "data").mkdir()
        shutil.copy(ROOT / "data/holidays.json", self.dir / "data/holidays.json")
        self.env = mock.patch.dict(os.environ, {
            "FB_EXTRA_ROOT": str(self.dir), "DRY_RUN": "0",
            "FB_PAGE_ID": "1", "FB_PAGE_ACCESS_TOKEN": "fake-token"
        })
        self.env.start()
        for k in ("FB_EXTRA_FEATURES", "FB_EXTRA_STATE"):
            os.environ.pop(k, None)
        self.set_feature(True)
        mod.save_state(mod.default_state())

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def set_feature(self, on):
        (self.dir / "data/features.json").write_text(json.dumps({
            "facebookHolidayPosts": on, "facebookExtraPosts": True, "facebookExtraImageMode": "free"
        }))

    def at(self, day="2027-01-01", hour=8):
        return dt.datetime.fromisoformat(day).replace(hour=hour, tzinfo=VN)

    def test_direct_post_and_dedupe(self):
        photo = {"id":"x", "page":"https://example.com/p", "author":"A", "source":"Wikimedia Commons", "license":"by", "license_label":"CC BY 4.0", "url":"https://example.com/a.jpg"}
        with mock.patch.object(fb_free_image, "find_photo", return_value=(photo,b"","image/jpeg")), \
             mock.patch.object(fb_free_image, "record_photo"), \
             mock.patch.object(mod, "post_to_facebook", return_value="fb123") as fb, \
             mock.patch.object(mod, "send_approval_request") as tg:
            self.assertEqual(mod.run_holiday(self.at()), 0)
            self.assertEqual(mod.run_holiday(self.at(hour=19)), 0)
        self.assertEqual(fb.call_count, 1)
        tg.assert_not_called()
        d = fb.call_args[0][0]
        self.assertEqual(d["type"], "greeting")
        self.assertIn("https://h79gold.com/", d["post_text"])
        self.assertIn("Ảnh: A / Wikimedia Commons, CC BY 4.0", d["post_text"])
        self.assertEqual(fb_free_image.topic_queries(d)[0], "new year fireworks")
        st = mod.load_state()
        self.assertEqual(st["holidays_posted"]["2027-01-01"]["fb_post_id"], "fb123")
        self.assertEqual(st["pending"], [])
        self.assertEqual(mod.count_published_today(st, self.at()), 0)

    def test_fallback_market_notice(self):
        with mock.patch.object(fb_free_image, "find_photo", return_value=None), \
             mock.patch.object(mod, "post_to_facebook", return_value="fb2") as fb:
            mod.run_holiday(self.at("2027-03-26"))
        d = fb.call_args[0][0]
        self.assertEqual(d["image_mode"], "card")
        self.assertEqual(d["holiday_type"], "market_notice")

    def test_switches_quiet_dry_and_no_holiday(self):
        with mock.patch.object(mod, "select_draft_image"), \
             mock.patch.object(mod, "post_to_facebook") as fb:
            self.set_feature(False)
            mod.run_holiday(self.at())
            self.set_feature(True)
            mod.run_holiday(dt.datetime(2027,1,1,23,30,tzinfo=VN))
            mod.run_holiday(self.at("2027-01-02"))
            with mock.patch.dict(os.environ, {"DRY_RUN":"1"}):
                mod.run_holiday(self.at())
            fb.assert_not_called()
        self.assertNotIn("2027-01-01", mod.load_state().get("holidays_posted", {}))

    def test_error_does_not_repeat(self):
        with mock.patch.object(mod, "select_draft_image", side_effect=lambda d,s: d.update(image_mode="card")), \
             mock.patch.object(mod, "post_to_facebook", side_effect=RuntimeError("timeout")) as fb:
            self.assertEqual(mod.run_holiday(self.at()), 1)
            mod.run_holiday(self.at())
        self.assertEqual(fb.call_count, 1)

    def test_calendar(self):
        hs = json.loads((ROOT/"data/holidays.json").read_text())["holidays"]
        dates = [h["date"] for h in hs]
        self.assertEqual(len(dates),len(set(dates)))
        for d in ("2027-01-01","2027-02-06","2027-03-26","2027-04-16","2027-04-30","2027-05-01","2027-09-02","2027-11-25","2027-12-25"):
            self.assertIn(d,dates)

if __name__ == "__main__":
    unittest.main()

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

    def test_telegram_approval_and_dedupe(self):
        photo = {"id":"x", "page":"https://example.com/p", "author":"A", "source":"Wikimedia Commons", "license":"by", "license_label":"CC BY 4.0", "url":"https://example.com/a.jpg"}
        with mock.patch.dict(os.environ, {"TELEGRAM_ADMIN_CHAT_ID":"777"}), \
             mock.patch.object(fb_free_image, "find_photo", return_value=(photo,b"","image/jpeg")), \
             mock.patch.object(fb_free_image, "record_photo"), \
             mock.patch.object(mod, "build_draft_image", return_value=(b"img","image/jpeg",True)), \
             mock.patch.object(mod, "tg_call", return_value={"result":{"message_id":123}}) as tg, \
             mock.patch.object(mod, "post_to_facebook", return_value="fb123") as fb:
            self.assertEqual(mod.run_holiday(self.at()), 0)
            self.assertEqual(mod.run_holiday(self.at(hour=19)), 0)
        fb.assert_not_called()
        self.assertEqual(tg.call_count, 1)
        caption = tg.call_args[0][1]["caption"]
        self.assertIn("30 phút", caption)
        buttons = tg.call_args[0][1]["reply_markup"]["inline_keyboard"][0]
        self.assertTrue(buttons[0]["callback_data"].startswith("fbx:approve:"))
        self.assertTrue(buttons[1]["callback_data"].startswith("fbx:reject:"))
        st = mod.load_state()
        d = st["pending"][0]
        self.assertEqual(d["type"], "greeting")
        self.assertIn("https://h79gold.com/", d["post_text"])
        self.assertIn("Ảnh: A / Wikimedia Commons, CC BY 4.0", d["post_text"])
        self.assertEqual(fb_free_image.topic_queries(d)[0], "new year fireworks")
        self.assertEqual(st["holidays_posted"]["2027-01-01"]["status"], "pending")
        self.assertEqual(mod.count_published_today(st, self.at()), 0)

    def admin(self):
        return mock.patch.dict(os.environ, {"TELEGRAM_ADMIN_CHAT_ID":"777"})

    def test_fallback_market_notice(self):
        with self.admin(), mock.patch.object(fb_free_image, "find_photo", return_value=None), \
             mock.patch.object(mod, "send_approval_request", return_value=123) as fb:
            mod.run_holiday(self.at("2027-03-26"))
        d = fb.call_args[0][0]
        self.assertEqual(d["image_mode"], "card")
        self.assertEqual(d["holiday_type"], "market_notice")

    def test_switches_quiet_dry_and_no_holiday(self):
        with mock.patch.object(mod, "select_draft_image"), \
             mock.patch.object(mod, "send_approval_request") as fb:
            self.set_feature(False)
            mod.run_holiday(self.at())
            self.set_feature(True)
            mod.run_holiday(dt.datetime(2027,1,1,23,30,tzinfo=VN))
            mod.run_holiday(self.at("2027-01-02"))
            with mock.patch.dict(os.environ, {"DRY_RUN":"1"}):
                mod.run_holiday(self.at())
            fb.assert_not_called()
        self.assertNotIn("2027-01-01", mod.load_state().get("holidays_posted", {}))

    def test_telegram_error_does_not_publish(self):
        with self.admin(), \
             mock.patch.object(mod, "select_draft_image", side_effect=lambda d,s: d.update(image_mode="card")), \
             mock.patch.object(mod, "send_approval_request", side_effect=RuntimeError("timeout")), \
             mock.patch.object(mod, "post_to_facebook") as fb:
            self.assertEqual(mod.run_holiday(self.at()), 1)
            fb.assert_not_called()
        self.assertEqual(mod.load_state()["pending"], [])

    def make_pending(self, day="2027-01-01", hour=8):
        with mock.patch.object(mod, "select_draft_image", side_effect=lambda d,s: d.update(image_mode="card")), \
             mock.patch.object(mod, "send_approval_request", return_value=123), \
             self.admin():
            mod.run_holiday(self.at(day,hour))
        return mod.load_state()["pending"][-1]

    def poll(self, when):
        with mock.patch.object(mod, "tg_call", return_value={"result":[]}):
            mod.run_poll(when)

    def test_greeting_30_minutes_extra_45_minutes(self):
        self.make_pending()
        start=self.at()
        st=mod.load_state()
        extra={"id":"extra1","created_at":start.isoformat(),"card_headline":"Tin","source_url":"https://example.com/news"}
        st["pending"].append(extra)
        mod.save_state(st)
        with mock.patch.object(mod,"post_to_facebook",return_value="fb") as fb, \
             mock.patch.dict(os.environ,{"FB_EXTRA_TIMEOUT_MIN":"45"}):
            self.poll(start+dt.timedelta(minutes=29))
            fb.assert_not_called()
            self.assertEqual(len(mod.load_state()["pending"]),2)
            self.poll(start+dt.timedelta(minutes=30))
            self.assertEqual(fb.call_count,1)
            self.assertEqual(fb.call_args[0][0]["type"],"greeting")
            st=mod.load_state()
            self.assertEqual([d["id"] for d in st["pending"]],["extra1"])
            self.assertEqual(st["holidays_posted"]["2027-01-01"]["status"],"auto_posted")
            self.assertEqual(mod.count_published_today(st,start),0)
            self.poll(start+dt.timedelta(minutes=44))
            self.assertEqual(fb.call_count,1)
            self.poll(start+dt.timedelta(minutes=45))
            self.assertEqual(fb.call_count,2)
            self.assertEqual(mod.load_state()["pending"],[])

    def test_greeting_quiet_hours_and_own_switch(self):
        with mock.patch.object(mod, "select_draft_image", side_effect=lambda d,s: d.update(image_mode="card")), \
             mock.patch.object(mod, "send_approval_request", return_value=123), self.admin():
            mod.run_holiday(dt.datetime(2027,1,1,23,15,tzinfo=VN))
        with mock.patch.object(mod,"post_to_facebook",return_value="fb") as fb:
            self.poll(dt.datetime(2027,1,1,23,45,tzinfo=VN))
            self.poll(dt.datetime(2027,1,2,6,29,tzinfo=VN))
            fb.assert_not_called()
            self.set_feature(False)
            self.poll(dt.datetime(2027,1,2,6,30,tzinfo=VN))
            fb.assert_not_called()
            (self.dir/"data/features.json").write_text(json.dumps({"facebookHolidayPosts":True,"facebookExtraPosts":False}))
            self.poll(dt.datetime(2027,1,2,6,30,tzinfo=VN))
            self.assertEqual(fb.call_count,1)

    def decision(self, action):
        d=self.make_pending()
        update={"update_id":1,"callback_query":{"id":"cb","data":f"fbx:{action}:{d['id']}","from":{"id":777},"message":{"chat":{"id":777}}}}
        with self.admin(), mock.patch.object(mod,"tg_call",side_effect=lambda method,*a,**k: {"result":[update]} if method=="getUpdates" else {"result":{}}), \
             mock.patch.object(mod,"post_to_facebook",return_value="manual") as fb:
            mod.run_poll(self.at()+dt.timedelta(minutes=5))
        return fb

    def test_manual_approval_and_rejection(self):
        fb=self.decision("approve")
        self.assertEqual(fb.call_count,1)
        self.assertEqual(mod.load_state()["holidays_posted"]["2027-01-01"]["status"],"posted")

    def test_manual_rejection(self):
        fb=self.decision("reject")
        fb.assert_not_called()
        st=mod.load_state()
        self.assertEqual(st["pending"],[])
        self.assertEqual(st["holidays_posted"]["2027-01-01"]["status"],"rejected")

    def test_calendar(self):
        hs = json.loads((ROOT/"data/holidays.json").read_text())["holidays"]
        dates = [h["date"] for h in hs]
        self.assertEqual(len(dates),len(set(dates)))
        for d in ("2027-01-01","2027-02-06","2027-03-26","2027-04-16","2027-04-30","2027-05-01","2027-09-02","2027-11-25","2027-12-25"):
            self.assertIn(d,dates)

if __name__ == "__main__":
    unittest.main()

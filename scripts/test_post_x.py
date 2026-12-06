#!/usr/bin/env python3
"""Unit tests for scripts/post-x.py. Mocks HTTP — never posts to a real X account."""
import datetime as dt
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
VN_TZ = dt.timezone(dt.timedelta(hours=7))


def load_mod():
    spec = importlib.util.spec_from_file_location("postx", ROOT / "scripts" / "post-x.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def fresh_stamp():
    now = dt.datetime.now(VN_TZ)
    return now.strftime("%Y-%m-%d"), now.strftime("%H:%M"), f"{now.strftime('%Y-%m-%d')}-tong-quan-1152"


def sample(lang_extra=True):
    date, time, sid = fresh_stamp()
    s = {
        "id": sid,
        "date": date,
        "time": time,
        "session": "Tổng quan",
        "headline": "NHẬN ĐỊNH NHANH",
        "title": "NHẬN ĐỊNH NHANH",
        "title_en": "QUICK MARKET INSIGHT",
        "headline_en": "QUICK MARKET INSIGHT",
        "url": f"bai/{date}-nhan-dinh-vang-tong-quan-1152.html",
        "url_en": f"en/posts/{date}-gold-plan-outlook-1152.html",
        "summary": {
            "trendText": "VANG TEST 3770-3715",
            "trendText_en": "GOLD TEST 3770-3715",
        },
        "telegram_send": True,
    }
    if not lang_extra:
        s.pop("title_en")
        s.pop("headline_en")
        s.pop("url_en")
        s["vi_only"] = True
    return s


class XBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.td = Path(self.tmp.name)
        (self.td / "data").mkdir()
        (self.td / "en" / "posts").mkdir(parents=True)
        (self.td / "bai").mkdir()
        self.post = sample()
        date = self.post["date"]
        (self.td / f"en/posts/{date}-gold-plan-outlook-1152.html").write_text("<html></html>", encoding="utf-8")
        (self.td / f"bai/{date}-nhan-dinh-vang-tong-quan-1152.html").write_text("<html></html>", encoding="utf-8")
        self.features_path = self.td / "data/features.json"
        self.data_path = self.td / "data/strategies.json"
        self.sent_path = self.td / "data/x-sent.json"
        self.write_feat(xEnPost=False, xPostLang="en")
        self.write_data([self.post])
        self.sent_path.write_text("{}\n", encoding="utf-8")
        self.m = load_mod()
        self.m.ROOT = self.td
        self.m.DATA = self.data_path
        self.m.FEATURES = self.features_path
        self.m.SENT = self.sent_path
        self.m.DRY = False
        self.m.TG.ROOT = self.td
        self.m.TG.DATA = self.data_path
        self.m.TG.FEATURES = self.features_path
        self.posted = []

        def fake_post(text):
            self.posted.append(text)
            return "111222333"

        self.m.post_tweet = fake_post
        os.environ["X_NO_WAIT"] = "1"
        os.environ["X_NO_COMMIT"] = "1"
        os.environ["TG_NO_WAIT"] = "1"
        os.environ["TG_NO_COMMIT"] = "1"
        os.environ["TG_ASSUME_EN"] = "1"
        for k in self.m.SECRET_NAMES:
            os.environ[k] = "test-secret-value"

    def tearDown(self):
        for k in ("X_NO_WAIT", "X_NO_COMMIT", "TG_NO_WAIT", "TG_NO_COMMIT", "TG_ASSUME_EN", "DRY_RUN",
                  "X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET"):
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def write_feat(self, **kw):
        feat = {"xEnPost": False, "xPostLang": "en"}
        feat.update(kw)
        self.features_path.write_text(json.dumps(feat, ensure_ascii=False), encoding="utf-8")

    def write_data(self, items):
        self.data_path.write_text(json.dumps({"strategies": items}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    def run_main(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.m.main()
        return rc, buf.getvalue()


class TextBuild(XBase):
    def test_en_text_from_summary_and_hashtags(self):
        url = "https://h79gold.com/" + self.post["url_en"]
        txt = self.m.compose(self.post, "en", url)
        self.assertIn("GOLD TEST 3770-3715", txt)
        self.assertIn(url, txt)
        self.assertIn("#XAUUSD #Gold", txt)
        self.assertNotIn("#Vàng", txt)
        self.assertNotIn("3999", txt)
        self.assertLessEqual(self.m.x_len(txt), 280)
        # generic title is not used when a real summary exists
        self.assertNotIn("QUICK MARKET INSIGHT", txt)

    def test_vi_text_from_summary_and_hashtags(self):
        url = "https://h79gold.com/" + self.post["url"]
        txt = self.m.compose(self.post, "vi", url)
        self.assertIn("VANG TEST 3770-3715", txt)
        self.assertIn(url, txt)
        self.assertIn("#XAUUSD #Vàng", txt)
        self.assertNotIn("#Gold", txt)
        self.assertNotIn("en/posts/", txt)
        self.assertNotIn("3999", txt)
        self.assertLessEqual(self.m.x_len(txt), 280)

    def test_specific_title_used_over_summary(self):
        s = dict(self.post, headline_en="Gold likely to retest 3,745 before pulling back", title_en="Gold likely to retest 3,745 before pulling back")
        url = "https://h79gold.com/" + s["url_en"]
        txt = self.m.compose(s, "en", url)
        self.assertIn("Gold likely to retest 3,745 before pulling back", txt)
        self.assertNotIn("GOLD TEST", txt)
        self.assertIn("3,745", txt)

    def test_280_char_limit_truncates_hook_keeps_url_and_tags(self):
        long_title = "Gold holds " + ("zone 3770-3715 and then " * 20) + "before a pullback"
        s = dict(self.post, headline_en=long_title, title_en=long_title)
        url = "https://h79gold.com/" + s["url_en"]
        txt = self.m.compose(s, "en", url)
        self.assertLessEqual(self.m.x_len(txt), 280)
        self.assertIn(url, txt)
        self.assertIn("#XAUUSD #Gold", txt)
        self.assertIn("…", txt)
        self.assertTrue(len(txt) < len(long_title) + 80)

    def test_url_counts_as_23(self):
        url = "https://h79gold.com/en/posts/2026-12-04-gold-plan-outlook-1152.html"
        self.assertEqual(self.m.x_len(url), 23)
        self.assertEqual(self.m.x_len("Hi " + url), 26)

    def test_private_terms_stripped(self):
        s = dict(self.post, headline_en="Watch BB90 and MA34 then MA89 at 3770", title_en="Watch BB90 and MA34 then MA89 at 3770")
        s["summary"] = {"trendText_en": ""}
        txt = self.m.compose(s, "en", "https://h79gold.com/" + s["url_en"])
        self.assertNotIn("BB90", txt)
        self.assertNotIn("MA34", txt)
        self.assertNotIn("MA89", txt)
        self.assertIn("3770", txt)


class SwitchSecretsDedupe(XBase):
    def test_switch_off_does_not_post(self):
        self.write_feat(xEnPost=False, xPostLang="en")
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("xEnPost đang tắt", out)
        self.assertEqual(self.posted, [])
        self.assertEqual(json.loads(self.sent_path.read_text(encoding="utf-8")), {})

    def test_missing_secrets_skips_quietly(self):
        self.write_feat(xEnPost=True, xPostLang="en")
        for k in self.m.SECRET_NAMES:
            os.environ.pop(k, None)
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertIn("thiếu mã X", out)
        self.assertEqual(self.posted, [])
        self.assertEqual(json.loads(self.sent_path.read_text(encoding="utf-8")), {})

    def test_dedupe_skips_already_sent(self):
        self.write_feat(xEnPost=True, xPostLang="en")
        self.sent_path.write_text(json.dumps({self.post["id"]: {"id": "999", "at": "2026-12-06T10:00:00+07:00", "lang": "en"}}), encoding="utf-8")
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.posted, [])
        self.assertIn("Bài chờ đăng X (en): 0", out)
        self.assertEqual(json.loads(self.sent_path.read_text(encoding="utf-8"))[self.post["id"]]["id"], "999")

    def test_en_posts_and_records(self):
        self.write_feat(xEnPost=True, xPostLang="en")
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("GOLD TEST 3770-3715", self.posted[0])
        self.assertIn("en/posts/", self.posted[0])
        self.assertIn("#Gold", self.posted[0])
        sent = json.loads(self.sent_path.read_text(encoding="utf-8"))
        self.assertEqual(sent[self.post["id"]]["id"], "111222333")
        self.assertEqual(sent[self.post["id"]]["lang"], "en")
        self.assertIn("đã đăng X", out)

    def test_vi_posts_ticked_telegram_only(self):
        self.write_feat(xEnPost=True, xPostLang="vi")
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("VANG TEST 3770-3715", self.posted[0])
        self.assertIn("/bai/", self.posted[0])
        self.assertIn("#Vàng", self.posted[0])
        sent = json.loads(self.sent_path.read_text(encoding="utf-8"))
        self.assertEqual(sent[self.post["id"]]["lang"], "vi")

    def test_vi_skips_unticked_posts(self):
        self.write_feat(xEnPost=True, xPostLang="vi")
        p = dict(self.post)
        p.pop("telegram_send", None)
        p.pop("telegram_sent", None)
        self.write_data([p])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.posted, [])
        self.assertIn("Bài chờ đăng X (vi): 0", out)

    def test_vi_accepts_already_telegram_sent(self):
        self.write_feat(xEnPost=True, xPostLang="vi")
        p = dict(self.post)
        p.pop("telegram_send", None)
        p["telegram_sent"] = {"at": "2026-12-06T12:00:00+07:00", "chat": "-1001396622973", "msgs": {"vi": 1}}
        self.write_data([p])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("#Vàng", self.posted[0])

    def test_default_lang_is_en(self):
        self.write_feat(xEnPost=True)  # no xPostLang key
        self.assertEqual(self.m.post_lang(), "en")
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.posted), 1)
        self.assertIn("#Gold", self.posted[0])

    def test_en_skips_without_en_page(self):
        self.write_feat(xEnPost=True, xPostLang="en")
        p = sample(lang_extra=False)
        self.write_data([p])
        rc, out = self.run_main()
        self.assertEqual(rc, 0)
        self.assertEqual(self.posted, [])


class OauthAndAdmin(XBase):
    def test_oauth_header_is_stable_and_does_not_embed_json_body(self):
        hdr = self.m.oauth1_header(
            "POST", "https://api.x.com/2/tweets",
            "ck", "cs", "at", "as",
            nonce="nonce1", timestamp="1000",
        )
        again = self.m.oauth1_header(
            "POST", "https://api.x.com/2/tweets",
            "ck", "cs", "at", "as",
            nonce="nonce1", timestamp="1000",
        )
        self.assertEqual(hdr, again)
        self.assertTrue(hdr.startswith("OAuth "))
        self.assertIn('oauth_consumer_key="ck"', hdr)
        self.assertIn('oauth_token="at"', hdr)
        self.assertIn("oauth_signature=", hdr)
        # JSON body is not a signing parameter
        self.assertNotIn("text=", hdr)

    def test_admin_has_switch_and_language_dropdown(self):
        html = (ROOT / "h79-admin.html").read_text(encoding="utf-8")
        self.assertIn("key: 'xEnPost'", html)
        self.assertIn("Tự đăng bài lên X", html)
        self.assertIn("Ngôn ngữ đăng lên X", html)
        self.assertIn("Bản tiếng Anh (quốc tế)", html)
        self.assertIn("Bản tiếng Việt", html)
        self.assertIn("xPostLang", html)
        feat = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))
        self.assertIs(feat.get("xEnPost"), False)
        self.assertEqual(feat.get("xPostLang"), "en")

    def test_workflows_call_script(self):
        auto = (ROOT / ".github/workflows/auto-en-analysis.yml").read_text(encoding="utf-8")
        build = (ROOT / ".github/workflows/build-seo.yml").read_text(encoding="utf-8")
        self.assertIn("scripts/post-x.py", auto)
        self.assertIn("scripts/post-x.py", build)
        self.assertIn("X_API_KEY", auto)
        self.assertIn("X_API_SECRET", auto)
        self.assertIn("X_ACCESS_TOKEN", auto)
        self.assertIn("X_ACCESS_SECRET", auto)
        self.assertIn("xEnPost", build)


if __name__ == "__main__":
    unittest.main()

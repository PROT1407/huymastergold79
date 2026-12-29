#!/usr/bin/env python3
"""Unit tests for scripts/post-facebook.py. Mocks HTTP — never posts to a real Facebook Page."""
import datetime as dt
import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
VN_TZ = dt.timezone(dt.timedelta(hours=7))


def load_mod():
    spec = importlib.util.spec_from_file_location("postfb", ROOT / "scripts" / "post-facebook.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def stamp(hours_ago=0):
    t = dt.datetime.now(VN_TZ) - dt.timedelta(hours=hours_ago)
    return t.strftime("%Y-%m-%d"), t.strftime("%H:%M")


def analysis(session="Phiên Âu", hours_ago=1, sid=None, **extra):
    date, time = stamp(hours_ago)
    s = {
        "id": sid or f"{date}-test-{time.replace(':', '')}",
        "date": date,
        "time": time,
        "session": session,
        "headline": "Vàng đi ngang trước tin Mỹ",
        "title": "Vàng đi ngang trước tin Mỹ",
        "url": f"bai/{date}-nhan-dinh-vang-phien-au.html",
        "summary": {
            "sell": {"zone": "3.610 – 3.620", "sl": "3.632", "tp": "3.590 → 3.575"},
            "buy": {"zone": "3.560 – 3.570", "sl": "dưới 3.550", "tp": "3.585"},
        },
    }
    s.update(extra)
    return s


def story(slug, title="Vàng lùi khi USD mạnh lên", **extra):
    it = {"date": slug[:10], "slug": slug, "title": title,
          "summary": "Giá vàng giảm nhẹ. USD tăng. Câu thứ ba không lấy.",
          "reason": "Ngắn hạn: USD mạnh gây áp lực. Dài hạn: nhu cầu trú ẩn còn."}
    it.update(extra)
    return it


class FakeResp:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return json.dumps(self.payload).encode()


class FBBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.td = Path(self.tmp.name)
        (self.td / "data").mkdir()
        self.features = self.td / "data/features.json"
        self.data = self.td / "data/strategies.json"
        self.macro = self.td / "data/macro-news.json"
        self.sent = self.td / "data/facebook-sent.json"
        self.m = load_mod()
        self.m.ROOT = self.td
        self.m.FEATURES = self.features
        self.m.DATA = self.data
        self.m.MACRO = self.macro
        self.m.SENT = self.sent
        self.calls = []
        self.fail = None

        def fake_post(message, link):
            self.calls.append((message, link))
            if self.fail:
                raise RuntimeError(self.fail)
            return f"123_{len(self.calls)}"

        self.fake_post = fake_post
        self.env = mock.patch.dict(os.environ, {
            "FB_PAGE_ID": "999", "FB_PAGE_ACCESS_TOKEN": "tok-secret-value",
            "FB_NO_WAIT": "1", "FB_NO_COMMIT": "1", "TG_NO_WAIT": "1",
        })
        self.env.start()
        os.environ.pop("DRY_RUN", None)
        self.feat(True)
        self.write_data([])
        self.macro.write_text(json.dumps({"items": []}), encoding="utf-8")

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def feat(self, on):
        self.features.write_text(json.dumps({"facebookAutoPost": on}), encoding="utf-8")

    def write_data(self, items):
        self.data.write_text(json.dumps({"strategies": items}, ensure_ascii=False), encoding="utf-8")

    def run_analyses(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.m.run_analyses(post=self.fake_post)
        return rc, buf.getvalue()

    def run_macro(self, base):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.m.run_macro(post=self.fake_post, base_sha="x")
        return rc, buf.getvalue()

    def sent_json(self):
        return json.loads(self.sent.read_text(encoding="utf-8")) if self.sent.exists() else {}


class Analyses(FBBase):
    def test_switch_off_no_call(self):
        self.feat(False)
        self.write_data([analysis()])
        rc, out = self.run_analyses()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])
        self.assertFalse(self.sent.exists())

    def test_missing_secrets_no_call(self):
        os.environ.pop("FB_PAGE_ACCESS_TOKEN")
        self.write_data([analysis()])
        rc, out = self.run_analyses()
        self.assertEqual(rc, 0)
        self.assertEqual(self.calls, [])
        self.assertIn("thiếu FB_PAGE_ID", out)
        self.assertFalse(self.sent.exists())

    def test_posts_sessions_and_general_once_with_plain_url(self):
        a = analysis("Phiên Á", sid="a1")
        b = analysis("Nhận định chung", sid="b1")
        c = analysis("Phiên Mỹ", sid="c1")
        self.write_data([a, b, c])
        rc, out = self.run_analyses()
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.calls), 3)
        msg, link = self.calls[0]
        self.assertEqual(link, "https://h79gold.com/" + a["url"])
        self.assertEqual(msg, "Vàng đi ngang trước tin Mỹ\nBÁN 3.610 – 3.620 | SL 3.632 | TP 3.590 → 3.575\n"
                              "MUA 3.560 – 3.570 | SL dưới 3.550 | TP 3.585\n" + link)
        self.assertNotIn("](", msg)
        self.assertNotIn("Zalo", msg)
        self.assertEqual(set(self.sent_json()["analyses"]), {"a1", "b1", "c1"})
        self.run_analyses()
        self.assertEqual(len(self.calls), 3, "không đăng lại bài đã đăng")

    def test_old_and_other_types_not_posted(self):
        old = analysis("Phiên Âu", hours_ago=80, sid="old")
        weekly = analysis("Tổng hợp tin vàng tuần qua", sid="w", news=True)
        overview = analysis("Tổng quan", sid="tq")
        night = analysis("Phiên đêm", sid="dem")
        self.write_data([old, weekly, overview, night])
        self.run_analyses()
        self.assertEqual(self.calls, [])

    def test_api_error_not_marked_and_exit_zero(self):
        self.write_data([analysis(sid="e1")])
        self.fail = "Facebook HTTP 400: bad"
        rc, out = self.run_analyses()
        self.assertEqual(rc, 0)
        self.assertIn("LỖI đăng Facebook", out)
        self.assertEqual(self.sent_json().get("analyses", {}), {})

    def test_private_indicators_removed(self):
        s = analysis(sid="p1", headline="Vàng trên BB90 và MA34")
        self.write_data([s])
        self.run_analyses()
        self.assertNotRegex(self.calls[0][0], r"BB\s*90|MA\s*34")


class Macro(FBBase):
    def setUp(self):
        super().setUp()
        self.base = [story("2026-12-28-cu")]
        self.patch = mock.patch.object(self.m, "base_items", lambda sha: None if not sha else self.base)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        super().tearDown()

    def set_macro(self, items):
        self.macro.write_text(json.dumps({"items": items}, ensure_ascii=False), encoding="utf-8")

    def test_switch_off_and_missing_secret(self):
        self.set_macro([story("2026-12-29-moi")] + self.base)
        self.feat(False)
        self.run_macro("x")
        self.feat(True)
        os.environ["FB_PAGE_ID"] = ""
        self.run_macro("x")
        self.assertEqual(self.calls, [])

    def test_new_item_posts_story_format_once(self):
        new = story("2026-12-29-moi")
        self.set_macro([new] + self.base)
        rc, out = self.run_macro("x")
        self.assertEqual(rc, 0)
        self.assertEqual(len(self.calls), 1)
        msg, link = self.calls[0]
        self.assertEqual(link, "https://h79gold.com/tin/2026-12-29-moi.html")
        self.assertEqual(msg, "Vàng lùi khi USD mạnh lên\n\nGiá vàng giảm nhẹ. USD tăng.\n\n"
                              "Tác động tới vàng: Ngắn hạn: USD mạnh gây áp lực.\n\n" + link)
        self.assertNotIn("Zalo", msg)
        self.assertIn("2026-12-29-moi", self.sent_json()["macro"]["ids"])
        self.run_macro("x")
        self.assertEqual(len(self.calls), 1)

    def test_no_base_sha_posts_nothing(self):
        self.set_macro([story("2026-12-29-moi")] + self.base)
        buf = io.StringIO()
        with redirect_stdout(buf):
            self.m.run_macro(post=self.fake_post, base_sha="")
        self.assertEqual(self.calls, [])

    def test_old_board_not_backfilled(self):
        self.base = [story("2026-12-29-moi")] + self.base
        self.set_macro(self.base)
        self.run_macro("x")
        self.assertEqual(self.calls, [])

    def test_error_continues_and_marks_only_success(self):
        n1, n2 = story("2026-12-29-mot", title="Tin một"), story("2026-12-29-hai", title="Tin hai")
        self.set_macro([n1, n2] + self.base)
        seq = []

        def flaky(message, link):
            seq.append(link)
            if len(seq) == 1:
                raise RuntimeError("Facebook HTTP 500")
            return "ok"

        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.m.run_macro(post=flaky, base_sha="x")
        self.assertEqual(rc, 0)
        self.assertEqual(len(seq), 2)
        self.assertEqual(len(self.sent_json()["macro"]["ids"]), 1)


class GraphCall(FBBase):
    def test_request_shape_and_token_not_logged(self):
        seen = {}

        def fake_urlopen(req, timeout=0):
            seen["url"] = req.full_url
            seen["data"] = req.data.decode()
            seen["method"] = req.get_method()
            return FakeResp({"id": "999_1"})

        with mock.patch("urllib.request.urlopen", fake_urlopen):
            pid = self.m.fb_post("Xin chào\nhttps://h79gold.com/x.html", "https://h79gold.com/x.html")
        self.assertEqual(pid, "999_1")
        self.assertEqual(seen["url"], "https://graph.facebook.com/v21.0/999/feed")
        self.assertEqual(seen["method"], "POST")
        self.assertIn("access_token=tok-secret-value", seen["data"])
        self.assertIn("link=", seen["data"])

        def bad(req, timeout=0):
            raise urllib.error.HTTPError(req.full_url, 400, "Bad", {}, io.BytesIO(
                json.dumps({"error": {"message": "Invalid token tok-secret-value", "code": 190}}).encode()))

        with mock.patch("urllib.request.urlopen", bad):
            with self.assertRaises(RuntimeError) as cm:
                self.m.fb_post("a", "https://h79gold.com/x.html")
        self.assertNotIn("tok-secret-value", str(cm.exception))
        self.assertIn("Invalid token", str(cm.exception))


class RepoWiring(unittest.TestCase):
    def test_feature_default_off_and_admin_row(self):
        f = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))
        self.assertIs(f.get("facebookAutoPost"), False)
        html = (ROOT / "h79-admin.html").read_text(encoding="utf-8")
        self.assertIn("key: 'facebookAutoPost'", html)
        self.assertIn("Tự đăng bài lên Facebook (Fanpage)", html)

    def test_workflows_wired(self):
        for wf in ("build-seo.yml", "auto-en-analysis.yml"):
            t = (ROOT / ".github/workflows" / wf).read_text(encoding="utf-8")
            self.assertIn("scripts/post-facebook.py", t, wf)
            self.assertIn("secrets.FB_PAGE_ACCESS_TOKEN", t, wf)
        for wf in ("h79-publish.yml", "macro-data-draft.yml"):
            t = (ROOT / ".github/workflows" / wf).read_text(encoding="utf-8")
            self.assertIn("scripts/post-facebook.py --macro", t, wf)
            self.assertIn("secrets.FB_PAGE_ID", t, wf)


if __name__ == "__main__":
    unittest.main()

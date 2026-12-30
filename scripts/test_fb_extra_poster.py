#!/usr/bin/env python3
"""Unit tests for scripts/fb_extra_poster.py & scripts/fb_card_image.py.
Mocks all network calls — never sends to real Telegram, Facebook, or Gemini.
"""
import datetime as dt
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import fb_card_image
import fb_extra_poster as mod

VN_TZ = dt.timezone(dt.timedelta(hours=7))


class TestFbExtraPoster(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.features = self.dir / "features.json"
        self.macro = self.dir / "macro-news.json"
        self.state = self.dir / "fb-extra-state.json"
        self._write(self.features, {"facebookExtraPosts": True, "facebookExtraMaxPerDay": 4})
        self._write(self.macro, {"items": []})
        self._write(self.state, mod.default_state())
        self.env_patch = mock.patch.dict(os.environ, {
            "FB_EXTRA_ROOT": str(self.dir),
            "FB_EXTRA_FEATURES": str(self.features),
            "FB_EXTRA_MACRO": str(self.macro),
            "FB_EXTRA_STATE": str(self.state),
            "FB_EXTRA_TIMEOUT_MIN": "45",
            "FB_PAGE_ID": "1290574654149421",
            "FB_PAGE_ACCESS_TOKEN": "EAA_FAKE_SUPER_SECRET_TOKEN_1234567890",
            "TELEGRAM_BOT_TOKEN": "12345678:AABBCCDD_FAKE_TG_SECRET_TOKEN",
            "TELEGRAM_ADMIN_CHAT_ID": "777888999",
            "GEMINI_API_KEY": "AIzaSyFAKE_GEMINI_SECRET_KEY_987654321",
            "DRY_RUN": "0",
        }, clear=False)
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.tmp.cleanup()

    def _write(self, path: Path, obj):
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

    def _sample_draft(self, did="d1", created_iso="2026-12-30T10:00:00+07:00"):
        return {
            "id": did,
            "status": "pending",
            "created_at": created_iso,
            "vn_date": "2026-12-30",
            "category": "ĐỊA CHÍNH TRỊ",
            "card_headline": "Căng thẳng Trung Đông leo thang, dòng tiền trú ẩn chú ý vàng",
            "card_subtitle": "Nhà đầu tư theo sát rủi ro địa chính trị và giá dầu trong phiên tới.",
            "post_text": "Căng thẳng địa chính trị mới tại Trung Đông khiến thị trường thận trọng.\n\nNguồn: BBC World – https://www.bbc.com/news/world-test-1\n\nTheo dõi thêm tại https://h79gold.com/\n#VangTheGioi #XAUUSD #H79Gold",
            "source_name": "BBC World",
            "source_url": "https://www.bbc.com/news/world-test-1",
            "source_title": "Middle East tensions rise amid oil supply fears",
            "tg_chat_id": "777888999",
            "tg_message_id": 101,
        }

    # 1. Switch off = strict no-op
    def test_switch_off_is_noop(self):
        self._write(self.features, {"facebookExtraPosts": False})
        with mock.patch.object(mod, "fetch_candidates") as m_fetch, \
             mock.patch.object(mod, "tg_call") as m_tg, \
             mock.patch.object(mod, "post_to_facebook") as m_fb:
            rc1 = mod.run_draft(now=dt.datetime(2026, 12, 30, 10, 0, tzinfo=VN_TZ))
            rc2 = mod.run_poll(now=dt.datetime(2026, 12, 30, 11, 0, tzinfo=VN_TZ))
        self.assertEqual(rc1, 0)
        self.assertEqual(rc2, 0)
        m_fetch.assert_not_called()
        m_tg.assert_not_called()
        m_fb.assert_not_called()

    # 2. Quiet hours (23:30 - 06:30 VN)
    def test_quiet_hours_blocks_draft_and_autopost(self):
        self.assertTrue(mod.is_quiet_hours(dt.datetime(2026, 12, 30, 23, 30, tzinfo=VN_TZ)))
        self.assertTrue(mod.is_quiet_hours(dt.datetime(2026, 12, 31, 2, 15, tzinfo=VN_TZ)))
        self.assertTrue(mod.is_quiet_hours(dt.datetime(2026, 12, 31, 6, 29, tzinfo=VN_TZ)))
        self.assertFalse(mod.is_quiet_hours(dt.datetime(2026, 12, 31, 6, 30, tzinfo=VN_TZ)))
        self.assertFalse(mod.is_quiet_hours(dt.datetime(2026, 12, 30, 23, 29, tzinfo=VN_TZ)))

        st = mod.default_state()
        st["pending"].append(self._sample_draft("q1", created_iso="2026-12-30T22:40:00+07:00"))
        self._write(self.state, st)

        with mock.patch.object(mod, "tg_call", return_value={"ok": True, "result": []}), \
             mock.patch.object(mod, "post_to_facebook") as m_fb, \
             mock.patch.object(mod, "fetch_candidates") as m_fetch:
            mod.run_draft(now=dt.datetime(2026, 12, 30, 23, 45, tzinfo=VN_TZ))
            mod.run_poll(now=dt.datetime(2026, 12, 30, 23, 45, tzinfo=VN_TZ))
        m_fetch.assert_not_called()
        m_fb.assert_not_called()
        after = mod.load_state()
        self.assertEqual(len(after["pending"]), 1)

    # 3. 45-minute timeout: stays pending at 44m, auto-posts at 45m
    def test_timeout_45_minutes_autopost(self):
        st = mod.default_state()
        st["pending"].append(self._sample_draft("t1", created_iso="2026-12-30T10:00:00+07:00"))
        self._write(self.state, st)

        with mock.patch.object(mod, "tg_call", return_value={"ok": True, "result": []}), \
             mock.patch.object(mod, "post_to_facebook", return_value="fb_auto_123") as m_fb:
            # At 10:44 -> still pending
            mod.run_poll(now=dt.datetime(2026, 12, 30, 10, 44, tzinfo=VN_TZ))
            m_fb.assert_not_called()
            self.assertEqual(len(mod.load_state()["pending"]), 1)

            # At 10:45 -> auto-posts
            mod.run_poll(now=dt.datetime(2026, 12, 30, 10, 45, tzinfo=VN_TZ))
            m_fb.assert_called_once()

        after = mod.load_state()
        self.assertEqual(len(after["pending"]), 0)
        self.assertEqual(after["history"][-1]["status"], "auto_posted")
        self.assertEqual(after["history"][-1]["fb_post_id"], "fb_auto_123")

    # 4. Manual approve callback -> posts immediately
    def test_manual_approve_posts_immediately(self):
        st = mod.default_state()
        st["pending"].append(self._sample_draft("a1", created_iso="2026-12-30T10:00:00+07:00"))
        self._write(self.state, st)

        updates = {"ok": True, "result": [{
            "update_id": 500,
            "callback_query": {
                "id": "cb_1",
                "data": "fbx:approve:a1",
                "message": {"chat": {"id": 777888999}},
            },
        }]}

        def fake_tg(method, payload=None, photo_bytes=None):
            if method == "getUpdates":
                return updates
            return {"ok": True, "result": {}}

        with mock.patch.object(mod, "tg_call", side_effect=fake_tg), \
             mock.patch.object(mod, "post_to_facebook", return_value="fb_ok_99") as m_fb:
            mod.run_poll(now=dt.datetime(2026, 12, 30, 10, 5, tzinfo=VN_TZ))
            m_fb.assert_called_once()

        after = mod.load_state()
        self.assertEqual(after["tg_offset"], 501)
        self.assertEqual(len(after["pending"]), 0)
        self.assertEqual(after["history"][-1]["status"], "posted")
        self.assertEqual(after["history"][-1]["fb_post_id"], "fb_ok_99")

    # 5. Manual reject callback -> discards & keeps in dedupe
    def test_manual_reject_discards_and_dedupes(self):
        st = mod.default_state()
        st["pending"].append(self._sample_draft("r1", created_iso="2026-12-30T10:00:00+07:00"))
        self._write(self.state, st)

        updates = {"ok": True, "result": [{
            "update_id": 600,
            "callback_query": {
                "id": "cb_2",
                "data": "fbx:reject:r1",
                "message": {"chat": {"id": 777888999}},
            },
        }]}

        def fake_tg(method, payload=None, photo_bytes=None):
            return updates if method == "getUpdates" else {"ok": True, "result": {}}

        with mock.patch.object(mod, "tg_call", side_effect=fake_tg), \
             mock.patch.object(mod, "post_to_facebook") as m_fb:
            mod.run_poll(now=dt.datetime(2026, 12, 30, 10, 8, tzinfo=VN_TZ))
            m_fb.assert_not_called()

        after = mod.load_state()
        self.assertEqual(len(after["pending"]), 0)
        self.assertEqual(after["history"][-1]["status"], "rejected")
        self.assertTrue(mod.is_duplicate_story("https://www.bbc.com/news/world-test-1", "Middle East tensions rise amid oil supply fears", after, set(), []))

    # 6. Deduplication against web macro-news.json and previous extra posts
    def test_dedupe_against_web_board_and_state(self):
        self._write(self.macro, {
            "items": [{
                "title": "OPEC+ giữ nguyên sản lượng dầu thô giữa căng thẳng Trung Đông",
                "title_en": "OPEC+ holds crude oil output steady amid Middle East tensions",
                "source_url": "https://www.cnbc.com/2026/12/30/opec-output.html?utm_source=rss",
            }]
        })
        web_urls, web_titles = mod.load_web_macro_seen()
        st = mod.default_state()
        # Same URL with different query param -> duplicate
        self.assertTrue(mod.is_duplicate_story("https://cnbc.com/2026/12/30/opec-output.html?fbclid=xyz", "Completely different title", st, web_urls, web_titles))
        # Similar title -> duplicate
        self.assertTrue(mod.is_duplicate_story("https://reuters.com/new-link", "OPEC+ holds crude oil output steady amid Middle East tensions today", st, web_urls, web_titles))
        # Fresh unrelated story -> not duplicate
        self.assertFalse(mod.is_duplicate_story("https://www.bbc.com/news/pboc-reserves", "China central bank adds bullion reserves for tenth straight month", st, web_urls, web_titles))

    # 7. Per-day cap enforcement
    def test_daily_cap_stops_extra_drafts(self):
        self._write(self.features, {"facebookExtraPosts": True, "facebookExtraMaxPerDay": 2})
        st = mod.default_state()
        st["history"] = [
            {"id": "h1", "status": "posted", "vn_date": "2026-12-30"},
            {"id": "h2", "status": "auto_posted", "vn_date": "2026-12-30"},
        ]
        self._write(self.state, st)

        with mock.patch.object(mod, "fetch_candidates") as m_fetch:
            mod.run_draft(now=dt.datetime(2026, 12, 30, 17, 0, tzinfo=VN_TZ))
        m_fetch.assert_not_called()

    # 8. Token redaction in logs and error strings
    def test_token_redaction(self):
        raw = (
            "Error with EAA_FAKE_SUPER_SECRET_TOKEN_1234567890 and "
            "https://api.telegram.org/bot12345678:AABBCCDD_FAKE_TG_SECRET_TOKEN/sendPhoto "
            "and key=AIzaSyFAKE_GEMINI_SECRET_KEY_987654321"
        )
        red = mod.redact_secrets(raw)
        self.assertNotIn("EAA_FAKE_SUPER_SECRET_TOKEN_1234567890", red)
        self.assertNotIn("AABBCCDD_FAKE_TG_SECRET_TOKEN", red)
        self.assertNotIn("AIzaSyFAKE_GEMINI_SECRET_KEY_987654321", red)
        self.assertIn("[REDACTED]", red)

    # 9. /start private chat capture
    def test_start_captures_admin_chat_id(self):
        with mock.patch.dict(os.environ, {"TELEGRAM_ADMIN_CHAT_ID": ""}):
            updates = {"ok": True, "result": [{
                "update_id": 700,
                "message": {"text": "/start", "chat": {"id": 5551234, "type": "private"}},
            }]}
            sent = []
            def fake_tg(method, payload=None, photo_bytes=None):
                if method == "getUpdates":
                    return updates
                if method == "getChatAdministrators":
                    return {"ok": True, "result": [{"status": "creator", "user": {"id": 5551234}}]}
                sent.append((method, payload))
                return {"ok": True, "result": {}}
            with mock.patch.object(mod, "tg_call", side_effect=fake_tg):
                mod.run_poll(now=dt.datetime(2026, 12, 30, 12, 0, tzinfo=VN_TZ))
            st = mod.load_state()
            self.assertEqual(st["admin_chat_id"], "5551234")
            self.assertTrue(any(m == "sendMessage" for m, _ in sent))

    def test_stranger_start_cannot_replace_admin(self):
        st = mod.default_state()
        st["admin_chat_id"] = "5551234"
        self._write(self.state, st)
        updates = {"ok": True, "result": [{
            "update_id": 701,
            "message": {"text": "/start", "chat": {"id": 999, "type": "private"}, "from": {"id": 999}},
        }]}
        def fake_tg(method, payload=None, photo_bytes=None):
            if method == "getUpdates":
                return updates
            if method == "getChatAdministrators":
                return {"ok": True, "result": [{"status": "creator", "user": {"id": 5551234}}]}
            self.fail("Không được gửi tin cho người lạ")
        with mock.patch.dict(os.environ, {"TELEGRAM_ADMIN_CHAT_ID": ""}), mock.patch.object(mod, "tg_call", side_effect=fake_tg):
            mod.run_poll(now=dt.datetime(2026, 12, 30, 12, 0, tzinfo=VN_TZ))
        self.assertEqual(mod.load_state()["admin_chat_id"], "5551234")

    # 10. Anti-hallucination number verification
    def test_ungrounded_number_detection(self):
        src = "Crude oil jumped 3.5% after Red Sea shipping disruption."
        good = "Giá dầu thô tăng 3,5% sau gián đoạn vận tải Biển Đỏ, làm tăng tâm lý trú ẩn vàng."
        bad = "Giá dầu thô tăng 3,5% đẩy vàng vượt mốc 4.999 USD/oz."
        self.assertEqual(mod.ungrounded_numbers(good, src), set())
        self.assertEqual(mod.ungrounded_numbers(bad, src), {"4999"})

    # 11. Branded card image renders valid 1200x630 PNG with Vietnamese diacritics
    def test_branded_card_image_png(self):
        png = fb_card_image.render_card_bytes(
            headline="Ngân hàng trung ương toàn cầu tiếp tục gom vàng dự trữ",
            subtitle="Lực mua từ khối ngân hàng TW giữ nền hỗ trợ quan trọng cho vàng thế giới.",
            category="NGÂN HÀNG TW",
            source_name="Reuters",
            date_label="30/12/2026 · 21:00 giờ VN",
        )
        self.assertTrue(png.startswith(b"\x89PNG"))
        im = Image.open(io.BytesIO(png))
        self.assertEqual(im.size, (1200, 630))


class TestFbExtraContent(unittest.TestCase):
    def setUp(self):
        mod._RESOLVED_URLS.clear()
        self.url = "https://www.reuters.com/markets/gold-falls-2026-12-30/"
        self.candidate = {
            "title": "Gold falls as dollar firms ahead of Fed minutes",
            "summary": "Gold fell on Wednesday as the dollar strengthened. Investors are waiting for minutes from the Federal Reserve's latest meeting to assess the outlook for interest rates.",
            "url": self.url,
            "source_name": "Reuters",
        }
        self.good = {
            "skip": False,
            "picked_index": 0,
            "category": "VÀNG & USD",
            "card_headline": "Vàng giảm khi đồng USD mạnh lên",
            "card_subtitle": "Thị trường chờ biên bản họp Fed",
            "facts": "Vàng giảm hôm thứ Tư khi đồng USD mạnh lên. Nhà đầu tư đang chờ biên bản cuộc họp gần nhất của Fed.",
            "gold_line": "Nhà đầu tư vàng chờ tín hiệu lãi suất từ biên bản Fed.",
        }

    def good_run(self, *responses):
        values = [json.dumps(x, ensure_ascii=False) for x in responses]
        with mock.patch.object(mod, "_call_gemini", side_effect=values) as call:
            out = mod.draft_with_gemini([self.candidate], "fake-key")
        return out, call

    def test_banned_phrases_detected(self):
        for phrase in (
            "Mọi diễn biến mới nhất sẽ được cập nhật liên tục.",
            "Nhà đầu tư đang NÍN THỞ chờ Fed.",
            "Đây là diễn biến đáng chú ý.",
            "Tin này tác động mạnh mẽ đến vàng.",
            "Liệu vàng có phục hồi không?",
            "Mời bạn theo dõi bảng tin sát sườn.",
        ):
            with self.subTest(phrase=phrase):
                self.assertTrue(mod.banned_phrases(phrase))
        self.assertEqual(mod.banned_phrases("Vàng giảm hôm thứ Tư khi USD mạnh lên."), [])

    def test_banned_phrase_regenerates_and_formats_post(self):
        bad = dict(self.good, card_subtitle="Diễn biến đáng chú ý của vàng")
        out, call = self.good_run(bad, self.good, {"supported": True, "issues": ""})
        self.assertEqual(call.call_count, 3)
        self.assertIsNotNone(out)
        parts = out["post_text"].split("\n\n")
        self.assertEqual(parts[0], self.good["facts"])
        self.assertEqual(parts[1], self.good["gold_line"])
        self.assertEqual(parts[2], "Nguồn: Reuters – " + self.url)
        self.assertEqual(parts[3], "Bảng tin và nhận định mỗi ngày: https://h79gold.com/")
        self.assertTrue(parts[4].startswith("#"))

    def test_repeated_banned_phrases_skip_post(self):
        bad = dict(self.good, gold_line="Nhà đầu tư nín thở chờ vàng.")
        out, call = self.good_run(bad, bad, bad, bad)
        self.assertIsNone(out)
        self.assertEqual(call.call_count, 4)

    def test_unsupported_claim_rejected(self):
        bad = dict(self.good, facts="Vàng giảm sau khi quốc tế lên án các cuộc tấn công ở Cuba. Nhà đầu tư chờ Fed.")
        no = {"supported": False, "issues": "Nguồn không nói về Cuba."}
        out, call = self.good_run(bad, no, bad, no, bad, no, bad, no)
        self.assertIsNone(out)
        self.assertEqual(call.call_count, 8)

    def test_google_legacy_and_query_links(self):
        import base64
        payload = self.url.encode()
        encoded = base64.urlsafe_b64encode(b"\x08\x13\x22" + bytes([len(payload)]) + payload).decode().rstrip("=")
        with mock.patch.object(mod, "_fetch_page") as fetch:
            self.assertEqual(mod.resolve_article_url("https://news.google.com/rss/articles/" + encoded + "?oc=5"), self.url)
            self.assertEqual(
                mod.resolve_article_url("https://news.google.com/url?url=" + __import__("urllib.parse", fromlist=["quote"]).quote(self.url, safe="")),
                self.url,
            )
            self.assertEqual(mod.resolve_article_url(self.url), self.url)
            fetch.assert_not_called()

    def test_google_http_redirect(self):
        with mock.patch.object(mod, "_fetch_page", return_value=(self.url + "?utm_source=rss", "")):
            self.assertEqual(mod.resolve_article_url("https://news.google.com/rss/articles/redirect1"), self.url)

    def test_google_encoded_link_resolved_with_signature(self):
        page = '<div data-n-a-sg="signature" data-n-a-ts="1790000000"></div>'
        original = "https://www.eia.gov/todayinenergy/detail.php?id=68684"
        response = ")]}'\n\n" + json.dumps([["wrb.fr", "Fbv4je", json.dumps(["garturlres", original, 1])]])
        with mock.patch.object(mod, "_fetch_page", side_effect=[
            ("https://news.google.com/rss/articles/AU_yqLtest", page),
            ("https://news.google.com/_/DotsSplashUi/data/batchexecute", response),
        ]) as fetch:
            self.assertEqual(mod.resolve_article_url("https://news.google.com/rss/articles/AU_yqLtest?oc=5"), original)
            self.assertIn(b"signature", fetch.call_args.kwargs["data"])

    def test_unresolved_google_links_are_skipped(self):
        google = "https://news.google.com/rss/articles/unresolved?oc=5"
        good = dict(self.candidate, title="China central bank reports additional bullion purchases during November")
        bad = dict(self.candidate, url=google)
        with mock.patch.object(mod, "RSS_FEEDS", [("Google News", "https://example.com/feed")]), \
             mock.patch.object(mod, "_http_get_text", return_value=""), \
             mock.patch.object(mod, "parse_rss_xml", return_value=[bad, good]), \
             mock.patch.object(mod, "load_web_macro_seen", return_value=(set(), [])), \
             mock.patch.object(mod, "_fetch_page", return_value=(google, "<html></html>")), \
             mock.patch.object(mod, "enrich_candidate", side_effect=lambda c: c):
            out = mod.fetch_candidates(mod.default_state())
            self.assertEqual([c["url"] for c in out], [self.url])
            with mock.patch.object(mod, "_call_gemini") as call:
                self.assertIsNone(mod.draft_with_gemini([bad], "fake-key"))
                call.assert_not_called()
            with self.assertRaises(RuntimeError):
                mod.post_to_facebook({"source_url": google, "post_text": google})



if __name__ == "__main__":
    unittest.main()

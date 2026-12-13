#!/usr/bin/env python3
"""Unit tests for scripts/macro_telegram_post.py. Không gửi Telegram thật (mock), không bịa số liệu."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mtp", ROOT / "scripts" / "macro_telegram_post.py")
M = importlib.util.module_from_spec(spec); spec.loader.exec_module(M)


def it(slug, title, **kw):
    d = {"slug": slug, "date": "2026-12-13", "title": title, "summary": "", "reason": "", "slot": "sang", "published_vn": "2026-12-13 07:38"}
    d.update(kw)
    return d


OLD = it("old", "Tin cũ đã có trên bảng", published_vn="2026-12-13 00:02")
A = it("a", "Báo cáo CPI tháng 11 của Mỹ ghi nhận lạm phát hàng năm duy trì ở mức 3,7%")
B = it("b", "Fed phát tín hiệu thắt chặt, vàng chịu áp lực")
SPDR = it("s", "Quỹ SPDR Gold Trust giữ nguyên lượng nắm giữ vàng ở mức 1.034,43 tấn")


class Env:
    def __init__(self, features=True, current=(), base=(OLD,), state=None):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.feat = t / "features.json"
        self.feat.write_text(json.dumps({"telegramMacroPost": True} if features is True else ({} if features is None else {"telegramMacroPost": features})))
        self.macro = t / "macro-news.json"
        self.macro.write_text(json.dumps({"items": list(current)}))
        self.state = t / "state.json"
        if state is not None:
            self.state.write_text(json.dumps(state))
        self.base = list(base)

    def run(self, send=None, **kw):
        send = send or mock.Mock(return_value=True)
        commit = mock.Mock()
        with mock.patch.object(M, "base_items", return_value=self.base if kw.pop("has_base", True) else None):
            out = M.run(features=self.feat, macro=self.macro, state_path=self.state, base_sha="x", send=send, commit=commit, dry=kw.pop("dry", False), latest_only=False)
        return out, send, commit


class MacroTelegramTests(unittest.TestCase):
    def test_default_off_in_repo_features(self):
        j = json.loads((ROOT / "data" / "features.json").read_text(encoding="utf-8"))
        self.assertIs(j.get("telegramMacroPost"), False)

    def test_switch_off_sends_nothing(self):
        for v in (False, None):
            e = Env(features=v, current=[A, OLD])
            out, send, commit = e.run()
            self.assertIsNone(out); send.assert_not_called(); commit.assert_not_called()
            self.assertFalse(e.state.exists())

    def test_sends_only_new_items_with_url(self):
        e = Env(current=[A, B, OLD])
        out, send, commit = e.run()
        send.assert_called_once()
        self.assertIn("• " + A["title"], out); self.assertIn("• " + B["title"], out)
        self.assertNotIn(OLD["title"], out)
        self.assertIn("https://h79gold.com/tin-tuc.html", out)
        self.assertTrue(out.startswith("📰 Bảng tin vĩ mô H79 – 07:38 13/12"))
        commit.assert_called_once()
        self.assertEqual(sorted(json.loads(e.state.read_text())["ids"]), ["a", "b"])

    def test_no_spdr_and_max_four_lines(self):
        many = [it(f"n{i}", f"Tin số {i} về vàng") for i in range(6)]
        e = Env(current=[SPDR] + many + [OLD])
        out, _, _ = e.run()
        self.assertNotIn("SPDR", out)
        self.assertEqual(out.count("• "), 4)

    def test_only_spdr_new_sends_nothing(self):
        out, send, _ = Env(current=[SPDR, OLD]).run()
        self.assertIsNone(out); send.assert_not_called()

    def test_private_indicator_lines_skipped(self):
        bad = it("p", "Vàng chạm BB90 trên khung H4")
        out, _, _ = Env(current=[bad, A, OLD]).run()
        self.assertNotIn("BB90", out)

    def test_dedupe_same_board_not_sent_twice(self):
        e = Env(current=[A, B, OLD])
        out, _, _ = e.run()
        self.assertIsNotNone(out)
        out2, send2, _ = e.run()  # cùng bảng chạy lại (state đã ghi)
        self.assertIsNone(out2); send2.assert_not_called()

    def test_nothing_new_or_no_base_sends_nothing(self):
        out, send, _ = Env(current=[OLD]).run()
        self.assertIsNone(out); send.assert_not_called()
        out, send, _ = Env(current=[A, OLD]).run(has_base=False)  # thiếu BASE_SHA: không bao giờ gửi bảng cũ
        self.assertIsNone(out); send.assert_not_called()

    def test_telegram_failure_is_silent_and_not_recorded(self):
        e = Env(current=[A, OLD])
        out, send, commit = e.run(send=mock.Mock(return_value=False))
        self.assertIsNone(out); commit.assert_not_called(); self.assertFalse(e.state.exists())
        boom = mock.Mock(side_effect=RuntimeError("x"))
        out, _, _ = Env(current=[A, OLD]).run(send=boom)  # không ném lỗi
        self.assertIsNone(out)

    def test_dry_run_does_not_send_or_write(self):
        e = Env(current=[A, OLD])
        out, send, commit = e.run(dry=True)
        self.assertIn(A["title"], out); send.assert_not_called(); commit.assert_not_called()
        self.assertFalse(e.state.exists())

    def test_tg_send_posts_to_telegram_without_printing_token(self):
        resp = mock.MagicMock(); resp.__enter__.return_value.status = 200
        with mock.patch.dict(M.os.environ, {"TELEGRAM_BOT_TOKEN": "SECRET123"}), \
             mock.patch.object(M.urllib.request, "urlopen", return_value=resp) as uo, \
             mock.patch("builtins.print") as pr:
            self.assertTrue(M.tg_send("xin chào"))
        req = uo.call_args[0][0]
        self.assertIn("/sendMessage", req.full_url)
        self.assertEqual(json.loads(req.data)["chat_id"], "-1001396622973")
        self.assertNotIn("SECRET123", " ".join(str(c) for c in pr.call_args_list))

    def test_tg_send_without_token_or_on_error(self):
        with mock.patch.dict(M.os.environ, {}, clear=True):
            self.assertFalse(M.tg_send("x"))
        with mock.patch.dict(M.os.environ, {"TELEGRAM_BOT_TOKEN": "t"}), mock.patch.object(M.urllib.request, "urlopen", side_effect=OSError("down")):
            self.assertFalse(M.tg_send("x"))

    def test_shorten(self):
        self.assertTrue(len(M.shorten("từ " * 100)) <= M.MAX_LEN + 1)


if __name__ == "__main__":
    unittest.main()

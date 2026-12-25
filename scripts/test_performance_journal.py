"""Unit tests for scripts/build_performance_journal.py."""
import json
import math
import re
import statistics
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_performance_journal as bpj  # noqa: E402

VN = ZoneInfo("Asia/Saigon")
NOW = datetime(2026, 12, 25, 2, 0, tzinfo=timezone.utc)

CSV = """close_time,symbol,side,lots,open_price,close_price,pnl_usd,note,note_en
2026-07-01 10:00,XAUUSD,BUY,0.10,3300.00,3310.00,100,Chốt lời theo kế hoạch,Closed at the planned target
2026-07-02 21:30,XAUUSD,SELL,0.10,3320.00,3325.00,-50,Cắt lỗ theo mức dừng đã đặt,Closed at the preset stop
2026-07-03 15:00,XAUUSD,BUY,0.20,3310.00,3320.00,200,,
2026.07.06 09:15,XAUUSD,sell,0.10,3330.00,3340.00,-100,,
2026-07-07 20:00,XAUUSD,BUY,0.10,3300.00,3300.00,0,,
2026-07-08 20:00,,balance,,,,,
"""


def trades():
    return bpj.read_csv(CSV)


class TestCsvImport(unittest.TestCase):
    def test_reads_rows_and_skips_balance(self):
        t = trades()
        self.assertEqual(len(t), 5)
        self.assertEqual([x["side"] for x in t], ["BUY", "SELL", "BUY", "SELL", "BUY"])
        self.assertEqual(t[0]["pnl"], 100.0)

    def test_mt5_style_headers_and_semicolon(self):
        txt = ("Close Time;Symbol;Type;Volume;Open Price;Close Price;Profit;Commission;Swap\n"
               "2026.07.01 10:00:00;XAUUSD;buy;0.10;3300;3310;100;-2;-1\n"
               "2026.07.02 10:00:00;XAUUSD;sell;0.10;3310;3300;100;0;0\n"
               "2026.07.03 10:00:00;;balance;;;;500;0;0\n")
        t = bpj.read_csv(txt)
        self.assertEqual(len(t), 2)
        self.assertEqual(t[0]["pnl"], 97.0)

    def test_pnl_computed_when_missing(self):
        txt = "close_time,side,lots,open_price,close_price\n2026-07-01 10:00,SELL,0.10,3310,3300\n"
        self.assertAlmostEqual(bpj.read_csv(txt)[0]["pnl"], 100.0)

    def test_missing_column_raises(self):
        with self.assertRaises(ValueError):
            bpj.read_csv("foo,bar\n1,2\n")

    def test_time_formats_and_zones(self):
        a = bpj.parse_time("2026.07.01 10:00:00")
        self.assertEqual(a.utcoffset().total_seconds(), 7 * 3600)
        b = bpj.parse_time("2026-07-01T03:00:00Z")
        self.assertEqual(b.astimezone(VN).hour, 10)
        c = bpj.parse_time("2026-07-01 10:00", ZoneInfo("UTC"))
        self.assertEqual(c.utcoffset().total_seconds(), 0)


class TestMetrics(unittest.TestCase):
    def setUp(self):
        self.d = bpj.build(trades(), 10000.0, True, now=NOW)
        self.m = self.d["metrics"]

    def test_totals(self):
        self.assertEqual(self.m["total_trades"], 5)
        self.assertEqual(self.m["winning_trades"], 2)
        self.assertEqual(self.m["losing_trades"], 2)
        self.assertAlmostEqual(self.m["net_profit_usd"], 150.0)
        self.assertAlmostEqual(self.m["ending_balance"], 10150.0)
        self.assertAlmostEqual(self.m["total_return_pct"], 1.5)

    def test_win_rate_pf_avg(self):
        self.assertAlmostEqual(self.m["win_rate_pct"], 40.0)
        self.assertAlmostEqual(self.m["profit_factor"], 2.0)
        self.assertAlmostEqual(self.m["avg_win_usd"], 150.0)
        self.assertAlmostEqual(self.m["avg_loss_usd"], -75.0)
        self.assertAlmostEqual(self.m["expectancy_usd"], 30.0)
        self.assertAlmostEqual(self.m["best_trade_usd"], 200.0)
        self.assertAlmostEqual(self.m["worst_trade_usd"], -100.0)

    def test_equity_and_drawdown(self):
        # equity: 10000 -> 10100 -> 10050 -> 10250 -> 10150 -> 10150
        eq = [t["equity_after"] for t in self.d["trades"]]
        self.assertEqual(eq, [10100.0, 10050.0, 10250.0, 10150.0, 10150.0])
        # worst drawdown: 10050/10100 - 1 = -0.495%, and 10150/10250 - 1 = -0.9756%
        self.assertAlmostEqual(self.m["max_drawdown_pct"], round((10150 / 10250 - 1) * 100, 2))
        curve = self.d["equity_curve"]
        self.assertEqual(curve[0]["equity"], 10000.0)
        self.assertEqual(curve[-1]["equity"], 10150.0)
        times = [p["time"] for p in curve]
        self.assertEqual(times, sorted(set(times)))
        self.assertAlmostEqual(min(p["drawdown_pct"] for p in curve), self.m["max_drawdown_pct"])

    def test_trade_return_pct(self):
        self.assertAlmostEqual(self.d["trades"][0]["return_pct"], 1.0)
        self.assertAlmostEqual(self.d["trades"][1]["return_pct"], round(-50 / 10100 * 100, 2))

    def test_monthly(self):
        mr = self.d["monthly_returns"]
        self.assertEqual(len(mr), 1)
        self.assertEqual(mr[0]["year"], 2026)
        # 10:00 VN Jul 1 = 23:00 ET Jun 30, so the first trade lands in June (ET months)
        self.assertEqual(sorted(mr[0]["months"]), ["06", "07"])
        self.assertAlmostEqual(mr[0]["months"]["06"], 1.0)
        self.assertAlmostEqual(mr[0]["months"]["07"], 0.5)
        self.assertAlmostEqual(mr[0]["ytd"], 1.5)

    def test_sharpe_sortino_match_quantstats_formula(self):
        pts = []
        for t, src in zip(self.d["trades"], trades()):
            pts.append((src["close"].astimezone(bpj.ET).date(), t["equity_after"]))
        rets = bpj.daily_returns(pts, 10000.0)
        exp_sharpe = statistics.fmean(rets) / statistics.stdev(rets) * math.sqrt(252)
        dd = math.sqrt(sum(min(r, 0) ** 2 for r in rets) / len(rets))
        exp_sortino = statistics.fmean(rets) / dd * math.sqrt(252)
        self.assertAlmostEqual(self.m["sharpe"], round(exp_sharpe, 2))
        self.assertAlmostEqual(self.m["sortino"], round(exp_sortino, 2))

    def test_time_conversion_vn_to_et(self):
        t = self.d["trades"][1]  # 21:30 VN Jul 2 = 10:30 ET Jul 2 (EDT, UTC-4)
        self.assertEqual(t["close_vn"], "2026-07-02 21:30")
        self.assertEqual(t["close_et"], "2026-07-02 10:30")
        # winter: 02:00 VN Dec 10 = 14:00 ET Dec 9 (EST, UTC-5)
        w = bpj.read_csv("close_time,side,pnl_usd\n2026-12-10 02:00,BUY,10\n")
        d = bpj.build(w, now=NOW)
        self.assertEqual(d["trades"][0]["close_et"], "2026-12-09 14:00")

    def test_updated_labels(self):
        self.assertEqual(self.d["updated_vn"], "09:00 25/12/2026 (giờ VN)")
        self.assertEqual(self.d["updated_et"], "9:00 PM ET, Dec 24, 2026")

    def test_no_loss_profit_factor_is_null(self):
        w = bpj.read_csv("close_time,side,pnl_usd\n2026-07-01 10:00,BUY,10\n")
        self.assertIsNone(bpj.build(w, now=NOW)["metrics"]["profit_factor"])

    def test_empty(self):
        d = bpj.build([], now=NOW)
        self.assertEqual(d["metrics"]["total_trades"], 0)
        self.assertEqual(d["equity_curve"], [])


class TestSample(unittest.TestCase):
    def test_sample_deterministic_and_flagged(self):
        a = bpj.build(bpj.sample_trades(), now=NOW)
        b = bpj.build(bpj.sample_trades(), now=NOW)
        self.assertEqual(a, b)
        self.assertTrue(a["is_sample"])
        self.assertGreaterEqual(a["metrics"]["total_trades"], 60)
        months = {t["close_et"][:7] for t in a["trades"]}
        self.assertGreaterEqual(len(months), 6)
        self.assertTrue(all(t["symbol"] == "XAUUSD" for t in a["trades"]))
        self.assertEqual(a["account_label_en"], "Sample illustrative account")

    def test_cli_sample_and_csv(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "o.json"
            self.assertEqual(bpj.main(["--sample", "--out", str(out)]), 0)
            self.assertTrue(json.loads(out.read_text())["is_sample"])
            src = Path(td) / "h.csv"
            src.write_text(CSV, encoding="utf-8")
            self.assertEqual(bpj.main([str(src), "--out", str(out)]), 0)
            self.assertFalse(json.loads(out.read_text())["is_sample"])
            self.assertEqual(bpj.main([str(src), "--as-sample", "--out", str(out)]), 0)
            self.assertTrue(json.loads(out.read_text())["is_sample"])


VIET = re.compile("[ăâđêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ]", re.I)
BANNED = re.compile(r"vietnam|việt|sjc|vnd|giờ vn|\bvn\b|lượng|tael|hanoi|hà nội|saigon|sài gòn", re.I)


def en_strings(d):
    out = [d["updated_et"], d["account_label_en"]]
    out += [t["note_en"] for t in d["trades"]]
    return out


class TestCleanliness(unittest.TestCase):
    def test_sample_en_fields_clean(self):
        d = bpj.build(bpj.sample_trades(), now=NOW)
        for s in en_strings(d):
            self.assertFalse(VIET.search(s), s)
            self.assertFalse(BANNED.search(s), s)

    def test_csv_without_en_note_gets_english_default(self):
        t = bpj.read_csv("close_time,side,pnl_usd,note\n2026-07-01 10:00,BUY,10,Chốt lời\n")
        d = bpj.build(t, now=NOW)
        self.assertEqual(d["trades"][0]["note_en"], "Closed at the planned target")

    def test_repo_json_if_present(self):
        p = Path(__file__).resolve().parent.parent / "data" / "performance-journal.json"
        if not p.exists():
            self.skipTest("no data file")
        d = json.loads(p.read_text(encoding="utf-8"))
        for k in ("is_sample", "updated_vn", "updated_et", "account_label_vi", "account_label_en",
                  "starting_balance", "metrics", "equity_curve", "monthly_returns", "trades"):
            self.assertIn(k, d)
        for s in en_strings(d):
            self.assertFalse(VIET.search(s) or BANNED.search(s), s)


if __name__ == "__main__":
    unittest.main()

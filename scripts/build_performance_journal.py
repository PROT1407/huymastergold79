#!/usr/bin/env python3
"""H79 Performance & Trade Journal builder (QuantStats-style analytics).

Reads a closed-trade history exported from MT4 / MT5 / Myfxbook (CSV) or, with
--sample, builds a clearly labelled illustrative XAUUSD dataset, and writes
data/performance-journal.json for the hidden performance journal section on
tai-khoan-follow.html and en/copy-trading.html.

Metrics follow the QuantStats definitions, implemented with the Python standard
library so GitHub Actions needs no extra packages (the optional quantstats
package is not required):
  Total Return %, Max Drawdown %, Win Rate %, Profit Factor, Sharpe Ratio,
  Sortino Ratio, Average Win / Average Loss, Expectancy, Best / Worst Trade,
  Monthly Returns matrix, Equity Curve, Drawdown Curve.

Definitions
  * Equity starts at starting_balance; each closed trade adds its pnl_usd.
  * Total return = final equity / starting balance - 1.
  * Drawdown at a point = equity / running peak - 1 (peak includes the start).
  * Daily returns: equity at the end of each weekday (Mon-Fri, New York date),
    forward-filled on days without trades. Sharpe / Sortino use these daily
    returns, risk-free rate 0, annualised with sqrt(252):
      Sharpe  = mean(r) / stdev(r, ddof=1) * sqrt(252)
      Sortino = mean(r) / sqrt(sum(min(r, 0)^2) / N) * sqrt(252)
  * Monthly return = equity at month end / equity at previous month end - 1.
  * Trade return % = pnl_usd / equity just before the trade.
  * Naive CSV timestamps are read as Vietnam time (UTC+7) unless --input-tz
    says otherwise; timestamps with an offset or trailing Z are honoured.
    ET times use America/New_York (DST aware).

Usage
  python3 scripts/build_performance_journal.py --sample
  python3 scripts/build_performance_journal.py history.csv             # real data
  python3 scripts/build_performance_journal.py history.csv --as-sample  # keep sample badge
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import random
import statistics
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "performance-journal.json"
VN = ZoneInfo("Asia/Saigon")
ET = ZoneInfo("America/New_York")
CONTRACT = 100.0  # XAUUSD: 1 lot = 100 oz, so a 1 USD move = 100 USD per lot

LABEL_VI_SAMPLE = "Tài khoản mẫu minh họa"
LABEL_EN_SAMPLE = "Sample illustrative account"
LABEL_VI_REAL = "Tài khoản H79"
LABEL_EN_REAL = "H79 account"


def _num(v):
    if v is None:
        return None
    s = str(v).strip().replace("\u00a0", "").replace(" ", "").replace("$", "")
    if s == "":
        return None
    if "," in s and "." in s:
        s = s.replace(",", "")
    elif "," in s:
        head, _, tail = s.rpartition(",")
        s = s.replace(",", "") if len(tail) == 3 and head else s.replace(",", ".")
    return float(s)


ALIASES = {
    "close_time": ["close_time", "closetime", "close time", "close date", "closedate", "time closed"],
    "symbol": ["symbol", "item", "pair", "instrument"],
    "side": ["side", "type", "action", "direction"],
    "lots": ["lots", "size", "volume", "lot"],
    "open_price": ["open_price", "openprice", "open price", "entry", "entry_price"],
    "close_price": ["close_price", "closeprice", "close price", "exit", "exit_price"],
    "pnl_usd": ["pnl_usd", "pnl", "profit", "profit_usd", "net profit", "gain"],
    "commission": ["commission"],
    "swap": ["swap"],
    "note": ["note", "comment"],
    "note_en": ["note_en", "comment_en"],
}


def _map_headers(fields):
    low = {(f or "").strip().lower().lstrip("\ufeff"): f for f in fields}
    out = {}
    for key, names in ALIASES.items():
        for n in names:
            if n in low:
                out[key] = low[n]
                break
    return out


def parse_time(s, input_tz=VN):
    s = str(s).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    dt = None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        for fmt in ("%Y.%m.%d %H:%M:%S", "%Y.%m.%d %H:%M", "%Y.%m.%d",
                    "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M",
                    "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                dt = datetime.strptime(s, fmt)
                break
            except ValueError:
                pass
    if dt is None:
        raise ValueError("Unreadable close time: %r" % s)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=input_tz)
    return dt


def _side(v):
    s = str(v or "").strip().upper()
    if s in ("BUY", "LONG", "0", "B"):
        return "BUY"
    if s in ("SELL", "SHORT", "1", "S"):
        return "SELL"
    return None  # balance / deposit / credit rows are skipped


def read_csv(text, input_tz=VN):
    """Return closed trades from MT4/MT5/Myfxbook-style CSV text."""
    head = text[:4096]
    delim = ";" if head.count(";") > head.count(",") else ","
    if head.count("\t") > head.count(delim):
        delim = "\t"
    rdr = csv.DictReader(io.StringIO(text), delimiter=delim)
    cols = _map_headers(rdr.fieldnames or [])
    for need in ("close_time", "side"):
        if need not in cols:
            raise ValueError("CSV is missing column: %s" % need)
    trades = []
    for row in rdr:
        side = _side(row.get(cols["side"]))
        if side is None:
            continue
        ct = row.get(cols["close_time"])
        if not ct or not str(ct).strip():
            continue
        pnl = _num(row.get(cols["pnl_usd"])) if "pnl_usd" in cols else None
        lots = _num(row.get(cols["lots"])) if "lots" in cols else None
        op = _num(row.get(cols["open_price"])) if "open_price" in cols else None
        cp = _num(row.get(cols["close_price"])) if "close_price" in cols else None
        if pnl is None:
            if None in (lots, op, cp):
                continue
            pnl = ((cp - op) if side == "BUY" else (op - cp)) * lots * CONTRACT
        for extra in ("commission", "swap"):
            if extra in cols:
                pnl += _num(row.get(cols[extra])) or 0.0
        sym = (row.get(cols["symbol"]) if "symbol" in cols else "") or "XAUUSD"
        trades.append({
            "close": parse_time(ct, input_tz),
            "symbol": str(sym).strip().upper(),
            "side": side,
            "lots": lots,
            "open_price": op,
            "close_price": cp,
            "pnl": round(pnl, 2),
            "note": (row.get(cols["note"]) or "").strip() if "note" in cols else "",
            "note_en": (row.get(cols["note_en"]) or "").strip() if "note_en" in cols else "",
        })
    trades.sort(key=lambda t: t["close"])
    return trades


NOTES_WIN = [("Chốt lời theo kế hoạch", "Closed at the planned target"),
             ("Đóng lệnh khi giá đạt vùng mục tiêu", "Closed as price reached the target area"),
             ("Dời điểm dừng và chốt một phần lợi nhuận", "Stop moved, partial profit taken")]
NOTES_LOSS = [("Cắt lỗ theo mức dừng đã đặt", "Closed at the preset stop"),
              ("Đóng lệnh sớm để giảm rủi ro", "Closed early to reduce risk")]
NOTES_BE = [("Đóng lệnh hòa vốn", "Closed at breakeven")]


def sample_trades(seed=15):
    """Deterministic, realistic-looking 6-month XAUUSD sample (illustrative only)."""
    rnd = random.Random(seed)
    start, end = date(2026, 6, 22), date(2026, 12, 18)
    price = 3340.0
    trades = []
    d = start
    while d <= end:
        if d.weekday() < 5 and rnd.random() < 0.62:
            for _ in range(1 if rnd.random() < 0.7 else 2):
                side = "BUY" if rnd.random() < 0.5 else "SELL"
                lots = rnd.choice([0.05, 0.10, 0.10, 0.10, 0.15, 0.20])
                entry = round(price + rnd.uniform(-8, 8), 2)
                win = rnd.random() < 0.53
                move = rnd.uniform(3, 17) if win else -rnd.uniform(4, 17)
                if rnd.random() < 0.03:
                    move = 0.0
                exitp = round(entry + move if side == "BUY" else entry - move, 2)
                pnl = round(((exitp - entry) if side == "BUY" else (entry - exitp)) * lots * CONTRACT, 2)
                pool = NOTES_BE if pnl == 0 else (NOTES_WIN if pnl > 0 else NOTES_LOSS)
                nv, ne = rnd.choice(pool)
                hh = rnd.choice([9, 10, 14, 15, 16, 20, 21, 22])
                close = datetime(d.year, d.month, d.day, hh, rnd.randrange(0, 60), tzinfo=VN)
                trades.append({"close": close, "symbol": "XAUUSD", "side": side, "lots": lots,
                               "open_price": entry, "close_price": exitp, "pnl": pnl,
                               "note": nv, "note_en": ne})
                price = exitp
        price += rnd.uniform(-12, 14)
        d += timedelta(days=1)
    trades.sort(key=lambda t: t["close"])
    return trades


def _r(x, n=2):
    return None if x is None else round(x, n)


def daily_returns(points, start_equity):
    """points: [(et_date, equity_after)] sorted. Weekday end-of-day returns."""
    if not points:
        return []
    by_day = {}
    for dd, eq in points:
        by_day[dd] = eq
    d, last, end = points[0][0], start_equity, points[-1][0]
    rets = []
    while d <= end:
        if d.weekday() < 5:
            eq = by_day.get(d, last)
            if last:
                rets.append(eq / last - 1)
            last = eq
        d += timedelta(days=1)
    return rets


def sharpe(rets, periods=252):
    if len(rets) < 2:
        return None
    sd = statistics.stdev(rets)
    if sd == 0:
        return None
    return statistics.fmean(rets) / sd * math.sqrt(periods)


def sortino(rets, periods=252):
    if not rets:
        return None
    dd = math.sqrt(sum(min(r, 0.0) ** 2 for r in rets) / len(rets))
    if dd == 0:
        return None
    return statistics.fmean(rets) / dd * math.sqrt(periods)


def build(trades, starting_balance=10000.0, is_sample=True, now=None,
          label_vi=None, label_en=None):
    now = now or datetime.now(timezone.utc)
    start_bal = float(starting_balance)
    eq = start_bal
    peak = eq
    out_trades, curve_pts = [], []
    wins, losses = [], []
    max_dd = 0.0
    month_end = {}
    for t in trades:
        before = eq
        eq = round(eq + t["pnl"], 2)
        peak = max(peak, eq)
        dd = (eq / peak - 1) * 100 if peak else 0.0
        max_dd = min(max_dd, dd)
        et = t["close"].astimezone(ET)
        vn = t["close"].astimezone(VN)
        if t["pnl"] > 0:
            wins.append(t["pnl"])
        elif t["pnl"] < 0:
            losses.append(t["pnl"])
        nv, ne = t.get("note", ""), t.get("note_en", "")
        dv, de = (NOTES_BE[0] if t["pnl"] == 0 else (NOTES_WIN[0] if t["pnl"] > 0 else NOTES_LOSS[0]))
        nv = nv or dv
        # EN note never falls back to a Vietnamese note; use a neutral English default.
        ne = ne or de
        out_trades.append({
            "close_vn": vn.strftime("%Y-%m-%d %H:%M"),
            "close_et": et.strftime("%Y-%m-%d %H:%M"),
            "symbol": t["symbol"], "side": t["side"], "lots": t["lots"],
            "entry": t["open_price"], "exit": t["close_price"],
            "pnl_usd": t["pnl"],
            "return_pct": _r(t["pnl"] / before * 100) if before else None,
            "equity_after": eq,
            "note_vi": nv, "note_en": ne,
        })
        curve_pts.append((et.date(), eq, dd))
        month_end[(et.year, et.month)] = eq

    curve = []
    if curve_pts:
        sd = curve_pts[0][0] - timedelta(days=1)
        while sd.weekday() >= 5:
            sd -= timedelta(days=1)
        curve.append({"time": sd.isoformat(), "equity": round(start_bal, 2),
                      "return_pct": 0.0, "drawdown_pct": 0.0})
        for dd_, e_, dr in curve_pts:
            pt = {"time": dd_.isoformat(), "equity": e_,
                  "return_pct": _r((e_ / start_bal - 1) * 100) if start_bal else None,
                  "drawdown_pct": _r(dr)}
            if curve[-1]["time"] == pt["time"]:
                curve[-1] = pt
            else:
                curve.append(pt)

    monthly = []
    prev = start_bal
    years = {}
    for (y, m) in sorted(month_end):
        e_ = month_end[(y, m)]
        years.setdefault(y, {})["%02d" % m] = _r((e_ / prev - 1) * 100) if prev else None
        prev = e_
    for y in sorted(years):
        last_eq = month_end[(y, max(int(k) for k in years[y]))]
        base = start_bal
        for (yy, mm) in sorted(month_end):
            if yy < y:
                base = month_end[(yy, mm)]
        monthly.append({"year": y, "months": years[y],
                        "ytd": _r((last_eq / base - 1) * 100) if base else None})

    rets = daily_returns([(p[0], p[1]) for p in curve_pts], start_bal)
    gp, gl = sum(wins), -sum(losses)
    n = len(trades)
    metrics = {
        "total_return_pct": _r((eq / start_bal - 1) * 100) if start_bal else None,
        "max_drawdown_pct": _r(max_dd),
        "win_rate_pct": _r(len(wins) / n * 100) if n else None,
        "profit_factor": _r(gp / gl) if gl else None,
        "sharpe": _r(sharpe(rets)),
        "sortino": _r(sortino(rets)),
        "expectancy_usd": _r(sum(t["pnl"] for t in trades) / n) if n else None,
        "total_trades": n,
        "winning_trades": len(wins),
        "losing_trades": len(losses),
        "avg_win_usd": _r(statistics.fmean(wins)) if wins else None,
        "avg_loss_usd": _r(statistics.fmean(losses)) if losses else None,
        "best_trade_usd": _r(max(t["pnl"] for t in trades)) if n else None,
        "worst_trade_usd": _r(min(t["pnl"] for t in trades)) if n else None,
        "net_profit_usd": _r(eq - start_bal),
        "ending_balance": _r(eq),
    }
    return {
        "is_sample": bool(is_sample),
        "updated_vn": now.astimezone(VN).strftime("%H:%M %d/%m/%Y") + " (giờ VN)",
        "updated_et": now.astimezone(ET).strftime("%I:%M %p ET, %b %d, %Y").lstrip("0"),
        "account_label_vi": label_vi or (LABEL_VI_SAMPLE if is_sample else LABEL_VI_REAL),
        "account_label_en": label_en or (LABEL_EN_SAMPLE if is_sample else LABEL_EN_REAL),
        "starting_balance": round(start_bal, 2),
        "metrics": metrics,
        "equity_curve": curve,
        "monthly_returns": monthly,
        "trades": out_trades,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build data/performance-journal.json")
    ap.add_argument("csv", nargs="?", help="MT4/MT5/Myfxbook closed-trade CSV")
    ap.add_argument("--sample", action="store_true", help="build the illustrative sample dataset")
    ap.add_argument("--as-sample", action="store_true", help="mark CSV data as sample")
    ap.add_argument("--balance", type=float, default=10000.0, help="starting balance (USD)")
    ap.add_argument("--input-tz", default="Asia/Saigon", help="timezone of naive CSV timestamps")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args(argv)
    if a.sample or not a.csv:
        trades, is_sample = sample_trades(), True
    else:
        text = Path(a.csv).read_text(encoding="utf-8-sig")
        trades = read_csv(text, ZoneInfo(a.input_tz))
        is_sample = bool(a.as_sample)
        if not trades:
            print("No closed trades found in CSV", file=sys.stderr)
            return 1
    data = build(trades, a.balance, is_sample)
    Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    m = data["metrics"]
    print("Wrote %s: %d trades, return %s%%, max DD %s%%, sample=%s" % (
        a.out, m["total_trades"], m["total_return_pct"], m["max_drawdown_pct"], data["is_sample"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

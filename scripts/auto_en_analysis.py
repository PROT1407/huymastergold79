#!/usr/bin/env python3
"""Tạo bản tiếng Anh cho bài nhận định tiếng Việt vừa đăng.

Gọi máy Oregon (H79_API_URL, mặc định https://h79-ai-server-oregon.onrender.com)
POST /api/translate-analysis với H79_RUN_TOKEN. Chỉ chạy khi data/features.json
có autoEnAnalysis=true, trừ khi truyền --id hoặc --force.

Giữ nguyên mọi số/vùng/SL/TP (kiểm tra sau khi dịch). Lệch số hoặc từ cấm
→ không ghi bản Anh, bài Việt giữ nguyên. Không in token.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
VN = ZoneInfo("Asia/Ho_Chi_Minh")
NY = ZoneInfo("America/New_York")
DISC_EN = "Technical analysis for educational purposes only – not investment advice."
DEFAULT_ADVICE = "Follow the plan, not the noise."
SESSION = {
    "Phiên Á": ("Asian Session", "asian-session"),
    "Phiên Âu": ("London Session", "london-session"),
    "Phiên Mỹ": ("New York Session", "new-york-session"),
    "Phiên Âu – Mỹ": ("London/NY overlap", "london-ny-overlap"),
    "Phiên đêm": ("New York morning session", "new-york-session"),
    "Tổng quan": ("Gold Outlook", "outlook"),
    "Nhận định chung": ("Daily Outlook", "daily-outlook"),
    "Cập nhật cấu trúc": ("Structure update", "structure-update"),
    "Tổng kết tuần": ("Weekly recap", "weekly-recap"),
    "Xã luận": ("Editorial", "editorial"),
}
FORBIDDEN = re.compile(
    r"BB90|MA34|MA89|Theo tài liệu của Huy|according to Huy'?s (documents|materials)|as an AI|language model",
    re.I,
)


def say(msg: str) -> None:
    print(msg, flush=True)


def en_num(t) -> str:
    s = "" if t is None else str(t)
    s = re.sub(r"(\d),(\d)", r"\1§\2", s)
    s = re.sub(r"(\d)\.(\d{3})(?!\d)", r"\1,\2", s)
    return s.replace("§", ".")


def number_values(text: str) -> list[str]:
    out: list[str] = []
    for raw in re.findall(r"\d+(?:[.,]\d+)*", text or ""):
        if re.fullmatch(r"\d{1,3}([.,]\d{3})+", raw):
            out.append(re.sub(r"[.,]", "", raw))
        elif re.fullmatch(r"\d+[.,]\d{1,2}", raw):
            out.append(raw.replace(",", "."))
        else:
            out.append(re.sub(r"[.,]", "", raw))
    out.extend(m.lower() for m in re.findall(r"\d+k\d+", text or "", flags=re.I))
    return out


def missing_numbers(src: str, dst: str) -> list[str]:
    have = set(number_values(dst))
    missing: list[str] = []
    for n in number_values(src):
        if n in have:
            continue
        m = re.fullmatch(r"(\d+)k(\d+)", n, flags=re.I)
        if m and str(int(m.group(1)) * 1000 + int(m.group(2)) * 100) in have:
            continue
        if len(n) < 2:
            continue
        if n not in missing:
            missing.append(n)
    return missing


def flag_on(data: dict) -> bool:
    return bool(data) and data.get("autoEnAnalysis") is True


def needs_en(s: dict) -> bool:
    if not s or s.get("news") or s.get("example"):
        return False
    if s.get("title_en") or s.get("headline_en") or s.get("article_en"):
        return False
    if not (s.get("title") or s.get("headline") or (s.get("article") or {}).get("sections")):
        return False
    return True


def recent_enough(s: dict, days: int, now: datetime | None = None) -> bool:
    try:
        d = datetime.strptime(s.get("date") or "", "%Y-%m-%d").date()
    except ValueError:
        return False
    today = (now or datetime.now(VN)).date()
    return d >= today - timedelta(days=days)


def url_en_for(s: dict) -> str:
    meta = SESSION.get(s.get("session") or "", ("Gold Outlook", "outlook"))
    time = (s.get("time") or "").replace(":", "")
    tail = f"-{time}" if time else ""
    return f"en/posts/{s['date']}-gold-plan-{meta[1]}{tail}.html"


def zone_en(obj: dict | None) -> dict | None:
    if not obj:
        return None
    out = dict(obj)
    for k in ("zone", "sl", "tp"):
        if obj.get(k):
            out[k + "_en"] = en_num(obj[k])
    return out


def apply_translation(entry: dict, trans: dict) -> dict:
    """Gắn trường *_en vào bản sao bài. Vùng/SL/TP lấy từ bài Việt qua en_num, không lấy từ máy dịch."""
    s = json.loads(json.dumps(entry))
    meta = SESSION.get(s.get("session") or "", ("Gold Outlook", "outlook"))
    title = (trans.get("title_en") or "").strip()
    if not title:
        raise ValueError("missing title_en")
    s["title_en"] = title
    s["headline_en"] = title
    s["session_en"] = meta[0]
    s["url_en"] = url_en_for(s)
    if trans.get("physicalAdvice_en"):
        s["physicalAdvice_en"] = trans["physicalAdvice_en"].strip()
    else:
        s["physicalAdvice_en"] = DEFAULT_ADVICE
    if trans.get("image_alt_en"):
        s["image_alt_en"] = trans["image_alt_en"].strip()
    if s.get("image"):
        s["image_en"] = s["image"]
    s["disclaimer_en"] = DISC_EN
    try:
        hh, mm = map(int, (s.get("time") or "12:00").split(":"))
        y, m, d = map(int, s["date"].split("-"))
        t = datetime(y, m, d, hh, mm, tzinfo=VN).astimezone(NY)
        ampm = "AM" if t.hour < 12 else "PM"
        hour = t.hour % 12 or 12
        s["dataTime_en"] = f"Posted {t:%b} {t.day}, {t.year}, {hour}:{t:%M} {ampm} ET ({meta[0]})."
    except Exception:
        s["dataTime_en"] = f"Posted {s.get('date')} ({meta[0]})."
    sm = dict(s.get("summary") or {})
    if trans.get("trendText_en"):
        sm["trendText_en"] = trans["trendText_en"].strip()
        s["trend_en"] = trans["trendText_en"].strip()
    if trans.get("note_en"):
        sm["note_en"] = trans["note_en"].strip()
    buy, sell = sm.get("buy"), sm.get("sell")
    if buy:
        sm["buy"] = zone_en(buy)
        s["entryZones_en"] = [f"Buy {en_num(buy.get('zone'))} | SL {en_num(buy.get('sl'))} | TP {en_num(buy.get('tp'))}"] if buy.get("zone") else []
    if sell:
        sm["sell"] = zone_en(sell)
        s["sellZones_en"] = [f"Sell {en_num(sell.get('zone'))} | SL {en_num(sell.get('sl'))} | TP {en_num(sell.get('tp'))}"] if sell.get("zone") else []
    parts = []
    if sell and sell.get("zone"):
        parts.append("SELL " + en_num(sell.get("zone")) + (f" | SL {en_num(sell.get('sl'))}" if sell.get("sl") else "") + (f" | TP {en_num(sell.get('tp'))}" if sell.get("tp") else ""))
    if buy and buy.get("zone"):
        parts.append("BUY " + en_num(buy.get("zone")) + (f" | SL {en_num(buy.get('sl'))}" if buy.get("sl") else "") + (f" | TP {en_num(buy.get('tp'))}" if buy.get("tp") else ""))
    if parts:
        s["scenarios_en"] = ["Plan: " + " · ".join(parts)]
    s["summary"] = sm
    secs = trans.get("sections") or []
    if secs:
        s["article_en"] = {"sections": [{"h": x.get("h") or "", "p": x.get("p") or ""} for x in secs]}
    s.pop("vi_only", None)
    return s


def source_text(s: dict) -> str:
    art = s.get("article") or {}
    secs = art.get("sections") or []
    bits = [s.get("title") or "", s.get("headline") or "", s.get("trend") or "",
            (s.get("summary") or {}).get("trendText") or "", (s.get("summary") or {}).get("note") or "",
            s.get("physicalAdvice") or ""]
    for x in secs:
        bits.append((x.get("h") or "") + " " + (x.get("p") or ""))
    return "\n".join(bits)


def dest_text(trans: dict) -> str:
    bits = [trans.get("title_en") or "", trans.get("trendText_en") or "", trans.get("note_en") or "",
            trans.get("physicalAdvice_en") or ""]
    for x in trans.get("sections") or []:
        bits.append((x.get("h") or "") + " " + (x.get("p") or ""))
    return "\n".join(bits)


def validate_translation(src: dict, trans: dict) -> list[str]:
    errors = []
    if not (trans.get("title_en") or "").strip():
        errors.append("missing title_en")
    src_secs = ((src.get("article") or {}).get("sections") or [])
    dst_secs = trans.get("sections") or []
    if len(dst_secs) != len(src_secs):
        errors.append("section_count")
    if FORBIDDEN.search(dest_text(trans) or ""):
        errors.append("forbidden")
    miss = missing_numbers(source_text(src), dest_text(trans))
    if miss:
        errors.append("numbers:" + ",".join(miss))
    return errors


def load_token() -> str:
    env = (os.environ.get("H79_RUN_TOKEN") or "").strip()
    if env:
        return env
    path = Path.home() / ".config/h79/run-token"
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    return ""


def api_base() -> str:
    base = (os.environ.get("H79_API_URL") or "https://h79-ai-server-oregon.onrender.com").rstrip("/")
    return base


def call_translate(post: dict, token: str, timeout: int = 120) -> dict:
    # Import wake from h79_publish if available; otherwise just POST.
    base = api_base()
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import h79_publish as pub  # type: ignore
        pub.wake(base, hook=os.environ.get('RENDER_DEPLOY_HOOK'))
    except Exception:
        pass
    url = base + "/api/translate-analysis"
    data = json.dumps({"post": post}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST", headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            body = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace") if exc.fp else ""
        try:
            body = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            body = {}
        raise RuntimeError(f"HTTP {exc.code}: {body.get('error') or 'translate failed'}") from None
    if not body or not body.get("ok") or not body.get("translation"):
        raise RuntimeError(body.get("error") or "translate failed")
    return body["translation"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", help="Chỉ dịch một bài (bỏ qua cửa sổ ngày).")
    ap.add_argument("--force", action="store_true", help="Chạy dù autoEnAnalysis đang tắt.")
    ap.add_argument("--days", type=int, default=14, help="Chỉ bài trong N ngày gần đây (mặc định 14).")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    features = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))
    if not args.force and not flag_on(features):
        say("autoEnAnalysis tắt — bỏ qua.")
        return 0

    raw = (ROOT / "data/strategies.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    items = data.get("strategies") or []
    chosen = []
    if args.id:
        hit = next((s for s in items if s.get("id") == args.id), None)
        if not hit:
            say(f"Không thấy bài {args.id}.")
            return 1
        if not needs_en(hit):
            say(f"{args.id} đã có bản Anh — bỏ qua.")
            return 0
        chosen = [hit]
    else:
        chosen = [s for s in items if needs_en(s) and recent_enough(s, args.days)]

    if not chosen:
        say("Không có bài tiếng Việt nào cần dịch.")
        return 0

    token = load_token()
    if not token:
        say("Thiếu H79_RUN_TOKEN — không dịch, bài Việt giữ nguyên.")
        return 1

    updated = 0
    failed = 0
    for s in chosen:
        sid = s.get("id") or s.get("url")
        say(f"Đang dịch {sid}…")
        try:
            trans = call_translate(s, token)
        except Exception as exc:
            say(f"Lỗi dịch {sid}: {exc}. Bài Việt giữ nguyên.")
            failed += 1
            continue
        errs = validate_translation(s, trans)
        if errs:
            say(f"Không đăng bản Anh cho {sid}: {', '.join(errs)}. Bài Việt giữ nguyên.")
            failed += 1
            continue
        new = apply_translation(s, trans)
        # replace in list
        for i, item in enumerate(items):
            if item is s or item.get("id") == s.get("id"):
                items[i] = new
                break
        updated += 1
        say(f"Đã gắn bản Anh cho {sid} → {new.get('url_en')}")

    if updated and not args.dry_run:
        # Keep original indent if possible (file uses indent 2 often, or compact)
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        (ROOT / "data/strategies.json").write_text(text, encoding="utf-8")
        say(f"Đã ghi data/strategies.json ({updated} bài).")
    elif updated:
        say(f"Dry-run: sẽ ghi {updated} bài.")
    return 1 if failed and not updated else 0


if __name__ == "__main__":
    raise SystemExit(main())

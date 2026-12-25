#!/usr/bin/env python3
"""Tạo bản tiếng Anh cho bài nhận định tiếng Việt vừa đăng.

Gọi máy Oregon (H79_API_URL, mặc định https://h79-ai-server-oregon.onrender.com)
POST /api/translate-analysis với H79_RUN_TOKEN. Chế độ lấy từ data/features.json
(autoEnMode: off | publish | review; thiếu thì theo autoEnAnalysis true=publish, false=off).
off: không dịch (trừ --id/--force). publish: dịch rồi đăng luôn. review: dịch rồi lưu
vào data/en-pending.json, chờ anh bấm Đăng trong h79-admin (status=approved → script gắn vào bài).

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
sys.path.insert(0, str(Path(__file__).resolve().parent))
from number_check import missing_et_times, missing_numbers, number_values  # noqa: E402
from vi_guard import vietnam_mentions, vietnamese_leftovers  # noqa: E402
VN = ZoneInfo("Asia/Ho_Chi_Minh")
NY = ZoneInfo("America/New_York")
DISC_EN = "Technical analysis for educational purposes only – not investment advice."
PENDING = ROOT / "data/en-pending.json"
MODES = ("off", "publish", "review")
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


def en_mode(data: dict) -> str:
    """off | publish | review. Thiếu autoEnMode thì theo cờ cũ autoEnAnalysis."""
    data = data or {}
    m = data.get("autoEnMode")
    if m in MODES:
        return m
    return "publish" if data.get("autoEnAnalysis") is True else "off"


def flag_on(data: dict) -> bool:
    return en_mode(data) != "off"


def load_pending() -> dict:
    try:
        d = json.loads(PENDING.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        d = {}
    if not isinstance(d, dict) or not isinstance(d.get("items"), list):
        d = {"items": []}
    return d


def save_pending(d: dict) -> None:
    PENDING.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pending_ids(d: dict) -> set:
    return {i.get("id") for i in d.get("items", []) if i.get("id")}


def approve_pending(items: list, pend: dict) -> tuple[int, bool]:
    """Gắn bản Anh cho các mục status=approved vào bài Việt hiện tại (dịch lại từ trans, kiểm số lại).
    Trả (số bài đã đăng, pend có đổi không)."""
    done, changed, keep = 0, False, []
    for it in pend.get("items", []):
        if it.get("status") != "approved":
            keep.append(it)
            continue
        changed = True
        sid = it.get("id")
        hit = next((s for s in items if s.get("id") == sid), None)
        trans = it.get("trans") or {}
        if not hit or not trans:
            say(f"Không đăng được {sid}: thiếu bài Việt hoặc bản dịch. Bỏ khỏi danh sách chờ.")
            continue
        errs = validate_translation(hit, trans)
        if errs:
            say(f"Không đăng bản Anh cho {sid}: {', '.join(errs)}. Bỏ khỏi danh sách chờ.")
            continue
        new = apply_translation(hit, trans)
        for i, x in enumerate(items):
            if x is hit:
                items[i] = new
        done += 1
        say(f"Đã đăng bản Anh {sid} → {new.get('url_en')}")
    pend["items"] = keep
    return done, changed


def prune_pending(pend: dict, days: int = 30, now: datetime | None = None) -> bool:
    """Bỏ mục đã 'rejected' quá cũ (giữ lại để không dịch lại lần nữa trong cửa sổ ngày)."""
    keep = [i for i in pend.get("items", []) if i.get("status") != "rejected" or recent_enough({"date": i.get("date")}, days, now)]
    ch = len(keep) != len(pend.get("items", []))
    pend["items"] = keep
    return ch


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


def zone_en(obj: dict | None, translated: dict | None = None) -> dict | None:
    """*_en của vùng/SL/TP: lấy từ máy dịch (plan_en) nếu có, không thì chỉ đổi dấu phân cách số."""
    if not obj:
        return None
    out = dict(obj)
    translated = translated if isinstance(translated, dict) else {}
    for k in ("zone", "sl", "tp"):
        if obj.get(k):
            t = translated.get(k)
            out[k + "_en"] = t.strip() if isinstance(t, str) and t.strip() else en_num(obj[k])
    return out


def apply_translation(entry: dict, trans: dict) -> dict:
    """Gắn trường *_en vào bản sao bài. Vùng/SL/TP lấy từ bài Việt qua en_num, không lấy từ máy dịch."""
    s = json.loads(json.dumps(entry))
    trans = normalize_us_numbers(strip_markers(trans))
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
    plan_en = trans.get("plan_en") if isinstance(trans.get("plan_en"), dict) else {}
    buy, sell = sm.get("buy"), sm.get("sell")
    if buy:
        buy = zone_en(buy, plan_en.get("buy"))
        sm["buy"] = buy
        s["entryZones_en"] = [f"Buy {buy.get('zone_en')} | SL {buy.get('sl_en') or ''} | TP {buy.get('tp_en') or ''}"] if buy.get("zone") else []
    if sell:
        sell = zone_en(sell, plan_en.get("sell"))
        sm["sell"] = sell
        s["sellZones_en"] = [f"Sell {sell.get('zone_en')} | SL {sell.get('sl_en') or ''} | TP {sell.get('tp_en') or ''}"] if sell.get("zone") else []
    parts = []
    if sell and sell.get("zone"):
        parts.append("SELL " + sell.get("zone_en", "") + (f" | SL {sell.get('sl_en')}" if sell.get("sl") else "") + (f" | TP {sell.get('tp_en')}" if sell.get("tp") else ""))
    if buy and buy.get("zone"):
        parts.append("BUY " + buy.get("zone_en", "") + (f" | SL {buy.get('sl_en')}" if buy.get("sl") else "") + (f" | TP {buy.get('tp_en')}" if buy.get("tp") else ""))
    if parts:
        s["scenarios_en"] = ["Plan: " + " · ".join(parts)]
    s["summary"] = sm
    mp_en = market_picture_en_for(s.get("market_picture"), trans.get("market_picture_en"))
    if mp_en:
        s["market_picture_en"] = mp_en
    secs = trans.get("sections") or []
    if secs:
        s["article_en"] = {"sections": [{"h": x.get("h") or "", "p": x.get("p") or ""} for x in secs]}
    s.pop("vi_only", None)
    return s


def plan_bits(plan: dict | None) -> list[str]:
    """Chữ trong dòng kế hoạch MUA/BÁN (vùng, SL, TP) – cũng phải được dịch và kiểm số."""
    out: list[str] = []
    for side in ("sell", "buy"):
        o = (plan or {}).get(side) if isinstance(plan, dict) else None
        if isinstance(o, dict):
            out.extend(str(o.get(k) or "") for k in ("zone", "sl", "tp"))
    return out


def mp_bits(mp: dict | None) -> list[str]:
    """Chữ của hộp Bức tranh chung (text + tên nguồn) – cũng phải được dịch và kiểm số."""
    if not isinstance(mp, dict) or not (mp.get("text") or "").strip():
        return []
    return [str(mp.get("text") or "")] + [str((x or {}).get("name") or "") for x in (mp.get("sources") or []) if isinstance(x, dict)]


def us_thousands(t: str) -> str:
    """Chỉ đổi 3.755 (kiểu Việt) → 3,755 trong chữ đã dịch; số kiểu Mỹ (5,602 / 0.70) giữ nguyên."""
    return re.sub(r"(?<![\d,.])(\d{1,3}(?:\.\d{3})+)(?!\d|[.,]\d)", lambda m: m.group(1).replace(".", ","), t)


def strip_markers(obj):
    """Bỏ dấu ⟦ ⟧ (chỉ dùng để máy dịch chép nguyên giờ ET)."""
    if isinstance(obj, str):
        return obj.replace("⟦", "").replace("⟧", "")
    if isinstance(obj, list):
        return [strip_markers(x) for x in obj]
    if isinstance(obj, dict):
        return {k: strip_markers(v) for k, v in obj.items()}
    return obj


def normalize_us_numbers(obj):
    """Mọi chữ trong bản dịch: 3.755 (kiểu Việt) → 3,755. Số kiểu Mỹ giữ nguyên."""
    if isinstance(obj, str):
        return us_thousands(obj)
    if isinstance(obj, list):
        return [normalize_us_numbers(x) for x in obj]
    if isinstance(obj, dict):
        return {k: normalize_us_numbers(v) for k, v in obj.items()}
    return obj


def market_picture_en_for(src_mp: dict | None, trans_mp: dict | None) -> dict | None:
    """market_picture_en: text + tên nguồn từ máy dịch; link và chip lấy từ bài Việt (chip đổi số kiểu Mỹ)."""
    if not isinstance(src_mp, dict) or not (src_mp.get("text") or "").strip() or not isinstance(trans_mp, dict):
        return None
    text = us_thousands((trans_mp.get("text") or "").strip())  # máy dịch đôi khi để 3.755 kiểu Việt → 3,755
    if not text:
        return None
    srcs = [x for x in (src_mp.get("sources") or []) if isinstance(x, dict)]
    names = [us_thousands(str(x or "").strip()) for x in (trans_mp.get("sources") or [])]
    out: dict = {"text": text}
    chips = [{**c, "v": en_num(c.get("v"))} for c in (src_mp.get("chips") or []) if isinstance(c, dict)]
    if chips:
        out["chips"] = chips
    if srcs and len(names) == len(srcs):
        out["sources"] = [{"name": n, "url": x.get("url")} for n, x in zip(names, srcs)]
    return out


def source_text(s: dict) -> str:
    art = s.get("article") or {}
    secs = art.get("sections") or []
    bits = [s.get("title") or "", s.get("headline") or "", s.get("trend") or "",
            (s.get("summary") or {}).get("trendText") or "", (s.get("summary") or {}).get("note") or "",
            s.get("physicalAdvice") or "", s.get("image_alt") or ""]
    for x in secs:
        bits.append((x.get("h") or "") + " " + (x.get("p") or ""))
    bits.extend(plan_bits(s.get("summary")))
    bits.extend(mp_bits(s.get("market_picture")))
    return "\n".join(bits)


def dest_text(trans: dict) -> str:
    bits = [trans.get("title_en") or "", trans.get("trendText_en") or "", trans.get("note_en") or "",
            trans.get("physicalAdvice_en") or "", trans.get("image_alt_en") or ""]
    for x in trans.get("sections") or []:
        bits.append((x.get("h") or "") + " " + (x.get("p") or ""))
    bits.extend(plan_bits(trans.get("plan_en")))
    mp = trans.get("market_picture_en")
    if isinstance(mp, dict):
        bits.append(str(mp.get("text") or ""))
        bits.extend(str(x or "") for x in (mp.get("sources") or []))
    return "\n".join(bits)


def published_en_text(entry: dict) -> str:
    """Mọi chữ *_en sẽ hiện trên trang EN / tin Telegram EN của bài (sau khi gắn bản dịch)."""
    bits: list[str] = []
    for k, v in entry.items():
        if k.endswith("_en") and k not in ("url_en", "image_en"):
            bits.append(json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v)
    sm = entry.get("summary") or {}
    for k, v in sm.items():
        if k.endswith("_en"):
            bits.append(str(v))
    for side in ("sell", "buy"):
        o = sm.get(side)
        if isinstance(o, dict):
            bits.extend(str(v) for k, v in o.items() if k.endswith("_en"))
    art = entry.get("article_en") or {}
    bits.append(json.dumps(art, ensure_ascii=False))
    return "\n".join(bits)


def validate_translation(src: dict, trans: dict) -> list[str]:
    errors = []
    if not (trans.get("title_en") or "").strip():
        errors.append("missing title_en")
    src_secs = ((src.get("article") or {}).get("sections") or [])
    dst_secs = trans.get("sections") or []
    if len(dst_secs) != len(src_secs):
        errors.append("section_count")
    src_mp = src.get("market_picture") if isinstance(src.get("market_picture"), dict) else None
    if src_mp and (src_mp.get("text") or "").strip():
        t_mp = trans.get("market_picture_en")
        if not isinstance(t_mp, dict) or not (t_mp.get("text") or "").strip():
            errors.append("market_picture")
        elif len(t_mp.get("sources") or []) != len([x for x in (src_mp.get("sources") or []) if isinstance(x, dict)]):
            errors.append("market_picture_sources")
    if FORBIDDEN.search(dest_text(trans) or ""):
        errors.append("forbidden")
    miss = missing_numbers(source_text(src), dest_text(trans), ref=src.get("date"))
    ref = src.get("date")
    s_art = ((src.get("summary") or {}))
    pairs = [(src.get("title") or "", trans.get("title_en") or ""),
             (s_art.get("trendText") or "", trans.get("trendText_en") or ""),
             (s_art.get("note") or "", trans.get("note_en") or ""),
             (src.get("physicalAdvice") or "", trans.get("physicalAdvice_en") or ""),
             (src.get("image_alt") or "", trans.get("image_alt_en") or "")]
    for a, b in zip(src_secs, dst_secs):
        pairs.append(((a.get("h") or "") + " " + (a.get("p") or ""), (b.get("h") or "") + " " + (b.get("p") or "")))
    if src_mp and isinstance(trans.get("market_picture_en"), dict):
        pairs.append((src_mp.get("text") or "", trans["market_picture_en"].get("text") or ""))
    for a, b in pairs:
        for lab in missing_et_times(a, b, ref):
            if lab not in miss:
                miss.append(lab)
    if miss:
        errors.append("numbers:" + ",".join(miss))
    vn = vietnam_mentions(dest_text(trans))
    try:
        vn += [w for w in vietnam_mentions(published_en_text(apply_translation(src, trans))) if w not in vn]
    except ValueError:
        pass
    if vn:
        errors.append("vietnam:" + ",".join(vn[:10]))
    vi = vietnamese_leftovers(dest_text(trans))
    plan_en = trans.get("plan_en") if isinstance(trans.get("plan_en"), dict) else {}
    for side in ("sell", "buy"):
        src_side = (src.get("summary") or {}).get(side)
        if isinstance(src_side, dict) and not plan_en.get(side):
            if vietnamese_leftovers(" ".join(str(src_side.get(k) or "") for k in ("zone", "sl", "tp"))):
                vi.append("plan." + side)
    try:
        vi += [w for w in vietnamese_leftovers(published_en_text(apply_translation(src, trans))) if w not in vi]
    except ValueError:
        pass
    if vi:
        errors.append("vietnamese:" + ",".join(vi[:10]))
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


# Máy Oregon thử Gemini tối đa 3 lần: 3 × 60s + chờ 15s + 45s = 240s. Chờ 300s để đủ cả khi Gemini chậm.
TRANSLATE_TIMEOUT_S = 300


def call_translate(post: dict, token: str, timeout: int = TRANSLATE_TIMEOUT_S) -> dict:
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


def translate_checked(s: dict, token: str, attempts: int = 2) -> tuple[dict | None, str]:
    """Dịch + kiểm số. Thử lại một lần nếu máy trả 422 hoặc lệch số. Trả (translation|None, lý do lỗi)."""
    last = ""
    for n in range(attempts):
        try:
            trans = call_translate(s, token)
        except Exception as exc:
            last = f"Lỗi dịch: {exc}"
            if "HTTP 422" in str(exc) and n + 1 < attempts:
                say("Máy báo lệch số (422), thử dịch lại một lần…")
                continue
            return None, last
        errs = validate_translation(s, trans)
        if not errs:
            return trans, ""
        last = ", ".join(errs)
        if n + 1 < attempts:
            say(f"Kiểm tra số liệu chưa đạt ({last}), thử dịch lại một lần…")
    return None, last


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--id", help="Chỉ dịch một bài (bỏ qua cửa sổ ngày).")
    ap.add_argument("--force", action="store_true", help="Chạy dù tự dịch đang tắt (đăng luôn).")
    ap.add_argument("--days", type=int, default=14, help="Chỉ bài trong N ngày gần đây (mặc định 14).")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    features = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))
    mode = en_mode(features)
    if args.force and mode == "off":
        mode = "publish"

    raw = (ROOT / "data/strategies.json").read_text(encoding="utf-8")
    data = json.loads(raw)
    items = data.get("strategies") or []
    pend = load_pending()
    pend_changed = False

    # 1) Bài anh đã bấm Đăng trong admin: luôn xử lý, kể cả khi công tắc đang Tắt.
    approved, ch = approve_pending(items, pend)
    pend_changed |= ch
    if prune_pending(pend):
        pend_changed = True

    # 2) Dịch bài mới.
    chosen = []
    render_paused = features.get("h79RenderAuto") is False
    if render_paused:
        say("h79RenderAuto đang tắt – bỏ qua gọi máy chủ Render")
    elif mode == "off":
        say("Tự dịch đang tắt — không dịch bài mới.")
    elif args.id:
        hit = next((s for s in items if s.get("id") == args.id), None)
        if not hit:
            say(f"Không thấy bài {args.id}.")
            return 1
        if not needs_en(hit) and not args.force:
            say(f"{args.id} đã có bản Anh — bỏ qua.")
        elif not needs_en(hit) and not (hit.get("title") or hit.get("headline") or (hit.get("article") or {}).get("sections")):
            say(f"{args.id} không có nội dung tiếng Việt — bỏ qua.")
        else:
            chosen = [hit]
    else:
        waiting = pending_ids(pend)
        chosen = [s for s in items if needs_en(s) and recent_enough(s, args.days) and s.get("id") not in waiting]

    updated = 0
    queued = 0
    failed = 0
    if chosen:
        token = load_token()
        if not token:
            say("Thiếu H79_RUN_TOKEN — không dịch, bài Việt giữ nguyên.")
            return 1
        for s in chosen:
            sid = s.get("id") or s.get("url")
            say(f"Đang dịch {sid}…")
            trans, why = translate_checked(s, token)
            if trans is None:
                say(f"Không đăng bản Anh cho {sid}: {why}. Bài Việt giữ nguyên.")
                failed += 1
                continue
            new = apply_translation(s, trans)
            if mode == "review":
                pend["items"] = [i for i in pend["items"] if i.get("id") != s.get("id")]
                pend["items"].append({
                    "id": s.get("id"), "status": "pending", "date": s.get("date"), "time": s.get("time"),
                    "title_en": new.get("title_en"), "url_en": new.get("url_en"),
                    "created": datetime.now(VN).isoformat(timespec="seconds"),
                    "trans": trans, "entry": new,
                })
                pend_changed = True
                queued += 1
                say(f"Đã lưu bản Anh chờ duyệt cho {sid} → {new.get('url_en')} (chưa đăng cho khách)")
                continue
            for i, item in enumerate(items):
                if item is s or item.get("id") == s.get("id"):
                    items[i] = new
                    break
            if s.get("id") in pending_ids(pend):
                pend["items"] = [i for i in pend["items"] if i.get("id") != s.get("id")]
                pend_changed = True
            updated += 1
            say(f"Đã gắn bản Anh cho {sid} → {new.get('url_en')}")

    if not chosen and not approved and not pend_changed:
        say("Không có bài tiếng Việt nào cần dịch.")

    if (updated or approved) and not args.dry_run:
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        (ROOT / "data/strategies.json").write_text(text, encoding="utf-8")
        say(f"Đã ghi data/strategies.json ({updated + approved} bài).")
    elif updated or approved:
        say(f"Dry-run: sẽ ghi {updated + approved} bài.")
    if pend_changed and not args.dry_run:
        save_pending(pend)
        say(f"Đã ghi data/en-pending.json ({len(pend['items'])} mục).")
    return 1 if failed and not (updated or queued or approved) else 0


if __name__ == "__main__":
    raise SystemExit(main())

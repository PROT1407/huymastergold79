"""Kiểm tra số liệu giữa bài Việt và bản dịch Anh (bản Python của h79-ai-server/src/number-check.js).

Giá/số liệu phải khớp y nguyên. Ngày (d/m kiểu Việt) khớp khi bản Anh viết kiểu Mỹ/quốc tế:
"December 10", "Dec 10", "10 December", "12/10" (m/d).
GIỜ: bài Việt luôn là giờ VN (UTC+7). Bản Anh dùng giờ New York (ET, tự tính DST), nên mọi giờ
trong bài Việt được đổi sang ET (kèm ngày nếu bài ghi ngày đi liền) và bản Anh phải chứa đúng
giờ ET đó: 02:00 10/12 giờ VN -> "2:00 PM ET" ngày "December 9".
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

MONTH_NAMES = [
    ["january", "jan"], ["february", "feb"], ["march", "mar"], ["april", "apr"], ["may"],
    ["june", "jun"], ["july", "jul"], ["august", "aug"], ["september", "sept", "sep"],
    ["october", "oct"], ["november", "nov"], ["december", "dec"],
]
MONTH_INDEX = {n: i + 1 for i, names in enumerate(MONTH_NAMES) for n in names}
# "may" viết thường dễ là động từ, chỉ nhận "May".
MONTH_WORD = r"(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)"
DAY_NUM = r"(\d{1,2})(?:st|nd|rd|th)?(?!\d)"
L = r"[^\W\d_]"  # một chữ cái (kể cả tiếng Việt)


def _normalize_number(raw: str) -> str:
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", raw):
        return re.sub(r"[.,]", "", raw)
    if re.fullmatch(r"\d+[.,]\d{1,2}", raw):
        return raw.replace(",", ".")
    return re.sub(r"[.,]", "", raw)


def number_spans(text: str) -> list[dict]:
    s = str(text or "")
    out = []
    for m in re.finditer(r"\d+(?:[.,]\d+)*", s):
        out.append({"value": _normalize_number(m.group(0)), "start": m.start(), "end": m.end(), "raw": m.group(0)})
    for m in re.finditer(r"\d+k\d+", s, flags=re.I):
        out.append({"value": m.group(0).lower(), "start": m.start(), "end": m.end(), "raw": m.group(0)})
    return out


def number_values(text: str) -> list[str]:
    return [x["value"] for x in number_spans(text)]


def _overlaps(a0, a1, b0, b1) -> bool:
    return a0 < b1 and b0 < a1


def _valid_day(d: int) -> bool:
    return 1 <= d <= 31


def _valid_month(mo: int) -> bool:
    return 1 <= mo <= 12


def vi_date_times(text: str) -> list[dict]:
    s = str(text or "")
    found: list[dict] = []
    taken: list[tuple[int, int]] = []

    def add(start, end, **item):
        if any(_overlaps(start, end, a, b) for a, b in taken):
            return
        taken.append((start, end))
        found.append({"start": start, "end": end, **item})

    url_spans = [(m.start(), m.end()) for m in re.finditer(r"https?://\S+", s)]

    def in_url(a, b):
        return any(_overlaps(a, b, x, y) for x, y in url_spans)

    for m in re.finditer(r"(?<!" + L + r")tháng\s+(\d{1,2})\s*/\s*(\d{4})(?!\d)", s, flags=re.I):
        mo = int(m.group(1))
        if _valid_month(mo):
            add(m.start(), m.end(), kind="month", month=mo, year=int(m.group(2)))
    for m in re.finditer(r"(?<!" + L + r")ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s+năm\s+(\d{4}))?", s, flags=re.I):
        d, mo = int(m.group(1)), int(m.group(2))
        if _valid_day(d) and _valid_month(mo):
            add(m.start(), m.end(), kind="date", day=d, month=mo, year=int(m.group(3)) if m.group(3) else None)
    for m in re.finditer(r"(?<![\d/.,])(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})(?![\d/])", s):
        d, mo = int(m.group(1)), int(m.group(2))
        if in_url(m.start(), m.end()):
            continue
        y = m.group(3)
        if _valid_day(d) and _valid_month(mo):
            add(m.start(), m.end(), kind="date", day=d, month=mo, year=int("20" + y if len(y) == 2 else y))
    for m in re.finditer(r"(?<![\d/.,])(\d{1,2})/(\d{1,2})(?![\d/])", s):
        d, mo = int(m.group(1)), int(m.group(2))
        if in_url(m.start(), m.end()):
            continue
        if _valid_day(d) and _valid_month(mo):
            add(m.start(), m.end(), kind="date", day=d, month=mo, year=None)
    for m in re.finditer(r"(?<!" + L + r")tháng\s+(\d{1,2})(?![\d/])", s, flags=re.I):
        mo = int(m.group(1))
        if _valid_month(mo):
            add(m.start(), m.end(), kind="month", month=mo, year=None)
    # Chỉ "h"/"g" viết thường (khung nến "1H", "4H" không phải giờ) và không phải khoảng thời gian ("3h sau").
    h_time = (r"(?<![\d.,:k])(?<!" + L + r")(\d{1,2})\s*[hg]\s*(\d{2})?(?!\d)(?!" + L + r")"
              r"(?!\s*(?:sau|qua|trước|nữa|liền|liên tục)(?!" + L + r"))")
    for m in re.finditer(h_time, s):
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) is not None else None
        if h <= 23 and (mi is None or mi <= 59):
            add(m.start(), m.end(), kind="time", hour=h, minute=mi)
    # "5 giờ sau", "trong 2 giờ qua", "khoảng 5 giờ" là khoảng thời gian, không phải giờ đồng hồ.
    gio = (r"(?<![\d.,:])(\d{1,2})\s*giờ(?:\s*(\d{1,2})(?:\s*phút)?)?(?!\d)"
           r"(?!\s*(?:sau|qua|trước|nữa|liền|liên tục|đồng hồ|là)(?!" + L + r"))")
    for m in re.finditer(gio, s, flags=re.I):
        if re.search(r"(?<!" + L + r")(?:khoảng|trong|suốt|sau|hơn|gần|tầm|chừng|mất)\s+$", s[:m.start()], flags=re.I):
            continue
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) is not None else None
        if h <= 23 and (mi is None or mi <= 59):
            add(m.start(), m.end(), kind="time", hour=h, minute=mi)
    for m in re.finditer(r"(?<![\d.,:])(\d{1,2}):(\d{2})(?!\d)(?!\s*[ap]\.?\s*m)", s, flags=re.I):
        h, mi = int(m.group(1)), int(m.group(2))
        if h <= 23 and mi <= 59:
            add(m.start(), m.end(), kind="time", hour=h, minute=mi)
    return sorted(found, key=lambda x: x["start"])



# ---------- Đổi giờ VN -> ET (America/New_York, có DST) ----------
MONTH_FULL = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]
_ET = ZoneInfo("America/New_York")
_ET_TAIL = re.compile(r"^\s*(?:ET|EST|EDT|GMT|UTC|CET|CEST)(?!" + L + r")", re.I)
_MOD_AFTER = re.compile(r"^\s*(rạng\s+sáng|sáng|trưa|chiều|tối|đêm)(?!" + L + r")(?!\s*(?:nay|qua|mai|hôm)(?!" + L + r"))", re.I)
_MOD_BEFORE = re.compile(r"(?<!" + L + r")(rạng\s+sáng|sáng|trưa|chiều|tối|đêm)\s*$", re.I)
_VN_TAG = re.compile(r"^\s*[,(]?\s*(?:theo\s+)?(?:giờ\s*(?:VN|Việt\s*Nam)|(?:VN|Vietnam)\s*time)\s*\)?", re.I)
_DATE_LEAD = re.compile(r"(?<!" + L + r")(?:ngày|vào\s+ngày|vào|lúc)\s+$", re.I)
_GAP_AFTER = re.compile(
    r"^[\s,:–—\-(]*(?:(?:lúc|vào|ngày|rạng\s+sáng|sáng|trưa|chiều|tối|đêm)\s*)*"
    r"(?:thứ\s*(?:\d|hai|ba|tư|năm|sáu|bảy)\s*|chủ\s*nhật\s*)?[\s,:–—\-(]*$", re.I)


def _parse_ref(ref):
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", str(ref or ""))
    if m:
        return int(m.group(1)), int(m.group(2)), int(m.group(3))
    n = datetime.now(timezone.utc)
    return n.year, n.month, n.day


def _apply_day_part(h: int, mod) -> int:
    w = re.sub(r"\s+", " ", str(mod or "").lower())
    if not w:
        return h
    if w in ("chiều", "tối") and h < 12:
        return h + 12
    if w == "trưa" and 1 <= h <= 4:
        return h + 12
    if w == "đêm":
        if h == 12:
            return 0
        if 6 <= h < 12:
            return h + 12
    if w in ("sáng", "rạng sáng") and h == 12:
        return 0
    return h


def vn_to_et(year, month, day, hour, minute) -> dict:
    vn = datetime(year, month, day, tzinfo=timezone.utc) + timedelta(hours=hour - 7, minutes=minute)
    et = vn.astimezone(_ET)
    return {"year": et.year, "month": et.month, "day": et.day, "hour": et.hour, "minute": et.minute}


def et_label(et: dict, with_date: bool) -> str:
    h12 = et["hour"] % 12 or 12
    ap = "AM" if et["hour"] < 12 else "PM"
    out = f"{h12}:{et['minute']:02d} {ap} ET"
    if with_date:
        out += f" on {MONTH_FULL[et['month'] - 1]} {et['day']}"
    return out


def convert_vn_to_et(text: str, ref=None) -> dict:
    lines = [_convert_vn_line(ln, ref) for ln in str(text or "").split("\n")]
    return {"text": "\n".join(x["text"] for x in lines), "stripped": "\n".join(x["stripped"] for x in lines),
            "expected": [e for x in lines for e in x["expected"]]}



# "4h", "1h" có thể là khung nến. Chỉ coi là giờ đồng hồ khi có phút (20h30) hoặc ngữ cảnh giờ (lúc, sáng/chiều/tối/đêm, giờ VN, ngày đi liền).
_TF_BEFORE = re.compile(r"(?<!" + L + r")(?:nến|khung|biểu\s*đồ|chart|timeframe|H)\s*(?:\d+\s*[hg]\s*[,/&–—-]?\s*)*$", re.I)
_TF_AFTER = re.compile(r"^\s*(?:nến|khung|timeframe|candle)(?!" + L + r")", re.I)
_CTX_BEFORE = re.compile(r"(?<!" + L + r")(?:lúc|vào|từ|đến|tới|sau|trước|rạng\s+sáng|sáng|trưa|chiều|tối|đêm|giờ\s*(?:VN|Việt\s*Nam))\s*[\s,:–—-]*$", re.I)
_CTX_AFTER = re.compile(r"^\s*(?:rạng\s+sáng|sáng|trưa|chiều|tối|đêm)(?!" + L + r")|^\s*[,(]?\s*(?:giờ\s*(?:VN|Việt\s*Nam)|(?:VN|Vietnam)\s*time)", re.I)
_DATE_BEFORE = re.compile(r"(?<![\d/.,])\d{1,2}/\d{1,2}(?:/\d{2,4})?\s*[\s,:–—-]*(?:lúc\s*)?$")


def _is_timeframe_label(s: str, t: dict, dates: list) -> bool:
    raw = s[t["start"]:t["end"]]
    if not re.fullmatch(r"\s*\d{1,2}\s*[hg]\s*", raw, flags=re.I):
        return False
    before = s[max(0, t["start"] - 30):t["start"]]
    after = s[t["end"]:t["end"] + 20]
    if _TF_BEFORE.search(before) or _TF_AFTER.match(after):
        return True
    if _CTX_BEFORE.search(before) or _CTX_AFTER.match(after) or _DATE_BEFORE.search(before):
        return False
    for d in dates:
        if (d["start"] >= t["end"] and d["start"] - t["end"] <= 20) or (d["end"] <= t["start"] and t["start"] - d["end"] <= 20):
            return False
    return True


def _convert_vn_line(text: str, ref=None) -> dict:
    """Thay mỗi giờ VN (kèm ngày đi liền, "giờ VN") bằng dấu ⟦giờ ET⟧.
    Trả về {text (có dấu), stripped (bỏ mốc), expected (các mốc ET bản Anh phải có)}."""
    s = str(text or "")
    ry, rm, rd = _parse_ref(ref)
    items = vi_date_times(s)
    urls = [(m.start(), m.end()) for m in re.finditer(r"https?://\S+", s)]
    dates = [x for x in items if x["kind"] == "date"]
    used: set[int] = set()
    edits: list[dict] = []
    expected: list[dict] = []
    last_end = 0
    for t in [x for x in items if x["kind"] == "time"]:
        if any(_overlaps(t["start"], t["end"], a, b) for a, b in urls):
            continue
        if _ET_TAIL.match(s[t["end"]:]):
            continue
        if _is_timeframe_label(s, t, dates):
            continue
        start, end, mod = t["start"], t["end"], None
        m = _MOD_AFTER.match(s[end:])
        if m:
            mod = m.group(1)
            end += m.end()
        else:
            b = _MOD_BEFORE.search(s[:start])
            if b and start - len(b.group(0)) >= last_end:
                mod = b.group(1)
                start -= len(b.group(0))
        hour = _apply_day_part(t["hour"], mod)
        minute = t["minute"] or 0
        m = _VN_TAG.match(s[end:])
        if m:
            end += m.end()
        date = None
        for d in dates:
            if id(d) in used:
                continue
            if d["start"] >= end and d["start"] - end <= 20 and _GAP_AFTER.match(s[end:d["start"]]):
                opened = "(" in s[end:d["start"]]
                date, end = d, d["end"]
                if opened and s[end:end + 1] == ")":
                    end += 1
                tg = _VN_TAG.match(s[end:])
                if tg:
                    end += tg.end()
                break
        if date is None:
            for d in dates:
                if id(d) in used:
                    continue
                if d["end"] <= start and start - d["end"] <= 20 and d["start"] >= last_end and _GAP_AFTER.match(s[d["end"]:start]):
                    date, start = d, d["start"]
                    lead = _DATE_LEAD.search(s[last_end:start])
                    if lead:
                        start -= len(lead.group(0))
                    break
        if start < last_end:
            continue
        y, mo, dd = ry, rm, rd
        if date:
            mo, dd = date["month"], date["day"]
            if date.get("year") is not None:
                y = date["year"]
            else:
                y = ry + 1 if mo < rm - 6 else ry - 1 if mo > rm + 6 else ry
            used.add(id(date))
        et = vn_to_et(y, mo, dd, hour, minute)
        label = et_label(et, bool(date))
        edits.append({"start": start, "end": end, "label": label})
        expected.append({"hour": et["hour"], "minute": et["minute"],
                         "month": et["month"] if date else None, "day": et["day"] if date else None, "label": label})
        last_end = end
    marked, stripped, pos = "", "", 0
    for e in edits:
        marked += s[pos:e["start"]] + "⟦" + e["label"] + "⟧"
        stripped += s[pos:e["start"]] + " "
        pos = e["end"]
    marked += s[pos:]
    stripped += s[pos:]
    return {"text": marked, "stripped": stripped, "expected": expected}


def _hour12to24(h: int, ampm: str):
    pm = ampm.lower().startswith("p")
    if h < 1 or h > 12:
        return None
    if pm:
        return 12 if h == 12 else h + 12
    return 0 if h == 12 else h


def en_date_times(text: str) -> list[dict]:
    s = str(text or "")
    out: list[dict] = []
    for m in re.finditer(r"\b(" + MONTH_WORD + r")\.?\s+" + DAY_NUM + r"(?:,?\s+(\d{4})\b)?", s):
        d = int(m.group(2))
        if _valid_day(d):
            out.append({"kind": "date", "day": d, "month": MONTH_INDEX[m.group(1).lower()], "year": int(m.group(3)) if m.group(3) else None})
    for m in re.finditer(r"(?<![\d.,/])" + DAY_NUM + r"\s+(?:of\s+)?(" + MONTH_WORD + r")\b\.?(?:,?\s+(\d{4})\b)?", s):
        d = int(m.group(1))
        if _valid_day(d):
            out.append({"kind": "date", "day": d, "month": MONTH_INDEX[m.group(2).lower()], "year": int(m.group(3)) if m.group(3) else None})
    for m in re.finditer(r"\b(" + MONTH_WORD + r")\b\.?(?:\s+(\d{4})\b)?", s):
        out.append({"kind": "month", "month": MONTH_INDEX[m.group(1).lower()], "year": int(m.group(2)) if m.group(2) else None})
    for m in re.finditer(r"(?<![\d/.,])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])", s):
        mo, d = int(m.group(1)), int(m.group(2))
        y = m.group(3)
        if _valid_month(mo) and _valid_day(d):
            out.append({"kind": "date", "day": d, "month": mo, "year": int("20" + y if len(y) == 2 else y) if y else None})
    AMPM = r"([ap])\.?\s*m\.?(?![a-z])"
    spans: list[tuple[int, int]] = []
    for m in re.finditer(r"(?<![\d.,:])(\d{1,2})(?::(\d{2}))?\s*(?:[–—-]|to|and)\s*(\d{1,2})(?::(\d{2}))?\s*" + AMPM, s, flags=re.I):
        spans.append((m.start(), m.end()))
        for hh, mm in ((m.group(1), m.group(2)), (m.group(3), m.group(4))):
            h = _hour12to24(int(hh), m.group(5))
            mi = int(mm) if mm is not None else None
            if h is not None and (mi is None or mi <= 59):
                out.append({"kind": "time", "hour": h, "minute": mi})
    ampm_spans = list(spans)
    for m in re.finditer(r"(?<![\d.,:])(\d{1,2})(?:[:.](\d{2}))?\s*" + AMPM, s, flags=re.I):
        if any(a <= m.start() < b for a, b in spans):
            continue
        ampm_spans.append((m.start(), m.end()))
        h = _hour12to24(int(m.group(1)), m.group(3))
        mi = int(m.group(2)) if m.group(2) is not None else None
        if h is not None and (mi is None or mi <= 59):
            out.append({"kind": "time", "hour": h, "minute": mi})
    # 20:30, 20h30 (24h). Bỏ qua nếu đã đọc kèm AM/PM.
    for m in re.finditer(r"(?<![\d.,:])(\d{1,2})[:h](\d{2})(?!\d)", s):
        if any(a <= m.start() < b for a, b in ampm_spans):
            continue
        h, mi = int(m.group(1)), int(m.group(2))
        if h <= 23 and mi <= 59:
            out.append({"kind": "time", "hour": h, "minute": mi})
    return out


def _same_year(src, dst) -> bool:
    return src.get("year") is None or dst.get("year") is None or src["year"] == dst["year"]


def _covered_by(vi_item: dict, en_items: list[dict]) -> set[str]:
    covered: set[str] = set()

    def month_named(mo):
        return any(e["kind"] in ("month", "date") and e["month"] == mo for e in en_items)

    if vi_item["kind"] == "date":
        same_date = any(e["kind"] == "date" and e["day"] == vi_item["day"] and e["month"] == vi_item["month"] and _same_year(vi_item, e) for e in en_items)
        if same_date:
            covered.add("day")
        if same_date or month_named(vi_item["month"]):
            covered.add("month")
    elif vi_item["kind"] == "month":
        if month_named(vi_item["month"]):
            covered.add("month")
    elif vi_item["kind"] == "time":
        same = [e for e in en_items if e["kind"] == "time" and e["hour"] == vi_item["hour"]]
        if vi_item["minute"] is None:
            if same:
                covered.add("hour")
        else:
            if any(e["minute"] == vi_item["minute"] for e in same):
                covered.update(("hour", "minute"))
            elif vi_item["minute"] == 0 and any(e["minute"] is None for e in same):
                covered.update(("hour", "minute"))
    return covered


def _component_role(vi_item: dict, span: dict):
    raw = span["raw"]
    n = int(raw) if raw.isdigit() else None
    if n is None:
        return None
    if vi_item["kind"] == "date":
        if vi_item.get("year") is not None and len(raw) == 4 and n == vi_item["year"]:
            return "year"
        if n == vi_item["day"] and n != vi_item["month"]:
            return "day"
        if n == vi_item["month"] and n != vi_item["day"]:
            return "month"
        return "day" if n == vi_item["day"] else "month"
    if vi_item["kind"] == "month":
        if vi_item.get("year") is not None and len(raw) == 4 and n == vi_item["year"]:
            return "year"
        return "month"
    if vi_item["kind"] == "time":
        if n == vi_item["hour"] and not (vi_item["minute"] is not None and n == vi_item["minute"]):
            return "hour"
        if vi_item["minute"] is not None and n == vi_item["minute"]:
            return "minute"
        return "hour"
    return None


def missing_et_times(src: str, dst: str, ref=None) -> list[str]:
    """Kiểm riêng từng cặp trường: giờ ET phải có ngay trong trường đó."""
    conv = convert_vn_to_et(src, ref)
    if not conv["expected"]:
        return []
    en = en_date_times(str(dst or ""))
    out: list[str] = []
    for e in conv["expected"]:
        time_ok = any(x["kind"] == "time" and x["hour"] == e["hour"]
                      and (x["minute"] == e["minute"] or (e["minute"] == 0 and x["minute"] is None)) for x in en)
        date_ok = e["day"] is None or any(x["kind"] == "date" and x["day"] == e["day"] and x["month"] == e["month"] for x in en)
        if not (time_ok and date_ok) and e["label"] not in out:
            out.append(e["label"])
    return out


def missing_numbers(src: str, dst: str, ref=None) -> list[str]:
    conv = convert_vn_to_et(src, ref)
    src_s, dst_s = conv["stripped"], str(dst or "")
    have = set(number_values(dst_s))
    src_nums = number_spans(src_s)
    vi = vi_date_times(src_s)
    en = en_date_times(dst_s) if (vi or conv["expected"]) else []
    covered_ids: set[int] = set()
    for item in vi:
        covered = _covered_by(item, en)
        for s in src_nums:
            if s["start"] >= item["start"] and s["end"] <= item["end"]:
                role = _component_role(item, s)
                if role and role in covered:
                    covered_ids.add(id(s))
    missing: list[str] = []
    for n in src_nums:
        v = n["value"]
        if v in have:
            continue
        m = re.fullmatch(r"(\d+)k(\d+)", v, flags=re.I)
        if m and str(int(m.group(1)) * 1000 + int(m.group(2)) * 100) in have:
            continue
        if len(v) < 2:
            continue
        occurrences = [s for s in src_nums if s["value"] == v]
        if all(id(s) in covered_ids for s in occurrences):
            continue
        if v not in missing:
            missing.append(v)
    for e in conv["expected"]:
        time_ok = any(x["kind"] == "time" and x["hour"] == e["hour"]
                      and (x["minute"] == e["minute"] or (e["minute"] == 0 and x["minute"] is None)) for x in en)
        date_ok = e["day"] is None or any(x["kind"] == "date" and x["day"] == e["day"] and x["month"] == e["month"] for x in en)
        if not (time_ok and date_ok) and e["label"] not in missing:
            missing.append(e["label"])
    return missing

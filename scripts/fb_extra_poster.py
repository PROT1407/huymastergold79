#!/usr/bin/env python3
"""Đăng tin ngoài lề (địa chính trị, chiến sự, ngân hàng TW, dầu mỏ, USD, kinh tế thế giới...)
lên Fanpage Facebook H79 với luồng duyệt qua Telegram và tự đăng sau 45 phút.

Chạy hoàn toàn trên GitHub Actions (miễn phí, không tốn ngạch Grok Bot, không dùng Render).
Công tắc ẩn: data/features.json -> "facebookExtraPosts": false (mặc định tắt = không làm gì).

Chế độ:
  --draft                  Quét tin thế giới mới, viết 1 bài tiếng Việt + thẻ ảnh H79,
                           gửi Telegram riêng cho anh Huy kèm nút ✅ Duyệt / ❌ Bỏ.
  --poll                   Kiểm tra phản hồi Telegram (/start, nút Duyệt/Bỏ) và tự động
                           đăng các bài chờ duyệt quá 45 phút (trừ giờ yên lặng 23:30–06:30 VN).
  --dry-run-samples DIR    Chạy thử tạo bài mẫu từ tin thật + ảnh PNG vào thư mục DIR,
                           KHÔNG gửi Telegram, KHÔNG đăng Facebook, KHÔNG sửa state.
"""
from __future__ import annotations

import argparse
import datetime as dt
import email.utils
import html
import json
import os
import re
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

import fb_card_image

VN_TZ = dt.timezone(dt.timedelta(hours=7))
FEATURE_KEY = "facebookExtraPosts"
CAP_KEY = "facebookExtraMaxPerDay"
DEFAULT_DAILY_CAP = 4
DEFAULT_TIMEOUT_MIN = 45
QUIET_START_MIN = 23 * 60 + 30  # 23:30 VN
QUIET_END_MIN = 6 * 60 + 30     # 06:30 VN
MAX_ARTICLE_AGE_H = 30
KEEP_SEEN = 400
KEEP_HISTORY = 200

GRAPH_PHOTOS = "https://graph.facebook.com/v21.0/{page}/photos"
TG_API = "https://api.telegram.org/bot{token}/{method}"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

PRIVATE_RE = re.compile(r"\bBB\s*90\b|\bMA\s*34\b|\bMA\s*89\b", re.I)
MD_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
TAG_RE = re.compile(r"<[^>]+>")

RSS_FEEDS = [
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    ("CNBC World", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100727362"),
    ("CNBC Economy", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    (
        "Google News · Gold & Geopolitics",
        "https://news.google.com/rss/search?q=(gold+OR+geopolitics+OR+%22central+bank%22+OR+%22crude+oil%22+OR+%22middle+east%22+OR+fed)+when:1d&hl=en-US&gl=US&ceid=US:en",
    ),
    (
        "Google News · Macro & Demand",
        "https://news.google.com/rss/search?q=(%22china+gold%22+OR+%22india+gold%22+OR+%22dollar+index%22+OR+sanctions+OR+tariffs+OR+opec)+when:1d&hl=en-US&gl=US&ceid=US:en",
    ),
]

RELEVANCE_KEYWORDS = (
    "gold", "bullion", "xau", "fed", "federal reserve", "ecb", "boj", "pboc",
    "central bank", "interest rate", "inflation", "treasury", "yield", "dollar",
    "usd", "oil", "crude", "brent", "opec", "war", "strike", "missile", "ceasefire",
    "sanction", "tariff", "trade war", "china", "india", "russia", "ukraine",
    "iran", "israel", "gaza", "middle east", "taiwan", "nato", "geopolitic",
    "debt", "deficit", "recession", "economy", "markets", "safe haven", "silver",
    "trump", "pentagon", "kremlin", "beijing",
)


# ---------------- Đường dẫn & cấu hình ----------------

def root_dir() -> Path:
    return Path(os.environ.get("FB_EXTRA_ROOT") or Path(__file__).resolve().parent.parent)


def features_path() -> Path:
    return Path(os.environ.get("FB_EXTRA_FEATURES") or root_dir() / "data" / "features.json")


def macro_path() -> Path:
    return Path(os.environ.get("FB_EXTRA_MACRO") or root_dir() / "data" / "macro-news.json")


def state_path() -> Path:
    return Path(os.environ.get("FB_EXTRA_STATE") or root_dir() / "data" / "fb-extra-state.json")


def now_vn() -> dt.datetime:
    override = (os.environ.get("FB_EXTRA_NOW_ISO") or "").strip()
    if override:
        parsed = dt.datetime.fromisoformat(override.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=VN_TZ)
        return parsed.astimezone(VN_TZ)
    return dt.datetime.now(VN_TZ)


def timeout_minutes() -> int:
    try:
        return max(1, int(os.environ.get("FB_EXTRA_TIMEOUT_MIN") or DEFAULT_TIMEOUT_MIN))
    except ValueError:
        return DEFAULT_TIMEOUT_MIN


def is_dry_run() -> bool:
    return (os.environ.get("DRY_RUN") or "").strip() == "1"


def read_json(path: Path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def write_json(path: Path, data) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def is_enabled() -> bool:
    f = read_json(features_path(), {})
    return isinstance(f, dict) and bool(f.get(FEATURE_KEY, False))


def daily_cap() -> int:
    env_v = (os.environ.get("FB_EXTRA_MAX_PER_DAY") or "").strip()
    if env_v:
        try:
            return max(1, min(10, int(env_v)))
        except ValueError:
            pass
    f = read_json(features_path(), {})
    if isinstance(f, dict) and CAP_KEY in f:
        try:
            return max(1, min(10, int(f[CAP_KEY])))
        except (ValueError, TypeError):
            pass
    return DEFAULT_DAILY_CAP


def is_quiet_hours(now: dt.datetime | None = None) -> bool:
    t = (now or now_vn()).astimezone(VN_TZ)
    mins = t.hour * 60 + t.minute
    return mins >= QUIET_START_MIN or mins < QUIET_END_MIN


# ---------------- Bảo mật: che toàn bộ token ----------------

def redact_secrets(text: str) -> str:
    s = str(text or "")
    for key in ("FB_PAGE_ACCESS_TOKEN", "TELEGRAM_BOT_TOKEN", "GEMINI_API_KEY", "H79_RUN_TOKEN"):
        val = (os.environ.get(key) or "").strip()
        if val and len(val) >= 6:
            s = s.replace(val, "[REDACTED]")
    s = re.sub(r"bot\d+:[A-Za-z0-9_-]{16,}", "bot[REDACTED]", s)
    s = re.sub(r"EAA[A-Za-z0-9]{20,}", "[REDACTED_FB_TOKEN]", s)
    s = re.sub(r"AIza[A-Za-z0-9_-]{20,}", "[REDACTED_GEMINI_KEY]", s)
    s = re.sub(r"(access_token|key)=[^&\s]+", r"\1=[REDACTED]", s, flags=re.I)
    return s


def log(msg: str) -> None:
    print(redact_secrets(msg))


# ---------------- Trạng thái & chống trùng ----------------

def default_state() -> dict:
    return {
        "admin_chat_id": "",
        "tg_offset": 0,
        "pending": [],
        "history": [],
        "seen_urls": [],
        "seen_titles": [],
    }


def load_state() -> dict:
    j = read_json(state_path(), {})
    if not isinstance(j, dict):
        j = {}
    st = default_state()
    st["admin_chat_id"] = str(j.get("admin_chat_id") or "").strip()
    try:
        st["tg_offset"] = int(j.get("tg_offset") or 0)
    except (ValueError, TypeError):
        st["tg_offset"] = 0
    st["pending"] = [x for x in (j.get("pending") or []) if isinstance(x, dict)]
    st["history"] = [x for x in (j.get("history") or []) if isinstance(x, dict)][-KEEP_HISTORY:]
    st["seen_urls"] = [str(x) for x in (j.get("seen_urls") or []) if x][-KEEP_SEEN:]
    st["seen_titles"] = [str(x) for x in (j.get("seen_titles") or []) if x][-KEEP_SEEN:]
    return st


def save_state(st: dict) -> None:
    st["history"] = st.get("history", [])[-KEEP_HISTORY:]
    st["seen_urls"] = st.get("seen_urls", [])[-KEEP_SEEN:]
    st["seen_titles"] = st.get("seen_titles", [])[-KEEP_SEEN:]
    write_json(state_path(), st)


def canonical_url(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    try:
        p = urllib.parse.urlsplit(u)
        q_pairs = [
            (k, v)
            for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=False)
            if not k.lower().startswith(("utm_", "fbclid", "gclid", "oc", "ref"))
        ]
        host = p.netloc.lower().lstrip("www.")
        path = p.path.rstrip("/")
        return urllib.parse.urlunsplit((p.scheme.lower() or "https", host, path, urllib.parse.urlencode(q_pairs), ""))
    except Exception:
        return u.lower()


def _strip_accents(s: str) -> str:
    nfkd = unicodedata.normalize("NFKD", s or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch)).replace("đ", "d").replace("Đ", "D")


_STOPWORDS = {
    "the", "and", "for", "with", "that", "from", "this", "into", "over", "after",
    "amid", "says", "said", "will", "have", "has", "are", "was", "were", "new",
    "cua", "cho", "voi", "khi", "sau", "truoc", "trong", "nhung", "cac", "mot",
    "dang", "duoc", "nhu", "the", "gioi", "tin", "tuc", "vang", "gold",
}


def title_tokens(title: str) -> set[str]:
    clean = _strip_accents(title or "").lower()
    words = re.findall(r"[a-z0-9]{3,}", clean)
    return {w for w in words if w not in _STOPWORDS}


def titles_similar(a: str, b: str, threshold: float = 0.45) -> bool:
    ta, tb = title_tokens(a), title_tokens(b)
    if len(ta) < 3 or len(tb) < 3:
        return False
    inter = len(ta & tb)
    union = len(ta | tb)
    return (inter / max(1, union)) >= threshold


def load_web_macro_seen() -> tuple[set[str], list[str]]:
    j = read_json(macro_path(), {})
    items = (j.get("items") or []) if isinstance(j, dict) else []
    urls: set[str] = set()
    titles: list[str] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        for key in ("source_url", "url", "link"):
            v = it.get(key)
            if isinstance(v, str) and v.strip():
                urls.add(canonical_url(v))
        src = it.get("source")
        if isinstance(src, dict) and src.get("url"):
            urls.add(canonical_url(str(src["url"])))
        for key in ("title", "title_en"):
            t = it.get(key)
            if isinstance(t, str) and t.strip():
                titles.append(t.strip())
    return urls, titles


def is_duplicate_story(url: str, title: str, state: dict, web_urls: set[str], web_titles: list[str]) -> bool:
    cu = canonical_url(url)
    seen_urls = set(state.get("seen_urls") or []) | web_urls
    for d in state.get("pending") or []:
        if d.get("source_url"):
            seen_urls.add(canonical_url(d["source_url"]))
    if cu and cu in seen_urls:
        return True

    all_titles = list(state.get("seen_titles") or []) + list(web_titles)
    for d in state.get("pending") or []:
        for k in ("source_title", "card_headline"):
            if d.get(k):
                all_titles.append(str(d[k]))
    for old in all_titles:
        if titles_similar(title, old):
            return True
    return False


def count_published_today(state: dict, now: dt.datetime | None = None) -> int:
    today = (now or now_vn()).astimezone(VN_TZ).strftime("%Y-%m-%d")
    n = 0
    for h in state.get("history") or []:
        if h.get("status") in ("posted", "auto_posted") and h.get("vn_date") == today:
            n += 1
    return n


# ---------------- Thu thập RSS uy tín ----------------

def _clean_html(raw: str) -> str:
    txt = html.unescape(raw or "")
    txt = TAG_RE.sub(" ", txt)
    return re.sub(r"\s+", " ", txt).strip()


def _parse_pubdate(raw: str) -> dt.datetime | None:
    if not raw:
        return None
    try:
        d = email.utils.parsedate_to_datetime(raw)
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(VN_TZ)
    except Exception:
        pass
    try:
        d = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=dt.timezone.utc)
        return d.astimezone(VN_TZ)
    except Exception:
        return None


def _http_get_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; H79NewsBot/1.0; +https://h79gold.com)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def parse_rss_xml(xml_text: str, default_source: str, now: dt.datetime | None = None) -> list[dict]:
    ref_now = (now or now_vn()).astimezone(VN_TZ)
    out: list[dict] = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out

    items = root.findall(".//item")
    if not items:
        items = root.findall(".//{http://www.w3.org/2005/Atom}entry")

    for it in items:
        title = _clean_html(
            (it.findtext("title") or it.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
        )
        link = (it.findtext("link") or "").strip()
        if not link:
            link_el = it.find("{http://www.w3.org/2005/Atom}link")
            if link_el is not None:
                link = (link_el.attrib.get("href") or "").strip()
        desc = _clean_html(
            it.findtext("description")
            or it.findtext("{http://www.w3.org/2005/Atom}summary")
            or ""
        )
        pub_raw = (
            it.findtext("pubDate")
            or it.findtext("{http://www.w3.org/2005/Atom}updated")
            or it.findtext("{http://www.w3.org/2005/Atom}published")
            or ""
        )
        pub_dt = _parse_pubdate(pub_raw)
        if pub_dt and (ref_now - pub_dt).total_seconds() > MAX_ARTICLE_AGE_H * 3600:
            continue

        src_el = it.find("source")
        source_name = _clean_html(src_el.text) if (src_el is not None and src_el.text) else default_source
        if default_source.startswith("Google News") and " - " in title:
            parts = title.rsplit(" - ", 1)
            if len(parts[1]) <= 40:
                title = parts[0].strip()
                if not source_name or source_name.startswith("Google News"):
                    source_name = parts[1].strip()

        if not title or not link:
            continue

        hay = f"{title} {desc}".lower()
        score = sum(1 for kw in RELEVANCE_KEYWORDS if kw in hay)
        if score <= 0:
            continue

        out.append({
            "title": title,
            "summary": desc[:420],
            "url": link,
            "source_name": source_name,
            "published_at": pub_dt.isoformat() if pub_dt else "",
            "score": score,
        })
    return out


def fetch_candidates(state: dict, now: dt.datetime | None = None) -> list[dict]:
    web_urls, web_titles = load_web_macro_seen()
    raw: list[dict] = []
    for name, url in RSS_FEEDS:
        try:
            xml_txt = _http_get_text(url, timeout=15)
            raw.extend(parse_rss_xml(xml_txt, name, now=now))
        except Exception as ex:
            log(f"RSS {name} lỗi (bỏ qua): {type(ex).__name__}")

    raw.sort(key=lambda x: (x.get("score", 0), x.get("published_at", "")), reverse=True)

    fresh: list[dict] = []
    batch_urls: set[str] = set()
    batch_titles: list[str] = []
    for c in raw:
        cu = canonical_url(c["url"])
        if cu in batch_urls or any(titles_similar(c["title"], t) for t in batch_titles):
            continue
        if is_duplicate_story(c["url"], c["title"], state, web_urls, web_titles):
            continue
        batch_urls.add(cu)
        batch_titles.append(c["title"])
        fresh.append(c)
        if len(fresh) >= 10:
            break
    return fresh


# ---------------- Kiểm tra số liệu chống bịa số ----------------

_NUM_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)?%?")
_IGNORED_NUMS = {"79", "45", "24", "7", "1", "2", "3", "4", "5", "2025", "2026", "2027", "2028"}


def _norm_num(tok: str) -> str:
    t = tok.strip().rstrip("%").replace(",", ".")
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        f = float(t)
        return f"{f:g}"
    except ValueError:
        return t


def extract_numbers(text: str) -> set[str]:
    no_url = re.sub(r"https?://\S+", " ", text or "")
    no_url = re.sub(r"H79\w*|#\w+", " ", no_url, flags=re.I)
    # Bỏ qua ngày/tháng lịch tiếng Việt (VD: tháng 12, ngày 30/12, 30/12/2026, thứ 4)
    no_url = re.sub(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", no_url)
    no_url = re.sub(r"\b(?:tháng|ngày|quý|thứ)\s+\d{1,2}\b", " ", no_url, flags=re.I)
    out: set[str] = set()
    for m in _NUM_RE.findall(no_url):
        n = _norm_num(m)
        if n not in _IGNORED_NUMS:
            out.add(n)
    return out


def ungrounded_numbers(draft_text: str, source_text: str) -> set[str]:
    draft_nums = extract_numbers(draft_text)
    if not draft_nums:
        return set()
    src_nums = extract_numbers(source_text)
    return draft_nums - src_nums


def sanitize_post_text(text: str) -> str:
    s = MD_LINK_RE.sub(lambda m: m.group(2), text or "")
    s = PRIVATE_RE.sub("", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


# ---------------- Gọi Gemini viết bài tiếng Việt tự nhiên ----------------

def _call_gemini(prompt: str, api_key: str, model: str | None = None) -> str:
    import time as _time
    models = [model] if model else [
        (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip(),
        "gemini-3.1-flash-lite",
        "gemini-flash-lite-latest",
        "gemini-3.5-flash",
    ]
    last_err = None
    for m in models:
        if not m:
            continue
        url = GEMINI_URL.format(model=urllib.parse.quote(m))
        body = json.dumps({
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": 0.45,
                "maxOutputTokens": 1200,
                "responseMimeType": "application/json",
            },
        }).encode("utf-8")
        for delay in (0, 3, 8):
            if delay:
                _time.sleep(delay)
            req = urllib.request.Request(
                url,
                data=body,
                headers={
                    "Content-Type": "application/json",
                    "x-goog-api-key": api_key,
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                cands = data.get("candidates") or []
                if not cands:
                    break
                parts = (cands[0].get("content") or {}).get("parts") or []
                txt = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
                if txt:
                    return txt
                break
            except urllib.error.HTTPError as ex:
                last_err = ex
                log(f"Gemini ({m}) HTTP {ex.code}")
                if ex.code in (429, 500, 503):
                    continue
                break
            except Exception as ex:
                last_err = ex
                log(f"Gemini ({m}) lỗi: {type(ex).__name__}")
                break
    raise RuntimeError(f"Gemini failed: {type(last_err).__name__ if last_err else 'empty'}")


def _parse_json_obj(raw: str) -> dict:
    s = (raw or "").strip()
    fence = chr(96) * 3
    if s.startswith(fence):
        s = re.sub(r"^" + fence + r"(?:json)?\s*|\s*" + fence + r"$", "", s, flags=re.S).strip()
    start = s.find("{")
    end = s.rfind("}")
    if start != -1 and end != -1 and end > start:
        s = s[start : end + 1]
    obj = json.loads(s)
    if not isinstance(obj, dict):
        raise ValueError("Gemini JSON is not an object")
    return obj


def build_gemini_prompt(candidates: list[dict], feedback: str = "") -> str:
    lines = []
    for idx, c in enumerate(candidates):
        lines.append(
            f"[{idx}] Nguồn: {c['source_name']}\n"
            f"Tiêu đề: {c['title']}\n"
            f"Tóm tắt: {c['summary']}\n"
            f"URL: {c['url']}"
        )
    joined = "\n\n".join(lines)
    extra_fb = f"\nLƯU Ý SỬA LỖI LẦN TRƯỚC: {feedback}\n" if feedback else ""
    return (
        "Bạn là biên tập viên marketing cho Fanpage Facebook H79Gold (h79gold.com) chuyên về vàng thế giới (XAUUSD).\n"
        "Nhiệm vụ: Chọn ĐÚNG 1 tin đáng chú ý nhất trong danh sách bên dưới (tin thế giới ngoài lề: địa chính trị, "
        "chiến sự, chính trị, ngân hàng trung ương, USD, dầu mỏ, nhu cầu vàng Trung Quốc/Ấn Độ, thuế quan, sự kiện lớn "
        "có liên quan gần hoặc xa tới tâm lý thị trường vàng). Nếu không có tin nào thực sự đáng đăng, trả về {\"skip\": true}.\n\n"
        "QUY TẮC BẮT BUỘC:\n"
        "1. Viết tiếng Việt tự nhiên như người thật có kinh nghiệm thị trường viết, ngắn gọn (110–190 từ), thu hút đọc ngay từ câu đầu. "
        "KHÔNG sáo rỗng kiểu AI, KHÔNG vẽ vời làm quá, KHÔNG giật gân bịa đặt.\n"
        "2. TUYỆT ĐỐI KHÔNG BỊA SỐ LIỆU: chỉ dùng đúng các con số có mặt trong tiêu đề/tóm tắt của bài nguồn đã chọn. "
        "Nếu bài nguồn không nêu số cụ thể thì viết theo diễn biến định tính, KHÔNG tự thêm phần trăm hay mức giá.\n"
        "3. KHÔNG đưa lệnh giao dịch (không viết BÁN, MUA, SL, TP), KHÔNG nhắc chỉ báo nội bộ (BB90, MA34, MA89), "
        "KHÔNG dùng Markdown [chữ](link) — link phải là URL trần.\n"
        "4. Ghi rõ tên báo nguồn uy tín + URL trần của bài nguồn, kèm 1 câu ngắn mời theo dõi bảng tin & nhận định tại https://h79gold.com/ "
        "và 2–4 hashtag gọn (#VangTheGioi #XAUUSD #H79Gold ...).\n"
        "5. Trả về đúng 1 đối tượng JSON với các khóa:\n"
        "   - skip (boolean)\n"
        "   - picked_index (int, chỉ số bài trong danh sách)\n"
        "   - category (string, tối đa 22 ký tự, VD: ĐỊA CHÍNH TRỊ, CHIẾN SỰ, NGÂN HÀNG TW, DẦU MỎ, KINH TẾ THẾ GIỚI, VÀNG & USD)\n"
        "   - card_headline (string, tiêu đề tiếng Việt ngắn gọn <= 78 ký tự để in lên ảnh thẻ)\n"
        "   - card_subtitle (string, 1 câu ngắn <= 105 ký tự nêu góc nhìn liên hệ tới vàng để in lên ảnh thẻ)\n"
        "   - post_text (string, toàn bộ nội dung bài đăng Facebook tiếng Việt)\n"
        f"{extra_fb}\n"
        "DANH SÁCH TIN NGUỒN:\n"
        f"{joined}"
    )


def draft_with_gemini(candidates: list[dict], api_key: str) -> dict | None:
    if not candidates:
        return None
    feedback = ""
    for attempt in range(2):
        raw = _call_gemini(build_gemini_prompt(candidates, feedback=feedback), api_key)
        obj = _parse_json_obj(raw)
        if obj.get("skip"):
            return None
        try:
            idx = int(obj.get("picked_index", 0))
        except (ValueError, TypeError):
            idx = 0
        if idx < 0 or idx >= len(candidates):
            idx = 0
        picked = candidates[idx]
        post_text = sanitize_post_text(str(obj.get("post_text") or ""))
        headline = sanitize_post_text(str(obj.get("card_headline") or ""))[:85]
        subtitle = sanitize_post_text(str(obj.get("card_subtitle") or ""))[:115]
        category = sanitize_post_text(str(obj.get("category") or "TIN THẾ GIỚI")).upper()[:26]

        if not post_text or not headline:
            feedback = "Thiếu post_text hoặc card_headline."
            continue

        url_base = picked["url"].split("?")[0]
        if picked["url"] not in post_text and url_base not in post_text:
            post_text = f"{post_text}\n\nNguồn: {picked['source_name']} – {picked['url']}"
        elif picked["source_name"].lower() not in post_text.lower():
            post_text = f"{post_text}\nNguồn: {picked['source_name']}"

        src_blob = f"{picked['title']} {picked['summary']}"
        bad_nums = ungrounded_numbers(f"{headline} {subtitle} {post_text}", src_blob)
        if bad_nums:
            log(f"Phát hiện số không có trong nguồn (lần {attempt + 1}): {sorted(bad_nums)}")
            feedback = f"Các con số {sorted(bad_nums)} không có trong bài nguồn. Hãy viết lại và bỏ hoàn toàn mọi con số không xuất hiện trong bài nguồn."
            continue

        return {
            "id": uuid.uuid4().hex[:10],
            "status": "pending",
            "created_at": now_vn().isoformat(),
            "vn_date": now_vn().strftime("%Y-%m-%d"),
            "category": category or "TIN THẾ GIỚI",
            "card_headline": headline,
            "card_subtitle": subtitle,
            "post_text": post_text,
            "source_name": picked["source_name"],
            "source_url": picked["url"],
            "source_title": picked["title"],
        }
    log("Bỏ qua lượt này vì Gemini vẫn xuất hiện số ngoài nguồn.")
    return None


# ---------------- Multipart HTTP helper ----------------

def _multipart_form(fields: dict[str, str], file_field: str, filename: str, file_bytes: bytes, mime: str = "image/png") -> tuple[bytes, str]:
    boundary = "----H79Boundary" + uuid.uuid4().hex
    chunks: list[bytes] = []
    for k, v in fields.items():
        chunks.append(f"--{boundary}\r\n".encode())
        chunks.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        chunks.append(str(v).encode("utf-8"))
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}\r\n".encode())
    chunks.append(f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode())
    chunks.append(f"Content-Type: {mime}\r\n\r\n".encode())
    chunks.append(file_bytes)
    chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode())
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


# ---------------- Facebook Graph API ----------------

def fb_creds() -> tuple[str, str]:
    return (
        (os.environ.get("FB_PAGE_ID") or "").strip(),
        (os.environ.get("FB_PAGE_ACCESS_TOKEN") or "").strip(),
    )


def build_draft_card_bytes(draft: dict) -> bytes:
    created = draft.get("created_at") or ""
    date_label = ""
    if created:
        try:
            d = dt.datetime.fromisoformat(created).astimezone(VN_TZ)
            date_label = d.strftime("%d/%m/%Y · %H:%M giờ VN")
        except ValueError:
            pass
    return fb_card_image.render_card_bytes(
        headline=draft.get("card_headline") or draft.get("source_title") or "",
        subtitle=draft.get("card_subtitle") or "",
        category=draft.get("category") or "TIN THẾ GIỚI",
        source_name=draft.get("source_name") or "",
        date_label=date_label,
    )


def post_to_facebook(draft: dict) -> str:
    if is_dry_run():
        return "DRY_RUN_FB_ID"
    page_id, token = fb_creds()
    if not (page_id and token):
        raise RuntimeError("Thiếu FB_PAGE_ID hoặc FB_PAGE_ACCESS_TOKEN")

    img_bytes = build_draft_card_bytes(draft)
    url = GRAPH_PHOTOS.format(page=urllib.parse.quote(page_id))
    body, content_type = _multipart_form(
        fields={"caption": draft["post_text"], "access_token": token},
        file_field="source",
        filename=f"h79-{draft['id']}.png",
        file_bytes=img_bytes,
    )
    req = urllib.request.Request(url, data=body, headers={"Content-Type": content_type}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        return str(data.get("post_id") or data.get("id") or "")
    except urllib.error.HTTPError as ex:
        err_body = ""
        try:
            err_body = ex.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError(redact_secrets(f"FB HTTP {ex.code}: {err_body}"))


# ---------------- Telegram Approval API ----------------

def tg_token() -> str:
    return (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()


def resolve_admin_chat_id(state: dict) -> str:
    env_cid = (os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or "").strip()
    if env_cid:
        return env_cid
    return str(state.get("admin_chat_id") or "").strip()


def tg_call(method: str, payload: dict | None = None, photo_bytes: bytes | None = None) -> dict:
    tok = tg_token()
    if not tok:
        raise RuntimeError("Thiếu TELEGRAM_BOT_TOKEN")
    url = TG_API.format(token=tok, method=method)
    if photo_bytes is not None:
        fields = {k: (json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else str(v)) for k, v in (payload or {}).items()}
        body, ctype = _multipart_form(fields, "photo", "h79-card.png", photo_bytes)
        req = urllib.request.Request(url, data=body, headers={"Content-Type": ctype}, method="POST")
    else:
        body = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as ex:
        err_body = ""
        try:
            err_body = ex.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        raise RuntimeError(redact_secrets(f"TG {method} HTTP {ex.code}: {err_body}"))


def send_approval_request(draft: dict, chat_id: str) -> int:
    if is_dry_run():
        return 999999
    img_bytes = build_draft_card_bytes(draft)
    t_min = timeout_minutes()
    header = f"📝 DUYỆT BÀI FANPAGE NGOÀI LỀ (#{draft['id']})\n"
    footer = f"\n\n⏳ Tự động đăng sau {t_min} phút nếu anh chưa bấm."
    full_text = header + "\n" + draft["post_text"] + footer
    markup = {
        "inline_keyboard": [[
            {"text": "✅ Duyệt đăng ngay", "callback_data": f"fbx:approve:{draft['id']}"},
            {"text": "❌ Bỏ bài này", "callback_data": f"fbx:reject:{draft['id']}"},
        ]]
    }
    if len(full_text) <= 1000:
        res = tg_call("sendPhoto", {"chat_id": chat_id, "caption": full_text, "reply_markup": markup}, photo_bytes=img_bytes)
        return int((res.get("result") or {}).get("message_id") or 0)

    tg_call("sendPhoto", {"chat_id": chat_id, "caption": f"🖼️ Ảnh thẻ bài #{draft['id']} – {draft['card_headline']}"}, photo_bytes=img_bytes)
    res = tg_call("sendMessage", {"chat_id": chat_id, "text": full_text[:4000], "reply_markup": markup, "disable_web_page_preview": True})
    return int((res.get("result") or {}).get("message_id") or 0)


def _mark_seen(state: dict, draft: dict) -> None:
    cu = canonical_url(draft.get("source_url") or "")
    if cu and cu not in state["seen_urls"]:
        state["seen_urls"].append(cu)
    for k in ("source_title", "card_headline"):
        t = (draft.get(k) or "").strip()
        if t and t not in state["seen_titles"]:
            state["seen_titles"].append(t)


def _archive_draft(state: dict, draft: dict, status: str, now: dt.datetime, fb_post_id: str = "") -> None:
    _mark_seen(state, draft)
    state["history"].append({
        "id": draft.get("id"),
        "status": status,
        "vn_date": now.astimezone(VN_TZ).strftime("%Y-%m-%d"),
        "decided_at": now.astimezone(VN_TZ).isoformat(),
        "source_url": draft.get("source_url") or "",
        "card_headline": draft.get("card_headline") or "",
        "fb_post_id": fb_post_id,
    })


# ---------------- Luồng chính: --draft ----------------

def run_draft(now: dt.datetime | None = None) -> int:
    ref_now = (now or now_vn()).astimezone(VN_TZ)
    if not is_enabled():
        log("facebookExtraPosts đang tắt – bỏ qua.")
        return 0
    if is_quiet_hours(ref_now):
        log(f"Đang trong giờ yên lặng ({ref_now.strftime('%H:%M')} VN) – không tạo bài nháp.")
        return 0

    state = load_state()
    cap = daily_cap()
    pub_today = count_published_today(state, ref_now)
    pend_count = len(state["pending"])
    if pub_today + pend_count >= cap:
        log(f"Đã đạt giới hạn {cap} bài ngoài lề/ngày (đã đăng={pub_today}, chờ duyệt={pend_count}) – bỏ qua.")
        return 0

    chat_id = resolve_admin_chat_id(state)
    if not chat_id and not is_dry_run():
        log("Chưa có TELEGRAM_ADMIN_CHAT_ID (anh Huy cần nhắn /start cho @H79TinDoBot một lần). Bỏ qua lượt này.")
        return 0

    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        log("Thiếu GEMINI_API_KEY – bỏ qua lượt tạo bài ngoài lề.")
        return 0

    candidates = fetch_candidates(state, now=ref_now)
    if not candidates:
        log("Không có tin thế giới mới phù hợp để đăng.")
        return 0

    draft = draft_with_gemini(candidates, api_key)
    if not draft:
        log("Gemini bỏ qua – không có tin đủ hấp dẫn trong lượt này.")
        return 0

    draft["created_at"] = ref_now.isoformat()
    draft["vn_date"] = ref_now.strftime("%Y-%m-%d")

    msg_id = send_approval_request(draft, chat_id)
    draft["tg_chat_id"] = chat_id
    draft["tg_message_id"] = msg_id
    state["pending"].append(draft)
    _mark_seen(state, draft)
    save_state(state)
    log(f"Đã gửi bản nháp #{draft['id']} ({draft['category']}) tới Telegram chờ anh Huy duyệt.")
    return 0


# ---------------- Luồng chính: --poll ----------------

def run_poll(now: dt.datetime | None = None) -> int:
    ref_now = (now or now_vn()).astimezone(VN_TZ)
    if not is_enabled():
        log("facebookExtraPosts đang tắt – bỏ qua poll.")
        return 0

    state = load_state()
    changed = False

    if tg_token() and not is_dry_run():
        try:
            res = tg_call("getUpdates", {
                "offset": state["tg_offset"],
                "timeout": 0,
                "allowed_updates": ["message", "callback_query"],
            })
            updates = res.get("result") or []
        except Exception as ex:
            log(f"Lỗi getUpdates Telegram: {ex}")
            updates = []

        for upd in updates:
            uid = int(upd.get("update_id") or 0)
            if uid >= state["tg_offset"]:
                state["tg_offset"] = uid + 1
                changed = True

            msg = upd.get("message") or {}
            text = (msg.get("text") or "").strip()
            chat = msg.get("chat") or {}
            if text.startswith("/start") and chat.get("type") == "private":
                cid = str(chat.get("id") or "").strip()
                if cid:
                    if not (os.environ.get("TELEGRAM_ADMIN_CHAT_ID") or "").strip():
                        state["admin_chat_id"] = cid
                        changed = True
                    try:
                        tg_call("sendMessage", {
                            "chat_id": cid,
                            "text": (
                                "✅ Đã kết nối duyệt bài Fanpage H79!\n"
                                "Từ giờ các bài tin thế giới ngoài lề sẽ gửi về đây kèm ảnh và nút Duyệt / Bỏ "
                                f"(tự đăng sau {timeout_minutes()} phút nếu anh chưa phản hồi)."
                            ),
                        })
                    except Exception as ex:
                        log(f"Lỗi gửi xác nhận /start: {ex}")
                    log("Đã ghi nhận chat duyệt bài riêng từ /start.")
                continue

            cb = upd.get("callback_query") or {}
            cb_data = (cb.get("data") or "").strip()
            if cb_data.startswith("fbx:"):
                cb_id = str(cb.get("id") or "")
                from_chat = str(((cb.get("message") or {}).get("chat") or {}).get("id") or "").strip()
                admin_cid = resolve_admin_chat_id(state)
                if admin_cid and from_chat != admin_cid:
                    try:
                        tg_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Chỉ quản trị viên mới duyệt được."})
                    except Exception:
                        pass
                    continue

                parts = cb_data.split(":")
                if len(parts) != 3:
                    continue
                action, draft_id = parts[1], parts[2]
                idx = next((i for i, d in enumerate(state["pending"]) if d.get("id") == draft_id), None)
                if idx is None:
                    try:
                        tg_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "Bài này đã xử lý trước đó."})
                    except Exception:
                        pass
                    continue

                draft = state["pending"].pop(idx)
                changed = True
                if action == "approve":
                    try:
                        fb_id = post_to_facebook(draft)
                        _archive_draft(state, draft, "posted", ref_now, fb_post_id=fb_id)
                        log(f"Anh Huy đã duyệt #{draft_id} -> đăng Facebook id={fb_id}")
                        try:
                            tg_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "✅ Đã duyệt & đăng lên Fanpage!"})
                            tg_call("sendMessage", {
                                "chat_id": from_chat,
                                "text": f"✅ Đã đăng bài #{draft_id} lên Fanpage H79.\nTiêu đề: {draft.get('card_headline', '')}",
                            })
                        except Exception:
                            pass
                    except Exception as ex:
                        state["pending"].append(draft)
                        log(f"Lỗi đăng Facebook khi duyệt #{draft_id}: {ex}")
                        try:
                            tg_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "⚠️ Lỗi đăng Facebook, sẽ thử lại."})
                        except Exception:
                            pass
                elif action == "reject":
                    _archive_draft(state, draft, "rejected", ref_now)
                    log(f"Anh Huy đã bỏ bài #{draft_id}.")
                    try:
                        tg_call("answerCallbackQuery", {"callback_query_id": cb_id, "text": "❌ Đã bỏ bài này."})
                        tg_call("sendMessage", {
                            "chat_id": from_chat,
                            "text": f"❌ Đã bỏ bài #{draft_id} ({draft.get('card_headline', '')}).",
                        })
                    except Exception:
                        pass

    t_sec = timeout_minutes() * 60
    cap = daily_cap()
    pub_today = count_published_today(state, ref_now)
    remaining: list[dict] = []

    for draft in state["pending"]:
        try:
            created = dt.datetime.fromisoformat(str(draft.get("created_at") or "")).astimezone(VN_TZ)
        except ValueError:
            created = ref_now
        elapsed = (ref_now - created).total_seconds()
        if elapsed < t_sec:
            remaining.append(draft)
            continue

        if is_quiet_hours(ref_now):
            log(f"Bài #{draft['id']} đã quá {timeout_minutes()} phút nhưng đang giờ yên lặng – giữ lại đến 06:30 VN.")
            remaining.append(draft)
            continue

        if pub_today >= cap:
            log(f"Bài #{draft['id']} quá hạn nhưng đã đủ {cap} bài hôm nay – hủy bỏ.")
            _archive_draft(state, draft, "capped", ref_now)
            changed = True
            continue

        try:
            fb_id = post_to_facebook(draft)
            _archive_draft(state, draft, "auto_posted", ref_now, fb_post_id=fb_id)
            pub_today += 1
            changed = True
            log(f"Hết {timeout_minutes()} phút chờ duyệt -> tự đăng #{draft['id']} lên Facebook id={fb_id}")
            cid = str(draft.get("tg_chat_id") or resolve_admin_chat_id(state))
            if cid and tg_token() and not is_dry_run():
                try:
                    tg_call("sendMessage", {
                        "chat_id": cid,
                        "text": f"⏰ Hết {timeout_minutes()} phút chưa phản hồi — máy đã tự đăng bài #{draft['id']} lên Fanpage H79.\nTiêu đề: {draft.get('card_headline', '')}",
                    })
                except Exception:
                    pass
        except Exception as ex:
            log(f"Lỗi tự đăng Facebook #{draft['id']}: {ex}")
            remaining.append(draft)

    state["pending"] = remaining
    if changed:
        save_state(state)
    return 0


# ---------------- Chạy thử tạo bài mẫu (không gửi đi đâu) ----------------

def run_dry_samples(out_dir: str, count: int = 2) -> int:
    api_key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("Thiếu GEMINI_API_KEY để chạy thử tạo bài mẫu.")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    state = load_state()
    candidates = fetch_candidates(state)
    if not candidates:
        raise RuntimeError("Không lấy được tin RSS nào.")

    created = []
    pool = list(candidates)
    for i in range(1, count + 1):
        if not pool:
            break
        draft = draft_with_gemini(pool[:8], api_key)
        if not draft:
            break
        img_path = out / f"sample-{i}.png"
        txt_path = out / f"sample-{i}.txt"
        img_path.write_bytes(build_draft_card_bytes(draft))
        txt_path.write_text(
            f"=== MẪU {i} ({draft['category']}) ===\n"
            f"Tiêu đề thẻ ảnh: {draft['card_headline']}\n"
            f"Phụ đề thẻ ảnh: {draft['card_subtitle']}\n"
            f"Nguồn: {draft['source_name']} ({draft['source_url']})\n\n"
            f"{draft['post_text']}\n",
            encoding="utf-8",
        )
        created.append((img_path, txt_path, draft))
        pool = [c for c in pool if canonical_url(c["url"]) != canonical_url(draft["source_url"])]
        log(f"Đã tạo mẫu {i}: {img_path} & {txt_path}")

    return 0 if created else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="H79 Fanpage extra off-site auto-poster")
    parser.add_argument("--draft", action="store_true", help="Quét tin ngoài lề và gửi bản nháp duyệt qua Telegram")
    parser.add_argument("--poll", action="store_true", help="Xử lý nút duyệt Telegram và tự đăng bài quá 45 phút")
    parser.add_argument("--dry-run-samples", metavar="DIR", help="Tạo bài mẫu + ảnh thẻ vào DIR, không gửi Telegram/Facebook")
    parser.add_argument("--count", type=int, default=2, help="Số bài mẫu khi dùng --dry-run-samples")
    args = parser.parse_args(argv)

    try:
        if args.dry_run_samples:
            return run_dry_samples(args.dry_run_samples, count=args.count)
        if args.poll:
            return run_poll()
        return run_draft()
    except Exception as ex:
        log(f"fb_extra_poster lỗi (không làm hỏng job): {type(ex).__name__}: {ex}")
        return 0 if not args.dry_run_samples else 1


if __name__ == "__main__":
    sys.exit(main())

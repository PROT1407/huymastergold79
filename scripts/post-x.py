#!/usr/bin/env python3
"""Đăng bài nhận định lên tài khoản X khi công tắc xEnPost bật.

Chạy trong GitHub Action (auto-en-analysis.yml và build-seo.yml) SAU send-telegram.py.
- xEnPost tắt (mặc định) → không đăng, thoát 0.
- Thiếu X_API_KEY / X_API_SECRET / X_ACCESS_TOKEN / X_ACCESS_SECRET → bỏ qua, thoát 0, không đánh dấu đã gửi.
- xPostLang (data/features.json): "en" (mặc định) đăng bản Anh (bảng quốc tế);
  "vi" đăng bài tiếng Việt đã tick “Gửi Telegram khi đăng”.
- Bản Anh: cùng cửa sổ tuổi với Telegram EN (X_EN_MAX_AGE_H, mặc định 8 giờ).
- Bản Việt: cùng cửa sổ với Telegram VN (X_MAX_AGE_H, mặc định 36 giờ), chỉ bài có telegram_send hoặc telegram_sent.
- Chờ trang trên https://h79gold.com trả 200 rồi mới đăng.
- Chữ: móc ngắn lấy từ tiêu đề hoặc tóm tắt có sẵn (không bịa số), URL trần, hashtag.
  EN: #XAUUSD #Gold; VI: #XAUUSD #Vàng. Không quá 280 ký tự (URL đếm 23).
- Không nhắc BB90 / MA34 / MA89. Chỉ gửi chữ (không đính ảnh).
- Ghi data/x-sent.json (id tweet + thời điểm) rồi commit [skip ci] — không sửa strategies.json.
- Bài đã có trong x-sent.json không đăng lại.

Env: X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET (secret, không bao giờ in ra),
     DRY_RUN=1, TG_NO_WAIT / X_NO_WAIT=1, TG_NO_COMMIT / X_NO_COMMIT=1,
     TG_DATA / X_DATA, TG_FEATURES / X_FEATURES, TG_ROOT / X_ROOT, X_SENT,
     X_MAX_AGE_H, X_EN_MAX_AGE_H, TG_ASSUME_EN.
"""
import base64, datetime as dt, hashlib, hmac, importlib.util, json, os, re, subprocess, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request, uuid
from pathlib import Path

ROOT = Path(os.environ.get("X_ROOT") or os.environ.get("TG_ROOT") or Path(__file__).resolve().parent.parent)
DATA = Path(os.environ.get("X_DATA") or os.environ.get("TG_DATA") or ROOT / "data" / "strategies.json")
FEATURES = Path(os.environ.get("X_FEATURES") or os.environ.get("TG_FEATURES") or ROOT / "data" / "features.json")
SENT = Path(os.environ.get("X_SENT") or ROOT / "data" / "x-sent.json")
DRY = os.environ.get("DRY_RUN", "0") == "1"
MAX_AGE_H = float(os.environ.get("X_MAX_AGE_H") or os.environ.get("TG_MAX_AGE_H", "36"))
EN_MAX_AGE_H = float(os.environ.get("X_EN_MAX_AGE_H") or os.environ.get("TG_EN_MAX_AGE_H", "8"))
VN_TZ = dt.timezone(dt.timedelta(hours=7))
ENDPOINT = "https://api.x.com/2/tweets"
TCO = 23
LIMIT = 280
HASHTAGS = {"en": "#XAUUSD #Gold", "vi": "#XAUUSD #Vàng"}
URL_RE = re.compile(r"https?://[^\s]+", re.I)
PRIVATE = re.compile(r"\bBB\s*90\b|\bMA\s*34\b|\bMA\s*89\b", re.I)
SECRET_NAMES = ("X_API_KEY", "X_API_SECRET", "X_ACCESS_TOKEN", "X_ACCESS_SECRET")

spec = importlib.util.spec_from_file_location("sendtg", Path(__file__).resolve().parent / "send-telegram.py")
TG = importlib.util.module_from_spec(spec)
spec.loader.exec_module(TG)
BASE = TG.BASE


def feature(key):
    try:
        j = json.loads(FEATURES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(j, dict) and j.get(key) is True


def post_lang():
    try:
        j = json.loads(FEATURES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return "en"
    return "vi" if isinstance(j, dict) and j.get("xPostLang") == "vi" else "en"


def secrets_ok():
    return all((os.environ.get(k) or "").strip() for k in SECRET_NAMES)


def x_len(text):
    """Độ dài theo kiểu X: mỗi URL đếm 23; chữ Latin/dấu tiếng Việt = 1; CJK/emoji = 2."""
    text = unicodedata.normalize("NFC", text or "")
    n, i = 0, 0
    for m in URL_RE.finditer(text):
        n += _weight(text[i:m.start()]) + TCO
        i = m.end()
    return n + _weight(text[i:])


def _weight(s):
    n = 0
    for ch in s:
        if unicodedata.east_asian_width(ch) in ("W", "F") or unicodedata.category(ch) == "So" or ord(ch) > 0xFFFF:
            n += 2
        else:
            n += 1
    return n


def _strip_private(t):
    t = PRIVATE.sub("", t or "")
    return re.sub(r"\s{2,}", " ", t).strip(" \t-–,")


def _generic(title):
    t = (title or "").strip()
    return (not t) or (len(t) <= 40 and not re.search(r"\d", t))


def hook(s, lang):
    if lang == "en":
        title = (s.get("headline_en") or s.get("title_en") or "").strip()
        title = re.sub(r"(?i)^h79 gold plan\s*[–-]\s*", "", title)
        lead = (s.get("summary") or {}).get("trendText_en") or s.get("trend_en") or TG.first_para(s.get("article_en"))
    else:
        title = (s.get("headline") or s.get("title") or "").strip()
        title = re.sub(r"(?i)^h79 nhận định\s*[–-]\s*", "", title)
        lead = (s.get("summary") or {}).get("trendText") or TG.first_para(s.get("article")) or s.get("trend") or ""
    title, lead = _strip_private(title), _strip_private(lead)
    if lead and _generic(title):
        return lead
    return title or lead


def compose(s, lang, url):
    tags = HASHTAGS["vi" if lang == "vi" else "en"]
    h = hook(s, lang).strip()

    def build(text):
        return "\n\n".join(x for x in (text, url, tags) if x)

    txt = build(h)
    while x_len(txt) > LIMIT and h:
        cut = max(1, len(h) - 12)
        h = h[:cut].rsplit(" ", 1)[0].rstrip(" ,.;:–-") or h[:cut]
        if not h.endswith("…"):
            h = h.rstrip("…") + "…"
        txt = build(h)
    return txt


def _pct(s):
    return urllib.parse.quote(str(s), safe="-._~")


def oauth1_header(method, url, consumer_key, consumer_secret, token, token_secret, nonce=None, timestamp=None):
    """OAuth 1.0a user context. Thân JSON không đưa vào chữ ký."""
    nonce = nonce or uuid.uuid4().hex
    timestamp = str(timestamp if timestamp is not None else int(time.time()))
    oauth = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": nonce,
        "oauth_signature_method": "HMAC-SHA1",
        "oauth_timestamp": timestamp,
        "oauth_token": token,
        "oauth_version": "1.0",
    }
    parts = urllib.parse.urlsplit(url)
    base_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    params = dict(oauth)
    for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True):
        params[k] = v
    norm = "&".join(f"{_pct(k)}={_pct(v)}" for k, v in sorted(params.items(), key=lambda kv: (_pct(kv[0]), _pct(kv[1]))))
    base = "&".join(_pct(x) for x in (method.upper(), base_url, norm))
    key = f"{_pct(consumer_secret)}&{_pct(token_secret)}"
    sig = base64.b64encode(hmac.new(key.encode("ascii"), base.encode("ascii"), hashlib.sha1).digest()).decode("ascii")
    oauth["oauth_signature"] = sig
    return "OAuth " + ", ".join(f'{_pct(k)}="{_pct(v)}"' for k, v in sorted(oauth.items()))


def post_tweet(text):
    if DRY:
        print(f"[DRY_RUN] POST /2/tweets ({x_len(text)} ký tự):\n{text}\n")
        return "dry-0"
    creds = {k: (os.environ.get(k) or "").strip() for k in SECRET_NAMES}
    body = json.dumps({"text": text}, ensure_ascii=False).encode("utf-8")
    auth = oauth1_header(
        "POST", ENDPOINT,
        creds["X_API_KEY"], creds["X_API_SECRET"],
        creds["X_ACCESS_TOKEN"], creds["X_ACCESS_SECRET"],
    )
    req = urllib.request.Request(
        ENDPOINT, data=body, method="POST",
        headers={"Authorization": auth, "Content-Type": "application/json", "User-Agent": "h79-x-post"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        err = e.read()[:300].decode("utf-8", "ignore")
        raise RuntimeError(f"X POST /2/tweets HTTP {e.code}: {err}") from None
    except Exception as e:
        raise RuntimeError(f"X POST /2/tweets lỗi {type(e).__name__}") from None
    tid = str((data.get("data") or {}).get("id") or "")
    if not tid:
        raise RuntimeError("X POST /2/tweets: không có id")
    return tid


def load_sent():
    try:
        j = json.loads(SENT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return j if isinstance(j, dict) else {}


def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def record(updates):
    if DRY or not updates:
        return
    no_commit = os.environ.get("X_NO_COMMIT", os.environ.get("TG_NO_COMMIT", "0")) == "1"
    rel = str(SENT.relative_to(ROOT))
    for attempt in range(5):
        if not no_commit:
            git("fetch", "-q", "origin", "main")
            try:
                git("checkout", "-q", "origin/main", "--", rel)
            except subprocess.CalledProcessError:
                pass
        cur = load_sent()
        cur.update(updates)
        SENT.parent.mkdir(parents=True, exist_ok=True)
        SENT.write_text(json.dumps(cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if no_commit:
            return
        if not git("status", "--porcelain", "--", rel).strip():
            return
        ids = ", ".join(updates)
        git("-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit", "-q", "-m", "X: đánh dấu đã đăng " + ids + " [skip ci]", "--", rel)
        try:
            git("pull", "--rebase", "--autostash", "-q", "origin", "main")
            git("push", "-q", "origin", "HEAD:main")
            print("Đã ghi x-sent lên main")
            return
        except subprocess.CalledProcessError:
            time.sleep(5 + attempt * 5)
    raise RuntimeError("Không push được x-sent – CẦN KIỂM TRA để tránh đăng lặp")


def _candidates(items, lang, sent):
    out = []
    limit = EN_MAX_AGE_H if lang == "en" else MAX_AGE_H
    for s in items:
        sid = s.get("id")
        if not sid or s.get("example") or s.get("news"):
            continue
        if sid in sent:
            continue
        if lang == "vi":
            if s.get("telegram_send") is not True and not s.get("telegram_sent"):
                continue
        if TG.age_h(s) > limit:
            print(f"{sid}: bài {lang.upper()} cũ hơn {limit:.0f} giờ – không đăng X")
            continue
        vn, en = TG.pages(s)
        path = en if lang == "en" else vn
        if lang == "en" and not en:
            continue
        if not path:
            continue
        out.append((s, BASE + path))
    return out


def _wait_ok(url):
    if DRY or os.environ.get("X_NO_WAIT", os.environ.get("TG_NO_WAIT", "0")) == "1":
        return True, []
    ok = TG.live(url, TG.WAIT_S)
    return ok, ([] if ok else [url])


def main():
    if not feature("xEnPost"):
        print("xEnPost đang tắt – không đăng lên X")
        return 0
    if not secrets_ok():
        print("xEnPost đang bật nhưng thiếu mã X (X_API_KEY, X_API_SECRET, X_ACCESS_TOKEN, X_ACCESS_SECRET) trong GitHub Secrets. Bỏ qua, không đánh dấu đã gửi.")
        return 0
    lang = post_lang()
    d = json.loads(DATA.read_text(encoding="utf-8"))
    sent = load_sent()
    todo = _candidates(d.get("strategies") or [], lang, sent)
    print(f"Bài chờ đăng X ({lang}): {len(todo)}" + (" [DRY_RUN]" if DRY else ""))
    updates, failed = {}, 0
    now = dt.datetime.now(VN_TZ).isoformat(timespec="seconds")
    for s, url in todo:
        sid = s["id"]
        ok, bad = _wait_ok(url)
        if not ok:
            print(f"{sid}: trang chưa lên sau {TG.WAIT_S}s: {bad} – để lần chạy sau")
            failed += 1
            continue
        text = compose(s, lang, url)
        if not text.strip() or x_len(text) > LIMIT:
            print(f"{sid}: chữ không vừa 280 ký tự hoặc trống – bỏ qua")
            failed += 1
            continue
        try:
            tid = post_tweet(text)
            print(f"{sid}: đã đăng X id={tid} ({lang})")
        except Exception as ex:
            print(f"{sid}: LỖI đăng X – {ex}")
            failed += 1
            continue
        updates[sid] = {"id": tid, "at": now, "lang": lang}
    record(updates)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

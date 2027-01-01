#!/usr/bin/env python3
"""Tự đăng bài tiếng Việt lên Fanpage Facebook HuymasterGold79 khi công tắc facebookAutoPost bật.

Chế độ:
  (mặc định) analyses – nhận định phiên Á / Âu / Mỹ và nhận định chung trong data/strategies.json.
      Chạy trong build-seo.yml (job telegram) và auto-en-analysis.yml, SAU send-telegram.py và post-x.py.
      Chỉ bài mới (không quá FB_MAX_AGE_H giờ, mặc định 36 như Telegram/X) – bài cũ không bao giờ đăng bù.
      Chờ trang bài trên https://h79gold.com trả 200 rồi mới đăng.
  --macro – tin mới trên bảng tin vĩ mô tiếng Việt (data/macro-news.json).
      Chạy trong h79-publish.yml sau bước Publish board và trong macro-data-draft.yml sau khi đăng
      bản tóm tắt đã duyệt, với BASE_SHA = commit main lúc job bắt đầu (giống macro_telegram_post.py).
      Tin mới = tin hiện có mà bản ở BASE_SHA chưa có. Thiếu BASE_SHA → không đăng (không đăng bảng cũ).
      Bản nháp tóm tắt chờ duyệt nằm ở data/macro-pending.json nên không bao giờ được đăng trước khi duyệt.

- facebookAutoPost tắt (mặc định) hoặc thiếu FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN → bỏ qua, thoát 0, không ghi gì.
- Graph API: POST https://graph.facebook.com/v21.0/{FB_PAGE_ID}/feed với message, link, access_token.
- Chữ theo mẫu chia sẻ có sẵn của web, URL trần, không Markdown, không dòng mời nhóm Zalo:
    nhận định: tiêu đề / BÁN vùng | SL | TP / MUA vùng | SL | TP / link (mẫu đoạn chia sẻ trong admin)
    tin vĩ mô: tiêu đề, tóm tắt (2 câu), "Tác động tới vàng: …" (1 câu), link trang riêng tin/<slug>.html
               (mẫu nút chia sẻ từng tin, js/story-share.js)
  Link gửi kèm (link=) là trang bài / trang tin để Facebook hiện ảnh xem trước (chart của bài nhận định).
- Không bịa số: chỉ dùng chữ có sẵn trong bài. Bỏ chỉ báo riêng tư BB90 / MA34 / MA89. Không đăng bản tiếng Anh,
  không đăng giá vàng trong nước, không đăng tổng kết tuần.
- Chống trùng: data/facebook-sent.json (analyses theo id bài, macro theo slug tin). Chỉ ghi sau khi đăng OK,
  commit [skip ci]. Lỗi Facebook: ghi log (không in token) rồi tiếp tục, luôn thoát 0 để không làm hỏng job.

Env: FB_PAGE_ID, FB_PAGE_ACCESS_TOKEN (secret, không bao giờ in ra), BASE_SHA, DRY_RUN=1,
     FB_NO_WAIT=1 / TG_NO_WAIT=1, FB_NO_COMMIT=1, FB_ROOT, FB_FEATURES, FB_DATA, FB_MACRO, FB_SENT, FB_MAX_AGE_H.
"""
import datetime as dt, importlib.util, json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(os.environ.get("FB_ROOT") or Path(__file__).resolve().parent.parent)
FEATURES = Path(os.environ.get("FB_FEATURES") or ROOT / "data" / "features.json")
DATA = Path(os.environ.get("FB_DATA") or ROOT / "data" / "strategies.json")
MACRO = Path(os.environ.get("FB_MACRO") or ROOT / "data" / "macro-news.json")
SENT = Path(os.environ.get("FB_SENT") or ROOT / "data" / "facebook-sent.json")
FEATURE_KEY = "facebookAutoPost"
BASE = "https://h79gold.com/"
GRAPH = "https://graph.facebook.com/v21.0/{page}/feed"
MAX_AGE_H = float(os.environ.get("FB_MAX_AGE_H") or os.environ.get("TG_MAX_AGE_H", "36"))
VN_TZ = dt.timezone(dt.timedelta(hours=7))
KEEP_MACRO = 400
PRIVATE = re.compile(r"\bBB\s*90\b|\bMA\s*34\b|\bMA\s*89\b", re.I)
MD_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
SESSION_OK = re.compile(r"^phi[eê]n\s+(á|âu|mỹ)\b", re.I)
GENERAL = "nhận định chung"


def _load(name, fname):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).resolve().parent / fname)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def feature_on():
    j = read_json(FEATURES, {})
    return isinstance(j, dict) and j.get(FEATURE_KEY) is True


def creds():
    return (os.environ.get("FB_PAGE_ID") or "").strip(), (os.environ.get("FB_PAGE_ACCESS_TOKEN") or "").strip()


def dry():
    return os.environ.get("DRY_RUN", "0") == "1"


# ---------------- chữ ----------------

def clean(t):
    t = str(t or "")
    t = MD_LINK.sub(r"\1 \2", t)
    t = re.sub(r"\*\*(.+?)\*\*", r"\1", t)
    t = PRIVATE.sub("", t)
    return t


def one_line(t):
    return re.sub(r"\s+", " ", clean(t)).strip(" \t-–,")


def zone_line(label, o):
    """Giống đoạn chia sẻ trong admin (zaloZoneLine)."""
    if not isinstance(o, dict) or not o.get("zone"):
        return ""
    p = [f"{label} {one_line(o['zone'])}"]
    if o.get("sl"):
        p.append("SL " + one_line(o["sl"]))
    if o.get("tp"):
        tp = one_line(o["tp"])
        if tp:
            p.append("TP " + tp)
    return " | ".join(x for x in p if x.split(" ", 1)[-1].strip())


def analysis_url(s, tg):
    path = str(s.get("url") or "").strip()
    if not path:
        path = tg.pages(s)[0]
    if re.match(r"^https?://", path, re.I):
        return path
    return BASE + path.lstrip("/")


def _cta(text):
    try:
        return _load("hub_cta_fb", "hub_cta.py").add(text)
    except Exception:
        return text


def analysis_message(s, url):
    title = one_line(s.get("headline") or s.get("title"))
    m = s.get("summary") if isinstance(s.get("summary"), dict) else {}
    lines = []
    if title:
        lines.append(title)
    for lab, key in (("BÁN", "sell"), ("MUA", "buy")):
        z = zone_line(lab, m.get(key))
        if z:
            lines.append(z)
    lines.append(url)
    return "\n".join(lines)


def brief(t, n, mx):
    """Cắt tối đa n câu (không cắt ở "U.S.", số thập phân), rồi giới hạn ký tự – giống js/story-share.js."""
    t = re.sub(r"\s+", " ", clean(t)).strip()
    out, frm = [], 0
    i = 0
    while i < len(t) and len(out) < n:
        nxt = t[i + 1] if i + 1 < len(t) else " "
        if t[i] in ".!?" and re.match(r"\s", nxt):
            word = t[frm:i].split(" ")[-1]
            if t[i] == "." and (re.match(r"^(?:[A-Za-z]\.)+[A-Za-z]$", word) or re.match(r"^(mr|mrs|ms|dr|vs|no|st|inc|co|jr|sr)$", word, re.I)):
                i += 1
                continue
            out.append(t[frm:i + 1].strip())
            frm = i + 1
        i += 1
    if len(out) < n and frm < len(t):
        out.append(t[frm:].strip())
    s = " ".join(out)
    if len(s) > mx:
        s = s[:mx]
        s = s[:max(s.rfind(" "), mx - 30)].rstrip(" \t,;:.") + "…"
    return s


def story_url(it):
    return BASE + "tin/" + str(it["slug"]).strip() + ".html"


def story_message(it, url):
    title = one_line(it.get("title"))
    summ = brief(it.get("summary"), 2, 260)
    why = brief(it.get("reason"), 1, 170)
    body = "\n\n".join(x for x in (title, summ, ("Tác động tới vàng: " + why) if why else "") if x)
    return body + "\n\n" + url


# ---------------- trạng thái ----------------

def load_sent():
    j = read_json(SENT, {})
    if not isinstance(j, dict):
        j = {}
    a = j.get("analyses") if isinstance(j.get("analyses"), dict) else {}
    m = j.get("macro") if isinstance(j.get("macro"), dict) else {}
    ids = m.get("ids") if isinstance(m.get("ids"), list) else []
    return {"analyses": a, "macro": {"ids": ids, **{k: v for k, v in m.items() if k != "ids"}},
            **{k: v for k, v in j.items() if k not in ("analyses", "macro")}}


def git(*a, check=True):
    return subprocess.run(["git", *a], cwd=ROOT, check=check, capture_output=True, text=True)


def record(kind, updates):
    """Gộp vào facebook-sent.json mới nhất trên main rồi push (không force)."""
    if dry() or not updates:
        return True
    if os.environ.get("FB_NO_COMMIT", "0") == "1":
        cur = load_sent()
        _merge(cur, kind, updates)
        SENT.parent.mkdir(parents=True, exist_ok=True)
        SENT.write_text(json.dumps(cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True
    try:
        rel = str(SENT.resolve().relative_to(ROOT))
    except ValueError:
        rel = str(SENT)
    for attempt in range(5):
        try:
            git("fetch", "-q", "origin", "main")
            git("checkout", "-q", "origin/main", "--", rel, check=False)
            cur = load_sent()
            _merge(cur, kind, updates)
            SENT.parent.mkdir(parents=True, exist_ok=True)
            SENT.write_text(json.dumps(cur, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            git("add", "--", rel)
            if git("diff", "--cached", "--quiet", "--", rel, check=False).returncode == 0:
                return True
            git("-c", "user.name=github-actions[bot]",
                "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
                "commit", "-q", "-m", "Facebook: đánh dấu đã đăng [skip ci]", "--", rel)
            if git("pull", "--rebase", "--autostash", "-q", "origin", "main", check=False).returncode == 0 and \
               git("push", "-q", "origin", "HEAD:main", check=False).returncode == 0:
                print("Đã ghi facebook-sent lên main")
                return True
        except Exception as ex:
            print("Ghi facebook-sent lỗi:", type(ex).__name__)
        time.sleep(5 + attempt * 5)
    print("Không push được facebook-sent – CẦN KIỂM TRA để tránh đăng lặp")
    return False


def _merge(cur, kind, updates):
    if kind == "analyses":
        cur["analyses"].update(updates)
    else:
        ids = cur["macro"]["ids"]
        for i in updates:
            if i not in ids:
                ids.append(i)
        cur["macro"]["ids"] = ids[-KEEP_MACRO:]
        cur["macro"]["last_sent"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------- Graph API ----------------

def scrub(text, token):
    text = str(text or "")
    if token:
        text = text.replace(token, "[ẩn]")
    return re.sub(r"access_token=[^&\s\"]+", "access_token=[ẩn]", text)[:300]


def fb_post(message, link):
    page, token = creds()
    if dry():
        print(f"[DRY_RUN] POST /{page or '<FB_PAGE_ID>'}/feed link={link}\n{message}\n")
        return "dry-0"
    url = GRAPH.format(page=urllib.parse.quote(page, safe=""))
    body = urllib.parse.urlencode({"message": message, "link": link, "access_token": token}).encode("utf-8")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": "h79-facebook-post"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read().decode("utf-8", "ignore")).get("error") or {}
            msg = f"{err.get('message', '')} (code {err.get('code', '')})"
        except Exception:
            msg = ""
        raise RuntimeError(f"Facebook HTTP {e.code}: {scrub(msg, token)}") from None
    except Exception as e:
        raise RuntimeError(f"Facebook lỗi {type(e).__name__}") from None
    pid = str((data or {}).get("id") or (data or {}).get("post_id") or "")
    if not pid:
        raise RuntimeError("Facebook: không có id bài đăng")
    return pid


def wait_ok(url, tg):
    if dry() or os.environ.get("FB_NO_WAIT", os.environ.get("TG_NO_WAIT", "0")) == "1":
        return True
    return tg.live(url, tg.WAIT_S)


# ---------------- nhận định ----------------

def eligible(s):
    if not s.get("id") or s.get("example") or s.get("news"):
        return False
    ses = str(s.get("session") or "").strip().lower()
    return ses == GENERAL or bool(SESSION_OK.match(ses))


def run_analyses(post=None):
    post = post or fb_post
    if not feature_on():
        print("facebookAutoPost đang tắt – không đăng nhận định lên Facebook")
        return 0
    page, token = creds()
    if not (page and token) and not dry():
        print("facebookAutoPost đang bật nhưng thiếu FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN trong GitHub Secrets. Bỏ qua, không đánh dấu đã gửi.")
        return 0
    tg = _load("sendtg_fb", "send-telegram.py")
    tg.ROOT = ROOT
    items = (read_json(DATA, {}) or {}).get("strategies") or []
    sent = load_sent()["analyses"]
    todo, skipped_old = [], []
    for s in items:
        if not eligible(s) or s["id"] in sent:
            continue
        if tg.age_h(s) > MAX_AGE_H:
            skipped_old.append(s["id"])
            continue
        todo.append(s)
    if skipped_old:
        print(f"Bỏ qua {len(skipped_old)} bài cũ hơn {MAX_AGE_H:.0f} giờ (không đăng bù)")
    print(f"Bài nhận định chờ đăng Facebook: {len(todo)}" + (" [DRY_RUN]" if dry() else ""))
    updates = {}
    now = dt.datetime.now(VN_TZ).isoformat(timespec="seconds")
    for s in todo:
        sid = s["id"]
        url = analysis_url(s, tg)
        if not wait_ok(url, tg):
            print(f"{sid}: trang chưa lên – để lần chạy sau")
            continue
        msg = _cta(analysis_message(s, url))
        try:
            pid = post(msg, url)
            print(f"{sid}: đã đăng Facebook id={pid}")
        except Exception as ex:
            print(f"{sid}: LỖI đăng Facebook – {ex}")
            continue
        updates[sid] = {"id": pid, "at": now}
    record("analyses", updates)
    return 0


# ---------------- bảng tin vĩ mô ----------------

def item_id(it):
    return it.get("slug") or f"{it.get('date', '')}|{it.get('title', '')}"


def base_items(sha):
    if not sha:
        return None
    try:
        out = git("show", f"{sha}:data/macro-news.json").stdout
        return json.loads(out).get("items") or []
    except Exception:
        return None


def run_macro(post=None, base_sha=None):
    post = post or fb_post
    if not feature_on():
        print("facebookAutoPost đang tắt – không đăng tin vĩ mô lên Facebook")
        return 0
    page, token = creds()
    if not (page and token) and not dry():
        print("facebookAutoPost đang bật nhưng thiếu FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN trong GitHub Secrets. Bỏ qua, không đánh dấu đã gửi.")
        return 0
    sha = base_sha if base_sha is not None else os.environ.get("BASE_SHA", "")
    base = base_items(sha)
    if base is None:
        print("Không có BASE_SHA hoặc không đọc được bảng cũ – không đăng Facebook (không đăng bảng cũ)")
        return 0
    current = (read_json(MACRO, {}) or {}).get("items") or []
    seen_base = {item_id(i) for i in base}
    sent = set(load_sent()["macro"]["ids"])
    fresh = [i for i in current if item_id(i) not in seen_base and item_id(i) not in sent]
    fresh = [i for i in fresh if i.get("slug") and (i.get("title") or "").strip()]
    fresh.reverse()  # tin cũ hơn trong lượt này đăng trước
    print(f"Tin vĩ mô mới chờ đăng Facebook: {len(fresh)}" + (" [DRY_RUN]" if dry() else ""))
    tg = _load("sendtg_fb", "send-telegram.py") if fresh else None
    done = []
    for it in fresh:
        url = story_url(it)
        if not wait_ok(url, tg):
            print(f"{it['slug']}: trang tin chưa lên – bỏ qua lượt này")
            continue
        try:
            pid = post(_cta(story_message(it, url)), url)
            print(f"{it['slug']}: đã đăng Facebook id={pid}")
        except Exception as ex:
            print(f"{it['slug']}: LỖI đăng Facebook – {ex}")
            continue
        done.append(item_id(it))
    record("macro", done)
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if "--macro" in argv:
            return run_macro()
        return run_analyses()
    except Exception as ex:
        print("Facebook lỗi (bỏ qua, không ảnh hưởng job):", type(ex).__name__)
        return 0


if __name__ == "__main__":
    sys.exit(main())

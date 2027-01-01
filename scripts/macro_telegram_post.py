#!/usr/bin/env python3
"""Gửi tin ngắn bảng tin vĩ mô lên Telegram @HTFXGROUP sau mỗi lượt đăng bảng có tin mới thật.

Công tắc: data/features.json "telegramMacroPost". Tắt hoặc thiếu khóa = không gửi gì, không ghi gì.
Ngôn ngữ: data/features.json "telegramMacroLang": "en" (mặc định: bảng quốc tế), "vi" (bảng tiếng Việt) hoặc "both" (cả hai).
Chạy trong h79-publish.yml NGAY SAU bước "Publish board" (chỉ khi bước đó thành công) và trong macro-data-draft.yml
sau khi đăng bản tóm tắt sau tin đã duyệt, với BASE_SHA = commit main lúc job bắt đầu.
Tin mới = tin trong data/macro-news.json hiện tại mà bản ở BASE_SHA chưa có.
Không có commit mới / quality gate hỏng / không có tin mới → không gửi. Thiếu BASE_SHA → không gửi (không bao giờ gửi bảng cũ).
- VN: tiêu đề + 2–4 dòng tiêu điểm lấy nguyên tiêu đề tin vừa lên (cắt gọn nếu dài), link https://h79gold.com/tin-tuc.html.
- EN: tiêu đề tiếng Anh (title_en) của tin vừa lên, giờ New York (ET) đổi từ giờ VN có tính cả ngày và giờ mùa hè,
  link https://h79gold.com/en/news.html. Tin chưa có bản Anh, tin có chữ tiếng Việt / Vietnam / SJC / VND / tael,
  dòng quỹ SPDR/GLD nắm giữ và chỉ báo riêng tư đều bỏ qua. Không còn tin EN nào → không gửi EN.
- Chống trùng theo từng ngôn ngữ: data/telegram-macro-state.json giữ mã tin đã gửi và mã băm bảng đã gửi riêng cho vi/en
  (khóa "ids"/"boards" cũ được coi là của bản VN); chỉ ghi sau khi gửi OK (commit [skip ci], trong GITHUB_ACTIONS).
  Telegram lỗi thì ghi log rồi thoát 0, không bao giờ làm hỏng job publish.
Env: TELEGRAM_BOT_TOKEN (secret, không in ra), TELEGRAM_CHAT_ID (mặc định -1001396622973), BASE_SHA,
     FEATURES (đường dẫn features.json, để thử), DRY_RUN=1 (chỉ in tin, không gửi, không ghi), DRY_LATEST=1 (chỉ để thử: coi lượt đăng mới nhất là mới).
"""
import datetime as dt, hashlib, json, os, re, subprocess, sys, urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
FEATURE_KEY = "telegramMacroPost"
LANG_KEY = "telegramMacroLang"
BOARD_URL = "https://h79gold.com/tin-tuc.html"
BOARD_URL_EN = "https://h79gold.com/en/news.html"
CHAT = os.environ.get("TELEGRAM_CHAT_ID") or "-1001396622973"
MAX_LINES = 4
MAX_LEN = 120
KEEP = 60
# Dòng không đưa lên Telegram: quỹ SPDR/GLD nắm giữ, chỉ báo riêng tư
SKIP = re.compile(r"SPDR|\bGLD\b|iShares|IAU|BB\s?90|MA\s?34|MA\s?89|t[àa]i li[eệ]u c[uủ]a Huy", re.I)
# Bản quốc tế: không bao giờ nhắc Việt Nam / vàng trong nước / chữ tiếng Việt
EN_DOMESTIC = re.compile(r"vi[eệ]t\s*nam|vietnam(ese)?|\bSJC\b|\bPNJ\b|\bDOJI\b|\bVND\b|\bVN\b|taels?|l[ưu][oợ]ng|tri[eệ]u|"
                         r"[ăâđêôơưĂÂĐÊÔƠƯáàảãạấầẩẫậắằẳẵặéèẻẽẹếềểễệíìỉĩịóòỏõọốồổỗộớờởỡợúùủũụứừửữựýỳỷỹỵ]", re.I)
VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
ET_TZ = ZoneInfo("America/New_York")


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def features_json(path=None):
    j = read_json(path or os.environ.get("FEATURES") or ROOT / "data" / "features.json", {})
    return j if isinstance(j, dict) else {}


def feature_on(path=None):
    return features_json(path).get(FEATURE_KEY) is True


def lang_setting(path=None):
    v = features_json(path).get(LANG_KEY)
    return v if v in ("en", "vi", "both") else "en"


def item_id(it):
    return it.get("slug") or f"{it.get('date','')}|{it.get('title','')}"


def base_items(sha):
    """Danh sách tin của macro-news.json ở commit sha; None nếu không đọc được."""
    if not sha:
        return None
    try:
        out = subprocess.run(["git", "show", f"{sha}:data/macro-news.json"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return json.loads(out).get("items") or []
    except Exception:
        return None


def new_items(current, base, latest_only=False):
    """Tin có trong current mà base chưa có (theo slug). latest_only: lượt đăng mới nhất (chỉ để dry-run)."""
    if latest_only:
        stamps = [i.get("published_vn", "") for i in current if i.get("slot")]
        top = max(stamps) if stamps else ""
        return [i for i in current if top and i.get("published_vn") == top]
    if base is None:
        return []
    seen = {item_id(i) for i in base}
    return [i for i in current if item_id(i) not in seen]


def shorten(text, n=MAX_LEN):
    text = re.sub(r"\s+", " ", (text or "")).strip()
    if len(text) <= n:
        return text
    cut = text[:n].rsplit(" ", 1)[0].rstrip(",;:- ")
    return cut + "…"


def blob(it, keys):
    return " ".join(str(it.get(k) or "") for k in keys)


def pick_lines(items, lang="vi"):
    out = []
    for it in items:
        title = ((it.get("title_en") if lang == "en" else it.get("title")) or "").strip()
        if not title:
            continue  # EN: tin chưa có bản tiếng Anh thì bỏ qua
        if lang == "en":
            text = blob(it, ("title_en", "summary_en", "reason_en"))
            if SKIP.search(text) or EN_DOMESTIC.search(text) or SKIP.search(blob(it, ("title", "summary", "reason"))):
                continue
        elif SKIP.search(blob(it, ("title", "summary", "reason"))):
            continue
        out.append(it)
        if len(out) == MAX_LINES:
            break
    return out


def latest_stamp(items):
    stamps = sorted(i.get("published_vn", "") for i in items if i.get("published_vn"))
    if stamps:
        try:
            return dt.datetime.strptime(stamps[-1], "%Y-%m-%d %H:%M").replace(tzinfo=VN_TZ)
        except ValueError:
            pass
    return dt.datetime.now(VN_TZ)


def stamp_vn(items):
    return latest_stamp(items).strftime("%H:%M %d/%m")


def stamp_et(items):
    """'05:16 AM ET, Dec 14' – đổi từ giờ VN sang New York, có lùi ngày và giờ mùa hè."""
    e = latest_stamp(items).astimezone(ET_TZ)
    return f"{e.strftime('%I:%M %p')} ET, {e.strftime('%b')} {e.day}"


def build_message(chosen, all_new):
    lines = [f"📰 Bảng tin vĩ mô H79 – {stamp_vn(all_new)} (giờ VN)", ""]
    lines += [f"• {shorten(i['title'])}" for i in chosen]
    lines += ["", f"👉 {BOARD_URL}"]
    return "\n".join(lines)


def build_message_en(chosen, all_new):
    lines = [f"📰 H79 Macro News – {stamp_et(all_new)}", ""]
    lines += [f"• {shorten(i['title_en'])}" for i in chosen]
    lines += ["", f"👉 {BOARD_URL_EN}"]
    return "\n".join(lines)


def board_hash(chosen):
    return hashlib.sha1("\n".join(sorted(item_id(i) for i in chosen)).encode()).hexdigest()[:16]


def load_state(path):
    s = read_json(path, {})
    if not isinstance(s, dict):
        s = {}
    # khóa cũ (chỉ bản VN) → vi
    vi = s.get("vi") if isinstance(s.get("vi"), dict) else {"ids": s.get("ids", []), "boards": s.get("boards", [])}
    en = s.get("en") if isinstance(s.get("en"), dict) else {}
    vi.setdefault("ids", []); vi.setdefault("boards", [])
    en.setdefault("ids", []); en.setdefault("boards", [])
    return {"vi": vi, "en": en, **{k: v for k, v in s.items() if k not in ("vi", "en", "ids", "boards")}}


def tg_send(text):
    tok = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    if not tok:
        print("Thiếu TELEGRAM_BOT_TOKEN – bỏ qua Telegram")
        return False
    try:
        body = json.dumps({"chat_id": CHAT, "text": text, "disable_web_page_preview": True}).encode()
        req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendMessage", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            print("telegram:", r.status)
            return 200 <= r.status < 300
    except Exception as ex:
        print("telegram lỗi:", type(ex).__name__, getattr(ex, "code", ""))
        return False


def commit_state(path, runner=subprocess.run):
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return False
    rel = str(Path(path).resolve().relative_to(ROOT))
    try:
        runner(["git", "add", "--", rel], cwd=ROOT, check=True)
        if runner(["git", "diff", "--cached", "--quiet", "--", rel], cwd=ROOT).returncode == 0:
            return False
        runner(["git", "-c", "user.name=PROT1407", "-c", "user.email=201034500+PROT1407@users.noreply.github.com",
                "commit", "-m", "Telegram: đánh dấu đã gửi bảng tin vĩ mô [skip ci]", "--", rel], cwd=ROOT, check=True)
        for _ in range(3):
            if runner(["git", "pull", "--rebase", "--autostash", "origin", "main"], cwd=ROOT).returncode == 0 and \
               runner(["git", "push", "origin", "HEAD:main"], cwd=ROOT).returncode == 0:
                return True
        print("push telegram-macro-state.json thất bại (tin đã gửi)")
    except Exception as ex:
        print("ghi trạng thái lỗi:", type(ex).__name__)
    return False


def send_lang(lang, fresh_all, state, state_path, send, dry):
    st = state[lang]
    fresh = [i for i in fresh_all if item_id(i) not in set(st["ids"])]
    chosen = pick_lines(fresh, lang)
    if not chosen:
        print(f"[{lang}] Không có tin vĩ mô mới để gửi")
        return None
    h = board_hash(chosen)
    if h in st["boards"]:
        print(f"[{lang}] Bảng này đã gửi rồi – bỏ qua")
        return None
    text = build_message_en(chosen, fresh) if lang == "en" else build_message(chosen, fresh)
    if lang != "en":
        try:
            import importlib.util
            spec = importlib.util.spec_from_file_location("hub_cta_macro", Path(__file__).resolve().parent / "hub_cta.py")
            m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
            text = m.add(text)
        except Exception:
            pass
    if dry:
        print(f"[DRY_RUN {lang}] tin sẽ gửi:\n" + text)
        return text
    if not send(text):
        return None
    st["ids"] = (st["ids"] + [item_id(i) for i in fresh])[-KEEP * 5:]
    st["boards"] = (st["boards"] + [h])[-KEEP:]
    st["last_sent"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return text


def run(features=None, macro=None, state_path=None, base_sha=None, send=None, dry=None, latest_only=None, commit=None):
    """Trả về tin đã gửi (hoặc sẽ gửi khi dry) nối bằng dòng trống, None nếu không gửi. Không bao giờ ném lỗi ra ngoài."""
    send = send or tg_send
    commit = commit or commit_state
    dry = (os.environ.get("DRY_RUN") == "1") if dry is None else dry
    latest_only = (os.environ.get("DRY_LATEST") == "1") if latest_only is None else latest_only
    state_path = Path(state_path or ROOT / "data" / "telegram-macro-state.json")
    try:
        if not feature_on(features):
            print("telegramMacroPost tắt – không gửi")
            return None
        want = lang_setting(features)
        langs = ["en", "vi"] if want == "both" else [want]
        current = (read_json(macro or ROOT / "data" / "macro-news.json", {}) or {}).get("items") or []
        base = base_items(base_sha if base_sha is not None else os.environ.get("BASE_SHA", ""))
        fresh = new_items(current, base, latest_only)
        state = load_state(state_path)
        sent = []
        for lang in langs:
            try:
                t = send_lang(lang, fresh, state, state_path, send, dry)
            except Exception as ex:
                print(f"[{lang}] lỗi (bỏ qua):", type(ex).__name__)
                t = None
            if t:
                sent.append(t)
        if sent and not dry:
            state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            commit(state_path)
        return "\n\n".join(sent) if sent else None
    except Exception as ex:
        print("macro telegram lỗi (bỏ qua, không ảnh hưởng publish):", type(ex).__name__)
        return None


def main():
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

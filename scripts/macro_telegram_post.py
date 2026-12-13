#!/usr/bin/env python3
"""Gửi tin ngắn bảng tin vĩ mô (tin-tuc.html) lên Telegram @HTFXGROUP sau mỗi lượt h79-publish có tin mới thật.

Công tắc: data/features.json "telegramMacroPost" (mặc định tắt). Tắt hoặc thiếu khóa = không gửi gì, không ghi gì.
Chạy trong h79-publish.yml NGAY SAU bước "Publish board" (chỉ khi bước đó thành công), với
BASE_SHA = commit main lúc job bắt đầu. Tin mới = tin trong data/macro-news.json hiện tại mà bản ở BASE_SHA chưa có.
Không có commit mới / quality gate hỏng / không có tin mới → không gửi. Thiếu BASE_SHA → không gửi (không bao giờ gửi bảng cũ).
- Nội dung: tiêu đề + 2–4 dòng tiêu điểm lấy nguyên tiêu đề tin vừa lên (cắt gọn nếu dài), link https://h79gold.com/tin-tuc.html.
  Bỏ dòng quỹ SPDR/GLD nắm giữ và mọi dòng nhắc chỉ báo riêng tư. Không bịa số.
- Chống trùng: data/telegram-macro-state.json giữ mã slug các tin đã gửi và mã băm của từng bảng đã gửi; chỉ ghi sau khi gửi OK
  (commit [skip ci], bằng GITHUB_ACTIONS). Telegram lỗi thì ghi log rồi thoát 0, không bao giờ làm hỏng job publish.
Env: TELEGRAM_BOT_TOKEN (secret, không in ra), TELEGRAM_CHAT_ID (mặc định -1001396622973), BASE_SHA,
     FEATURES (đường dẫn features.json, để thử), DRY_RUN=1 (chỉ in tin, không gửi, không ghi), DRY_LATEST=1 (chỉ để thử: coi lượt đăng mới nhất là mới).
"""
import datetime as dt, hashlib, json, os, re, subprocess, sys, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEATURE_KEY = "telegramMacroPost"
BOARD_URL = "https://h79gold.com/tin-tuc.html"
CHAT = os.environ.get("TELEGRAM_CHAT_ID") or "-1001396622973"
MAX_LINES = 4
MAX_LEN = 120
KEEP = 60
# Dòng không đưa lên Telegram: quỹ SPDR/GLD nắm giữ, chỉ báo riêng tư
SKIP = re.compile(r"SPDR|\bGLD\b|iShares|IAU|BB\s?90|MA\s?34|MA\s?89|t[àa]i li[eệ]u c[uủ]a Huy", re.I)
VN_TZ = dt.timezone(dt.timedelta(hours=7))


def read_json(path, fallback):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fallback


def feature_on(path=None):
    j = read_json(path or os.environ.get("FEATURES") or ROOT / "data" / "features.json", {})
    return isinstance(j, dict) and j.get(FEATURE_KEY) is True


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


def pick_lines(items):
    out = []
    for it in items:
        title = (it.get("title") or "").strip()
        blob = " ".join(str(it.get(k) or "") for k in ("title", "summary", "reason"))
        if not title or SKIP.search(blob):
            continue
        out.append(it)
        if len(out) == MAX_LINES:
            break
    return out


def stamp_vn(items):
    stamps = sorted(i.get("published_vn", "") for i in items if i.get("published_vn"))
    if stamps:
        try:
            d = dt.datetime.strptime(stamps[-1], "%Y-%m-%d %H:%M")
            return d.strftime("%H:%M %d/%m")
        except ValueError:
            pass
    return dt.datetime.now(VN_TZ).strftime("%H:%M %d/%m")


def build_message(chosen, all_new):
    lines = [f"📰 Bảng tin vĩ mô H79 – {stamp_vn(all_new)} (giờ VN)", ""]
    lines += [f"• {shorten(i['title'])}" for i in chosen]
    lines += ["", f"👉 {BOARD_URL}"]
    return "\n".join(lines)


def board_hash(chosen):
    return hashlib.sha1("\n".join(sorted(item_id(i) for i in chosen)).encode()).hexdigest()[:16]


def load_state(path):
    s = read_json(path, {})
    if not isinstance(s, dict):
        s = {}
    s.setdefault("ids", [])
    s.setdefault("boards", [])
    return s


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


def run(features=None, macro=None, state_path=None, base_sha=None, send=None, dry=None, latest_only=None, commit=None):
    """Trả về chuỗi tin đã gửi (hoặc sẽ gửi khi dry), None nếu không gửi. Không bao giờ ném lỗi ra ngoài."""
    send = send or tg_send
    commit = commit or commit_state
    dry = (os.environ.get("DRY_RUN") == "1") if dry is None else dry
    latest_only = (os.environ.get("DRY_LATEST") == "1") if latest_only is None else latest_only
    state_path = Path(state_path or ROOT / "data" / "telegram-macro-state.json")
    try:
        if not feature_on(features):
            print("telegramMacroPost tắt – không gửi")
            return None
        current = (read_json(macro or ROOT / "data" / "macro-news.json", {}) or {}).get("items") or []
        base = base_items(base_sha if base_sha is not None else os.environ.get("BASE_SHA", ""))
        fresh = new_items(current, base, latest_only)
        state = load_state(state_path)
        fresh = [i for i in fresh if item_id(i) not in set(state["ids"])]
        chosen = pick_lines(fresh)
        if not chosen:
            print("Không có tin vĩ mô mới để gửi")
            return None
        h = board_hash(chosen)
        if h in state["boards"]:
            print("Bảng này đã gửi rồi – bỏ qua")
            return None
        text = build_message(chosen, fresh)
        if dry:
            print("[DRY_RUN] tin sẽ gửi:\n" + text)
            return text
        if not send(text):
            return None
        state["ids"] = (state["ids"] + [item_id(i) for i in fresh])[-KEEP * 5:]
        state["boards"] = (state["boards"] + [h])[-KEEP:]
        state["last_sent"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        state_path.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        commit(state_path)
        return text
    except Exception as ex:
        print("macro telegram lỗi (bỏ qua, không ảnh hưởng publish):", type(ex).__name__)
        return None


def main():
    run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

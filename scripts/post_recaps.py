#!/usr/bin/env python3
"""Hub H79 – đăng báo cáo tuần/tháng lên Fanpage và Telegram @HTFXGROUP, mỗi kênh một công tắc riêng.

  data/features.json "fbPerformanceRecap"       true → đăng Fanpage (ảnh thẻ + chữ). Mặc định false = không đăng.
  data/features.json "telegramPerformanceRecap" true → gửi Telegram @HTFXGROUP (ảnh thẻ + chữ). Mặc định false = không đăng.

- Chỉ đăng báo cáo mới nhất của từng loại, và chỉ khi báo cáo đó được tạo trong vòng MAX_AGE_DAYS ngày
  (bật công tắc muộn không làm đăng bù báo cáo cũ).
- Mỗi báo cáo chỉ đăng một lần trên mỗi kênh: data/recaps/posted.json.
- DRY_RUN=1: không gọi Facebook/Telegram, chỉ in việc sẽ làm.
- Không bao giờ làm hỏng job: lỗi thì ghi log và thoát 0. Không in token.

Env: FB_PAGE_ID, FB_PAGE_ACCESS_TOKEN, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID (mặc định @HTFXGROUP), RECAP_KIND=weekly|monthly|auto.
"""
import json, os, sys, uuid, urllib.error, urllib.parse, urllib.request, importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECAPS = ROOT / "data" / "recaps"
POSTED = RECAPS / "posted.json"
FEATURES = ROOT / "data" / "features.json"
VN = timezone(timedelta(hours=7))
MAX_AGE_DAYS = 3
CHAT = os.environ.get("TELEGRAM_CHAT_ID") or "-1001396622973"
DRY = os.environ.get("DRY_RUN", "0") == "1"


def read_json(p, fb):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return fb


def multipart(fields, file_field, filename, data, mime="image/png"):
    b = "----H79Boundary" + uuid.uuid4().hex
    out = []
    for k, v in fields.items():
        out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode(), str(v).encode("utf-8"), b"\r\n"]
    out += [f"--{b}\r\n".encode(), f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode(),
            f"Content-Type: {mime}\r\n\r\n".encode(), data, b"\r\n", f"--{b}--\r\n".encode()]
    return b"".join(out), f"multipart/form-data; boundary={b}"


def card(rec):
    spec = importlib.util.spec_from_file_location("recap_card", Path(__file__).resolve().parent / "recap_card.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.render(rec)


def post_fb(text, img, rid):
    page, tok = (os.environ.get("FB_PAGE_ID") or "").strip(), (os.environ.get("FB_PAGE_ACCESS_TOKEN") or "").strip()
    if not (page and tok):
        raise RuntimeError("thiếu FB_PAGE_ID / FB_PAGE_ACCESS_TOKEN")
    body, ct = multipart({"caption": text, "access_token": tok}, "source", f"h79-{rid}.png", img)
    req = urllib.request.Request(f"https://graph.facebook.com/v21.0/{urllib.parse.quote(page, safe='')}/photos", data=body,
                                 headers={"Content-Type": ct}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Facebook HTTP {e.code}") from None
    return str(j.get("post_id") or j.get("id") or "")


def post_tg(text, img):
    tok = (os.environ.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if not tok:
        raise RuntimeError("thiếu TELEGRAM_BOT_TOKEN")
    caption = text if len(text.encode("utf-16-le")) // 2 <= 1024 else text[:1000]
    body, ct = multipart({"chat_id": CHAT, "caption": caption}, "photo", "h79-recap.png", img)
    req = urllib.request.Request(f"https://api.telegram.org/bot{tok}/sendPhoto", data=body, headers={"Content-Type": ct}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            j = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Telegram HTTP {e.code}") from None
    return str(((j or {}).get("result") or {}).get("message_id") or "")


def fresh(rec, now):
    try:
        g = datetime.strptime(rec["generated_vn"], "%H:%M %d/%m/%Y").replace(tzinfo=VN)
    except Exception:
        return False
    return now - g <= timedelta(days=MAX_AGE_DAYS)


def main():
    try:
        feats = read_json(FEATURES, {})
        fb_on = feats.get("fbPerformanceRecap") is True
        tg_on = feats.get("telegramPerformanceRecap") is True
        kind = (os.environ.get("RECAP_KIND") or "auto").strip()
        now = datetime.now(VN)
        if kind == "auto":
            kinds = []
            if now.weekday() == 6:
                kinds.append("weekly")
            if now.day == 1:
                kinds.append("monthly")
            if not kinds:
                kinds = ["weekly"]
        else:
            kinds = [kind]
        ix = read_json(RECAPS / "index.json", {})
        posted = read_json(POSTED, {})
        changed = False
        print(f"Công tắc: fbPerformanceRecap={'bật' if fb_on else 'tắt'}, telegramPerformanceRecap={'bật' if tg_on else 'tắt'}" + (" [DRY_RUN]" if DRY else ""))
        for k in kinds:
            lst = ix.get(k) or []
            if not lst:
                print(f"{k}: chưa có báo cáo")
                continue
            rid = lst[0]["id"]
            rec = read_json(RECAPS / f"{rid}.json", None)
            if not rec:
                print(f"{rid}: không đọc được")
                continue
            img = card(rec)
            out = Path(os.environ.get("RECAP_CARD_OUT") or "")
            if os.environ.get("RECAP_CARD_OUT"):
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(img)
            print(f"{rid}: đã tạo ảnh thẻ ({len(img)} bytes)")
            for ch, on, fn in (("facebook", fb_on, lambda: post_fb(rec["post_vi"], img, rid)), ("telegram", tg_on, lambda: post_tg(rec["post_vi"], img))):
                done = posted.setdefault(ch, [])
                if not on:
                    print(f"{rid}: {ch} tắt – không đăng")
                    continue
                if rid in done:
                    print(f"{rid}: {ch} đã đăng trước đó – bỏ qua")
                    continue
                if not fresh(rec, now):
                    print(f"{rid}: {ch} báo cáo cũ hơn {MAX_AGE_DAYS} ngày – không đăng bù")
                    continue
                if DRY:
                    print(f"{rid}: [DRY_RUN] sẽ đăng {ch}")
                    continue
                try:
                    pid = fn()
                    print(f"{rid}: đã đăng {ch} id={pid}")
                    done.append(rid)
                    changed = True
                except Exception as ex:
                    print(f"{rid}: LỖI đăng {ch} – {ex}")
        if changed:
            POSTED.write_text(json.dumps(posted, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    except Exception as ex:
        print("Đăng báo cáo lỗi (bỏ qua):", type(ex).__name__, ex)
    return 0


if __name__ == "__main__":
    sys.exit(main())

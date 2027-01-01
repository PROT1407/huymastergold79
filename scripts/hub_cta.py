"""Hub H79 – dòng dẫn ngắn về trang hồ sơ giao dịch, gắn cuối bài tự đăng (Fanpage, Telegram bản tiếng Việt).

Chỉ thêm khi data/features.json "hubCtaLine" là true. Tắt, thiếu khóa hoặc lỗi đọc file → trả nguyên văn bản cũ.
Không bao giờ ném lỗi ra ngoài.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = "hubCtaLine"
LINE_VI = "📊 Hồ sơ giao dịch tài khoản thật H79, số liệu cập nhật hằng ngày: https://h79gold.com/track-record.html"


def enabled(features=None):
    try:
        j = json.loads(Path(features or ROOT / "data" / "features.json").read_text(encoding="utf-8"))
        return isinstance(j, dict) and j.get(KEY) is True
    except Exception:
        return False


def add(text, en=False, limit=None, features=None):
    """Nối dòng CTA vào cuối text (chỉ bản tiếng Việt). limit: giới hạn ký tự (caption Telegram); quá giới hạn thì giữ nguyên."""
    try:
        if en or not text or not enabled(features):
            return text
        if "h79gold.com/track-record.html" in text:
            return text
        new = text.rstrip() + "\n\n" + LINE_VI
        if limit and len(new.encode("utf-16-le")) // 2 > limit:
            return text
        return new
    except Exception:
        return text

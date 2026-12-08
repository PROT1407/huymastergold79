"""Chặn bản Anh còn sót tiếng Việt (bản Python của h79-ai-server/src/vi-guard.js)."""
from __future__ import annotations

import re
import unicodedata

VI_LETTERS = re.compile(r"[ăâđêôơưĂÂĐÊÔƠƯ\u0300\u0301\u0303\u0309\u0323]")
VI_TONED = re.compile(
    r"[àáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ"
    r"ÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]"
)
VI_WORDS = re.compile(r"\b(?:xem\s*x[eé]t|h[oỗ]\s*tr[oợ]|k[ìi]\s*v[oọ]ng|kh[oô]ng|c[uủ]a|nh[uư]ng|đ[eể]|v[aà]ng)\b", re.I)


def vietnamese_leftovers(text: str) -> list[str]:
    s = unicodedata.normalize("NFC", str(text or ""))
    out: list[str] = []
    for w in re.findall(r"[^\s|,;:()\[\]\"“”]+", s):
        if (VI_LETTERS.search(w) or VI_TONED.search(w)) and w not in out:
            out.append(w)
    for w in VI_WORDS.findall(s):
        if w not in out:
            out.append(w)
    return out

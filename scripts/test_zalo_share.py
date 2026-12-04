#!/usr/bin/env python3
"""Zalo share helper in admin: snippet from post data only, plain URL, copy + Zalo share."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def zone_line(label, o):
    if not o or not o.get("zone"):
        return ""
    parts = [f"{label} {str(o['zone']).strip()}"]
    if o.get("sl"):
        parts.append(f"SL {str(o['sl']).strip()}")
    if o.get("tp"):
        tp = re.sub(r"\s+", " ", str(o["tp"]).strip())
        if tp:
            parts.append(f"TP {tp}")
    return " | ".join(parts)


def zalo_snippet(s, site="https://h79gold.com/"):
    title = re.sub(r"\s+", " ", str(s.get("headline") or s.get("title") or "")).strip()
    m = s.get("summary") or {}
    lines = []
    if title:
        lines.append(title)
    sell = zone_line("BÁN", m.get("sell"))
    buy = zone_line("MUA", m.get("buy"))
    if sell:
        lines.append(sell)
    if buy:
        lines.append(buy)
    path = s.get("url") or ""
    url = path if re.match(r"^https?://", path, re.I) else (site + path.lstrip("/") if path else "")
    if url:
        lines.append(url)
    return "\n".join(lines)


class ZaloSnippet(unittest.TestCase):
    def test_uses_only_post_zones_and_plain_url(self):
        data = json.loads((ROOT / "data/strategies.json").read_text(encoding="utf-8"))
        s = next(x for x in data["strategies"] if x.get("id") == "2026-12-04-tong-quan-1152")
        text = zalo_snippet(s)
        self.assertIn("NHẬN ĐỊNH NHANH", text)
        self.assertIn("BÁN 3770-3715 | SL 3794 | TP 3600-3500-3400", text)
        self.assertIn("MUA 3441-3400 | SL 3380 | TP xem xét mức:3500-3549--", text)
        self.assertIn("https://h79gold.com/bai/2026-12-04-nhan-dinh-vang-tong-quan-1152.html", text)
        self.assertNotIn("[", text)  # no markdown links
        self.assertNotIn("](", text)
        # must not invent figures that are not in the post zones
        self.assertNotIn("3999", text)

    def test_skips_missing_zones_without_inventing(self):
        s = {"headline": "Test title", "url": "bai/x.html", "summary": {}}
        text = zalo_snippet(s)
        self.assertEqual(text, "Test title\nhttps://h79gold.com/bai/x.html")
        self.assertNotIn("BÁN", text)
        self.assertNotIn("MUA", text)


class AdminUi(unittest.TestCase):
    def test_h79_admin_has_helper_and_switches(self):
        html = (ROOT / "h79-admin.html").read_text(encoding="utf-8")
        self.assertIn("Chia sẻ Zalo sau khi đăng bài", html)
        self.assertIn("function zaloSnippet(", html)
        self.assertIn("Sao chép", html)
        self.assertIn("Chia sẻ Zalo", html)
        self.assertIn("zalo.me/share?u=", html)
        self.assertIn("navigator.share", html)
        self.assertIn("https://h79gold.com/", html)
        for key, name in (
            ("telegramChartPhoto", "Gửi kèm ảnh biểu đồ lên Telegram"),
            ("telegramEnPost", "Gửi bản tiếng Anh lên nhóm Telegram quốc tế"),
            ("telegramButtons", "Nút bấm dưới tin Telegram"),
            ("telegramPin", "Tự ghim bài nhận định trên Telegram"),
        ):
            self.assertIn(f"key: '{key}'", html)
            self.assertIn(name, html)

    def test_flags_are_off(self):
        feat = json.loads((ROOT / "data/features.json").read_text(encoding="utf-8"))
        for k in ("telegramChartPhoto", "telegramEnPost", "telegramButtons", "telegramPin"):
            self.assertIs(feat.get(k), False, k)

    def test_post_admin_has_helper(self):
        js = (ROOT / "admin/admin.js").read_text(encoding="utf-8")
        html = (ROOT / "admin/index.html").read_text(encoding="utf-8")
        self.assertIn("function zaloSnippet(", js)
        self.assertIn("showZaloBox(", js)
        self.assertIn("zalo.me/share?u=", js)
        self.assertIn("navigator.share", js)
        self.assertIn('id="zalo-share-box"', html)
        self.assertIn("admin.js?v=3", html)


if __name__ == "__main__":
    unittest.main()

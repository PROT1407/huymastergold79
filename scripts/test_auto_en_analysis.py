#!/usr/bin/env python3
import json
import unittest

from scripts import auto_en_analysis as m


class Numbers(unittest.TestCase):
    def test_keeps_zones(self):
        src = "BÁN 3744-3712 | SL 3754 | TP 3700-3676 MUA 3630-3614-3600 | SL 3556 | TP 3700-3744 và 3745, 3k8"
        dst = "SELL 3744-3712 | SL 3754 | TP 3700-3676 BUY 3630-3614-3600 | SL 3556 | TP 3700-3744 and 3745, 3k8"
        self.assertEqual(m.missing_numbers(src, dst), [])

    def test_accepts_3k8_as_3800(self):
        self.assertEqual(m.missing_numbers("test 3k8", "even 3800"), [])

    def test_detects_drop(self):
        miss = m.missing_numbers("vùng 3745 và 3800", "higher before falling")
        self.assertIn("3745", miss)

    def test_en_num_thousands(self):
        self.assertEqual(m.en_num("3.677 – 3.722"), "3,677 – 3,722")
        self.assertEqual(m.en_num("3744-3712"), "3744-3712")


class Apply(unittest.TestCase):
    def test_apply_sets_en_and_clears_vi_only(self):
        src = {
            "id": "2026-12-03-tong-quan-0940",
            "date": "2026-12-03",
            "time": "09:40",
            "session": "Tổng quan",
            "title": "Vàng 3745",
            "image": "img/charts/gold-2026-12-03-outlook-0940.jpg",
            "vi_only": True,
            "summary": {"trendText": "x", "sell": {"zone": "3744-3712", "sl": "3754", "tp": "3700-3676"},
                        "buy": {"zone": "3630-3614-3600", "sl": "3556", "tp": "3700-3744"}},
            "article": {"sections": [{"h": "", "p": "3745"}]},
        }
        trans = {"title_en": "Gold at 3745", "trendText_en": "wait", "physicalAdvice_en": "Follow the plan.",
                 "image_alt_en": "Gold chart", "sections": [{"h": "", "p": "3745"}]}
        out = m.apply_translation(src, trans)
        self.assertNotIn("vi_only", out)
        self.assertEqual(out["url_en"], "en/posts/2026-12-03-gold-plan-outlook-0940.html")
        self.assertEqual(out["session_en"], "Gold Outlook")
        self.assertEqual(out["summary"]["sell"]["zone_en"], "3744-3712")
        self.assertTrue(out["sellZones_en"][0].startswith("Sell 3744-3712"))
        self.assertEqual(out["article_en"]["sections"][0]["p"], "3745")
        self.assertEqual(m.validate_translation(src, trans), [])


if __name__ == "__main__":
    unittest.main()

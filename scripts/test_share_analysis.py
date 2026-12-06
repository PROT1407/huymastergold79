#!/usr/bin/env python3
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ShareAnalysis(unittest.TestCase):
    def test_flag_is_off(self):
        feat = json.loads((ROOT / 'data/features.json').read_text(encoding='utf-8'))
        self.assertIs(feat.get('shareAnalysis'), False)
        self.assertIs(feat.get('homeOrders'), True)
        self.assertIs(feat.get('botVang'), True)
        self.assertIs(feat.get('autoEnAnalysis'), True)

    def test_admin_has_toggle(self):
        html = (ROOT / 'h79-admin.html').read_text(encoding='utf-8')
        self.assertIn("key: 'shareAnalysis'", html)
        self.assertIn('Nút chia sẻ trên khung nhận định', html)

    def test_share_html_uses_plain_urls_and_post_path(self):
        js = (ROOT / 'js/common.js').read_text(encoding='utf-8')
        self.assertIn('H.analysisShareHTML', js)
        self.assertIn('data-feature="shareAnalysis"', js)
        self.assertIn('facebook.com/sharer/sharer.php?u=', js)
        self.assertIn('zalo.me/share?u=', js)
        self.assertIn('t.me/share/url?url=', js)
        self.assertIn('navigator.share', js)
        self.assertIn('Đã chép link', js)
        self.assertIn('Link copied', js)

    def test_en_share_omits_zalo_vn_keeps_it(self):
        js = (ROOT / 'js/common.js').read_text(encoding='utf-8')
        self.assertNotIn('Share on Zalo', js)
        self.assertIn('Chia sẻ Zalo', js)
        self.assertIn("EN ? '' : `<a target=\"_blank\" rel=\"noopener\" href=\"https://zalo.me/share?u=${u}\">Chia sẻ Zalo</a>`", js)
        self.assertIn("EN ? '' : `<a class=\"h79share-za\" target=\"_blank\" rel=\"noopener\" href=\"https://zalo.me/share?u=${u}\">${L.za}</a>`", js)
        self.assertIn('Share on Facebook', js)
        self.assertIn('Share on Telegram', js)

    def test_renderers_pass_post_url(self):
        vn = (ROOT / 'js/app.js').read_text(encoding='utf-8')
        en = (ROOT / 'js/en-h79.js').read_text(encoding='utf-8')
        self.assertIn('H.analysisShareHTML(s.url,', vn)
        self.assertIn('H.analysisShareHTML(s.url_en || s.url,', en)
        css = (ROOT / 'css/site.css').read_text(encoding='utf-8')
        self.assertIn('.h79share[hidden]', css)

    def test_abs_post_url_shape_in_helper(self):
        # The VN 03/12 post path must be used as-is (no invented figures in share helpers).
        data = json.loads((ROOT / 'data/strategies.json').read_text(encoding='utf-8'))
        s = next(x for x in data['strategies'] if x.get('id') == '2026-12-03-tong-quan-0940')
        self.assertEqual(s.get('url'), 'bai/2026-12-03-nhan-dinh-vang-tong-quan-0940.html')
        self.assertEqual(s.get('url_en'), 'en/posts/2026-12-03-gold-plan-outlook-0940.html')
        self.assertIn('3630-3614', (s.get('summary') or {}).get('trendText') or '')


if __name__ == '__main__':
    unittest.main()

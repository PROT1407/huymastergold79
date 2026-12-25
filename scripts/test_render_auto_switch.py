#!/usr/bin/env python3
"""Master switch h79RenderAuto: when false, no script may call the Render AI server."""
import importlib.util
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.request
from contextlib import redirect_stdout
from datetime import datetime
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


pub = load('h79_publish', 'h79_publish.py')
aen = load('auto_en_analysis', 'auto_en_analysis.py')
ds = load('data_summary_draft', 'data_summary_draft.py')
resume = load('h79_render_resume', 'h79_render_resume.py')
MSG = 'h79RenderAuto đang tắt – bỏ qua gọi máy chủ Render'


def no_network(*a, **k):
    raise AssertionError('network call attempted')


class Switch(unittest.TestCase):
    def test_default_on_when_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(pub.render_auto_on(tmp))
            (Path(tmp) / 'data').mkdir()
            (Path(tmp) / 'data' / 'features.json').write_text('{"botVang": false}')
            self.assertTrue(pub.render_auto_on(tmp))
            (Path(tmp) / 'data' / 'features.json').write_text('{"h79RenderAuto": true}')
            self.assertTrue(pub.render_auto_on(tmp))
            (Path(tmp) / 'data' / 'features.json').write_text('{"h79RenderAuto": false}')
            self.assertFalse(pub.render_auto_on(tmp))

    def test_repo_switch_is_off_and_admin_row_exists(self):
        feats = json.loads((ROOT / 'data' / 'features.json').read_text(encoding='utf-8'))
        self.assertIsInstance(feats.get('h79RenderAuto'), bool)
        admin = (ROOT / 'h79-admin.html').read_text(encoding='utf-8')
        self.assertIn("key: 'h79RenderAuto'", admin)
        self.assertIn('Tự động gọi máy chủ Render (bảng tin, dịch bài, tóm tắt)', admin)


class Publish(unittest.TestCase):
    def run_main(self, flag, task):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'data').mkdir()
            feats = {} if flag is None else {'h79RenderAuto': flag}
            (root / 'data' / 'features.json').write_text(json.dumps(feats))
            reached = []
            with mock.patch.object(pub, 'ROOT', root), \
                 mock.patch.object(pub, 'wake', side_effect=no_network), \
                 mock.patch.object(pub, 'post_board', side_effect=no_network), \
                 mock.patch.object(pub, 'scan_macro_candidates', side_effect=lambda *a, **k: reached.append('scan') or ([], 'none')), \
                 mock.patch.object(pub, 'scan_domestic_prices', side_effect=lambda *a, **k: reached.append('scan') or (False, 'none')), \
                 mock.patch.object(pub, 'already_published', side_effect=lambda *a, **k: reached.append('scan') or True), \
                 mock.patch.object(urllib.request, 'urlopen', side_effect=no_network), \
                 mock.patch.dict(os.environ, {'GITHUB_EVENT_SCHEDULE': '', 'H79_TASK': ''}):
                buf = io.StringIO()
                with redirect_stdout(buf):
                    code = pub.main([task])
            return code, buf.getvalue(), reached

    def test_off_skips_every_task_without_render(self):
        for task in ('macro', 'domestic', 'weekly'):
            code, log, reached = self.run_main(False, task)
            self.assertEqual(code, 0, task)
            self.assertIn(MSG, log)
            self.assertEqual(reached, [], task)

    def test_on_or_missing_runs_as_before(self):
        for flag in (True, None):
            for task in ('macro', 'domestic', 'weekly'):
                code, log, reached = self.run_main(flag, task)
                self.assertEqual(code, 0)
                self.assertNotIn(MSG, log)
                self.assertTrue(reached, (flag, task))


VI = {"id": "t1", "date": None, "title": "Vàng 3745", "headline": "Vàng 3745",
      "summary": {"trendText": "x", "sell": {"zone": "3744-3712", "sl": "3754", "tp": "3700-3676"}},
      "article": {"sections": [{"h": "", "p": "3745"}]}}


class AutoEn(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'data').mkdir()
        vi = dict(VI, date=datetime.now(aen.VN).strftime('%Y-%m-%d'))
        (self.root / 'data/strategies.json').write_text(json.dumps({'strategies': [vi]}), encoding='utf-8')
        p = mock.patch.multiple(aen, ROOT=self.root, PENDING=self.root / 'data/en-pending.json')
        p.start(); self.addCleanup(p.stop)
        t = mock.patch.object(aen, 'load_token', return_value='x'); t.start(); self.addCleanup(t.stop)
        n = mock.patch.object(urllib.request, 'urlopen', side_effect=no_network); n.start(); self.addCleanup(n.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def features(self, f):
        (self.root / 'data/features.json').write_text(json.dumps(f), encoding='utf-8')

    def test_off_never_translates(self):
        self.features({'autoEnMode': 'publish', 'h79RenderAuto': False})
        with mock.patch.object(aen, 'call_translate', side_effect=no_network) as ct:
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(aen.main([]), 0)
                self.assertEqual(aen.main(['--id', 't1', '--force']), 0)
            self.assertEqual(ct.call_count, 0)
        self.assertIn(MSG, buf.getvalue())
        s = json.loads((self.root / 'data/strategies.json').read_text())['strategies'][0]
        self.assertNotIn('title_en', s)

    def test_off_still_publishes_approved_en(self):
        self.features({'autoEnMode': 'review', 'h79RenderAuto': False})
        trans = {"title_en": "Gold at 3745", "trendText_en": "wait",
                 "sections": [{"h": "", "p": "3745 3744 3712 3754 3700 3676"}]}
        entry = aen.apply_translation(dict(VI), trans)
        (self.root / 'data/en-pending.json').write_text(json.dumps({'items': [
            {'id': 't1', 'status': 'approved', 'trans': trans, 'entry': entry}]}), encoding='utf-8')
        with mock.patch.object(aen, 'call_translate', side_effect=no_network):
            with redirect_stdout(io.StringIO()):
                self.assertEqual(aen.main([]), 0)
        s = json.loads((self.root / 'data/strategies.json').read_text())['strategies'][0]
        self.assertEqual(s.get('title_en'), 'Gold at 3745')

    def test_on_translates_as_before(self):
        self.features({'autoEnMode': 'publish', 'h79RenderAuto': True})
        with mock.patch.object(aen, 'translate_checked', return_value=(None, 'test')) as ct:
            with redirect_stdout(io.StringIO()):
                aen.main([])
            self.assertEqual(ct.call_count, 1)


class Draft(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'data').mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data):
        (self.root / 'data' / name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def test_off_draft_and_kick_skip_render(self):
        self.write('features.json', {'dataSummaryReview': True, 'h79RenderAuto': False})
        with mock.patch.object(urllib.request, 'urlopen', side_effect=no_network):
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(ds.run_draft(poster=no_network, waker=no_network, root=self.root), 0)
                self.assertEqual(ds.kick(root=self.root), 0)
        self.assertEqual(buf.getvalue().count(MSG), 2)
        self.assertFalse((self.root / 'data' / 'macro-pending.json').exists())

    def test_off_apply_still_publishes_approved(self):
        self.write('features.json', {'dataSummaryReview': True, 'h79RenderAuto': False})
        self.write('macro-news.json', {'updated': '2026-12-23', 'items': [{'date': '2026-12-22', 'title': 'cũ', 'summary': 'x'}]})
        item = {'date': '2026-12-23', 'title': 'PCE lõi tháng 11', 'summary': 'Lạm phát lõi tăng 0,2%.',
                'source': {'name': 'BEA', 'url': 'https://www.bea.gov/news/2026/personal-income'}}
        self.write('macro-pending.json', {'items': [{'id': 'data-20261223-1330', 'status': 'approved', 'item': item}]})
        old_push = ds.push
        ds.push = lambda *a, **k: True
        os.environ['SKIP_SEO'] = '1'
        try:
            with mock.patch.object(ds.pub, 'wake', side_effect=no_network), \
                 mock.patch.object(urllib.request, 'urlopen', side_effect=no_network), \
                 redirect_stdout(io.StringIO()):
                self.assertEqual(ds.run_apply(root=self.root), 0)
        finally:
            ds.push = old_push
            os.environ.pop('SKIP_SEO', None)
        macro = json.loads((self.root / 'data' / 'macro-news.json').read_text())
        self.assertEqual(macro['items'][0]['title'], 'PCE lõi tháng 11')
        pend = json.loads((self.root / 'data' / 'macro-pending.json').read_text())
        self.assertEqual(pend['items'][0]['status'], 'published')


class Resume(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'data').mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def feats(self):
        return json.loads((self.root / 'data' / 'features.json').read_text())

    def run_at(self, iso):
        with redirect_stdout(io.StringIO()):
            return resume.main(now=datetime.fromisoformat(iso), root=self.root)

    def test_before_jan1_keeps_off(self):
        (self.root / 'data' / 'features.json').write_text('{"h79RenderAuto": false, "botVang": true}')
        self.assertEqual(self.run_at('2026-12-31T23:59:00+07:00'), 0)
        self.assertIs(self.feats()['h79RenderAuto'], False)
        self.assertFalse((self.root / 'data' / 'h79-render-resumed.json').exists())

    def test_jan1_turns_on_once_and_keeps_other_keys(self):
        (self.root / 'data' / 'features.json').write_text('{"h79RenderAuto": false, "botVang": true}')
        # 17:05 UTC Dec 31 = 00:05 VN Jan 1
        self.assertEqual(self.run_at('2027-01-01T00:15:00+00:00'), 0)
        self.assertIs(self.feats()['h79RenderAuto'], True)
        self.assertIs(self.feats()['botVang'], True)
        (self.root / 'data' / 'features.json').write_text('{"h79RenderAuto": false, "botVang": true}')
        self.run_at('2027-01-02T08:05:00+07:00')
        self.assertIs(self.feats()['h79RenderAuto'], False)

    def test_after_window_never_changes(self):
        (self.root / 'data' / 'features.json').write_text('{"h79RenderAuto": false}')
        self.run_at('2027-01-05T08:00:00+07:00')
        self.assertIs(self.feats()['h79RenderAuto'], False)


if __name__ == '__main__':
    unittest.main()

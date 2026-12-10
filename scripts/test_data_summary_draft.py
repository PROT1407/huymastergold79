#!/usr/bin/env python3
"""Tests for the US data-summary draft held for admin review (scripts/data_summary_draft.py)."""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('data_summary_draft', ROOT / 'scripts' / 'data_summary_draft.py')
ds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ds)
bnt = ds.bnt


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


CAL = {'events': [
    {'title': 'Federal Funds Rate', 'impact': 'High', 'time_utc': '2026-12-09T19:00:00Z'},
    {'title': 'FOMC Statement', 'impact': 'High', 'time_utc': '2026-12-09T19:00:00Z'},
    {'title': 'Core CPI m/m', 'impact': 'High', 'time_utc': '2026-12-10T13:30:00Z'},
    {'title': 'CPI y/y', 'impact': 'High', 'time_utc': '2026-12-10T13:30:00Z'},
    {'title': 'Unemployment Claims', 'impact': 'Medium', 'time_utc': '2026-12-10T13:30:00Z'},
]}
OLD_ITEM = {'date': '2026-12-10', 'title': 'CPI tháng 11 giảm 0,1%', 'summary': 'x', 'published_vn': '2026-12-10 21:48'}
SRC = 'https://www.kitco.com/news/article/2026-12-10/gold-price-sees-further-selling-pressure'


def payload():
    return {
        'ok': True, 'task': 'macro',
        'clock': {'dateVn': '2026-12-10', 'timeVn': '21:12', 'weekdayVn': 'Thứ Năm', 'timeEn': 'Thursday, December 10, 2026, 09:12 EST'},
        'sources': [{'name': 'Kitco', 'url': SRC}],
        'board': {'items': [
            {'title': 'CPI tháng 11: chỉ số chung giảm 0,1%, lạm phát lõi vẫn 2,9%',
             'summary': 'Bộ Lao động Mỹ công bố CPI tháng 11 giảm 0,1% theo tháng. Mức giảm chủ yếu do năng lượng.',
             'reason': 'Sau số liệu, giá vàng chịu áp lực bán.', 'impact': 'giảm', 'category': 'Fed', 'source_url': SRC,
             'title_en': 'November CPI falls 0.1%, core holds at 2.9%',
             'summary_en': 'US consumer prices fell 0.1% in November. The data came out at 8:30 PM Vietnam time.',
             'reason_en': 'Gold came under selling pressure after the data.'},
            {'title': 'Tin thứ hai', 'summary': 'không lấy', 'source_url': SRC},
        ]},
    }


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / 'data').mkdir()
        self.write('calendar-us.json', CAL)
        self.write('macro-news.json', {'updated': '2026-12-10', 'items': [OLD_ITEM]})
        self.write('features.json', {'dataSummaryReview': True})
        self.calls = []
        self._push = ds.push
        ds.push = lambda *a, **k: True
        os.environ['SKIP_SEO'] = '1'

    def tearDown(self):
        ds.push = self._push
        os.environ.pop('SKIP_SEO', None)
        self.tmp.cleanup()

    def write(self, name, data):
        (self.root / 'data' / name).write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')

    def read(self, name):
        return json.loads((self.root / 'data' / name).read_text(encoding='utf-8'))

    def poster(self, base, task, datetime_vn, event=None):
        self.calls.append(event)
        return payload()

    def draft(self, now):
        return ds.run_draft(now=utc(now), poster=self.poster, waker=lambda base: None, root=self.root)


class EventsTest(Base):
    def test_data_events_skip_fed_and_group_cpi(self):
        events = ds.data_events(CAL)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]['titles'], ['Core CPI m/m', 'CPI y/y'])

    def test_targets_only_when_switch_on(self):
        self.assertEqual(ds.draft_targets(CAL, self.root), [utc('2026-12-10T14:10:00'), utc('2026-12-10T15:00:00')])
        self.write('features.json', {'dataSummaryReview': False})
        self.assertEqual(ds.draft_targets(CAL, self.root), [])
        self.write('features.json', {})
        self.assertEqual(ds.draft_targets(CAL, self.root), [])


class DraftTest(Base):
    def test_switch_off_writes_nothing(self):
        self.write('features.json', {'dataSummaryReview': False})
        self.assertEqual(self.draft('2026-12-10T14:12:00'), 0)
        self.assertEqual(self.calls, [])
        self.assertFalse((self.root / 'data' / 'macro-pending.json').exists())

    def test_first_draft_goes_to_pending_not_board(self):
        self.assertEqual(self.draft('2026-12-10T14:12:00'), 0)
        self.assertEqual(self.calls[0]['kind'], 'data')
        self.assertEqual(self.calls[0]['time_utc'], '2026-12-10T13:30:00Z')
        self.assertIn('ET', self.calls[0]['time_et'])
        pend = self.read('macro-pending.json')
        self.assertEqual(len(pend['items']), 1)
        entry = pend['items'][0]
        self.assertEqual((entry['id'], entry['status'], entry['version']), ('data-20261210-1330', 'pending', 1))
        item = entry['item']
        self.assertEqual(item['title'], 'CPI tháng 11: chỉ số chung giảm 0,1%, lạm phát lõi vẫn 2,9%')
        self.assertEqual(item['source']['url'], SRC)
        for key in ('summary', 'reason', 'title_en', 'summary_en', 'reason_en', 'time_vn', 'time_en'):
            self.assertTrue(item.get(key), key)
        self.assertNotIn('Vietnam', item['summary_en'])
        self.assertIn('fell 0.1%', item['summary_en'])
        self.assertEqual(self.read('macro-news.json')['items'], [OLD_ITEM])

    def test_too_early_or_too_late_does_nothing(self):
        self.draft('2026-12-10T13:45:00')
        self.draft('2026-12-10T22:00:00')
        self.assertEqual(self.calls, [])

    def test_refresh_once_at_t90_unless_edited(self):
        self.draft('2026-12-10T14:12:00')
        self.draft('2026-12-10T14:40:00')  # T+70: no refresh yet
        self.assertEqual(len(self.calls), 1)
        self.draft('2026-12-10T15:02:00')  # T+92: refresh
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(self.read('macro-pending.json')['items'][0]['version'], 2)
        self.draft('2026-12-10T15:40:00')  # no third write
        self.assertEqual(len(self.calls), 2)

    def test_edited_or_rejected_draft_is_never_overwritten(self):
        self.draft('2026-12-10T14:12:00')
        pend = self.read('macro-pending.json')
        pend['items'][0]['edited'] = True
        pend['items'][0]['item']['title'] = 'Anh Huy sửa'
        self.write('macro-pending.json', pend)
        self.draft('2026-12-10T15:02:00')
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.read('macro-pending.json')['items'][0]['item']['title'], 'Anh Huy sửa')
        pend['items'][0]['status'] = 'rejected'
        self.write('macro-pending.json', pend)
        self.draft('2026-12-10T15:02:00')
        self.assertEqual(len(self.calls), 1)

    def test_generator_no_articles_is_quiet(self):
        def poster(*a, **k):
            raise SystemExit('no articles')
        self.assertEqual(ds.run_draft(now=utc('2026-12-10T14:12:00'), poster=poster, waker=lambda b: None, root=self.root), 0)
        self.assertFalse((self.root / 'data' / 'macro-pending.json').exists())


class ApproveTest(Base):
    def test_approve_adds_on_top_and_keeps_old_items(self):
        self.draft('2026-12-10T14:12:00')
        pend = self.read('macro-pending.json')
        pend['items'][0]['status'] = 'approved'
        pend['items'][0]['item']['summary'] = 'Bản anh sửa.'
        self.write('macro-pending.json', pend)
        self.assertEqual(ds.run_apply(now=utc('2026-12-10T15:20:00'), root=self.root), 0)
        items = self.read('macro-news.json')['items']
        self.assertEqual(len(items), 2)
        self.assertEqual(items[1], OLD_ITEM)
        self.assertEqual(items[0]['summary'], 'Bản anh sửa.')
        self.assertEqual(items[0]['published_vn'], '2026-12-10 22:20')
        self.assertEqual(items[0]['slot'], 'toi')
        self.assertEqual(self.read('macro-pending.json')['items'][0]['status'], 'published')
        # running again publishes nothing twice
        ds.run_apply(now=utc('2026-12-10T15:25:00'), root=self.root)
        self.assertEqual(len(self.read('macro-news.json')['items']), 2)

    def test_pending_or_rejected_never_publish(self):
        self.draft('2026-12-10T14:12:00')
        ds.run_apply(now=utc('2026-12-10T15:20:00'), root=self.root)
        self.assertEqual(self.read('macro-news.json')['items'], [OLD_ITEM])

    def test_approved_without_source_stays_pending(self):
        self.draft('2026-12-10T14:12:00')
        pend = self.read('macro-pending.json')
        pend['items'][0]['status'] = 'approved'
        pend['items'][0]['item']['source'] = {}
        self.write('macro-pending.json', pend)
        ds.run_apply(now=utc('2026-12-10T15:20:00'), root=self.root)
        self.assertEqual(self.read('macro-news.json')['items'], [OLD_ITEM])
        self.assertEqual(self.read('macro-pending.json')['items'][0]['status'], 'pending')


class KickAndWatcherTest(Base):
    def test_kick_only_when_due_and_on(self):
        os.environ['DRY_RUN'] = '1'
        try:
            self.assertEqual(ds.kick(now=utc('2026-12-10T14:30:00'), root=self.root), 0)
            self.write('features.json', {'dataSummaryReview': False})
            self.assertEqual(ds.kick(now=utc('2026-12-10T14:30:00'), root=self.root), 0)
        finally:
            os.environ.pop('DRY_RUN', None)

    def test_watcher_targets(self):
        old = bnt.ROOT
        bnt.ROOT = self.root
        try:
            kinds = bnt.target_kinds(utc('2026-12-10T13:00:00'), speeches=[])
            self.assertEqual(kinds[utc('2026-12-10T14:10:00')], {'draft'})
            self.assertEqual(kinds[utc('2026-12-10T15:00:00')], {'draft'})
            self.assertEqual(kinds[utc('2026-12-09T19:50:00')], {'macro'})
            self.write('features.json', {'dataSummaryReview': False})
            kinds = bnt.target_kinds(utc('2026-12-10T13:00:00'), speeches=[])
            self.assertEqual(sorted(kinds), [utc('2026-12-09T19:50:00'), utc('2026-12-09T20:35:00')])
            self.assertTrue(all(v == {'macro'} for v in kinds.values()))
        finally:
            bnt.ROOT = old


SPDR_VI = 'Quỹ SPDR Gold Trust nắm 1.034,43 tấn vàng tính đến ngày 9/12/2026, tăng 1,42 tấn so với phiên trước (8/12/2026).'
SPDR_EN = 'SPDR Gold Trust (GLD) held 1,034.43 tonnes of gold as of 9/12/2026, up 1.42 tonnes from the previous session (8/12/2026).'


def spdr_payload():
    p = payload()
    first = p['board']['items'][0]
    first['summary'] = first['summary'] + ' ' + SPDR_VI
    first['summary_en'] = 'US consumer prices fell 0.1% in November. ' + SPDR_EN
    return p


class FocusTest(Base):
    def spdr_poster(self, base, task, datetime_vn, event=None):
        self.calls.append(event)
        return spdr_payload()

    def test_draft_drops_spdr_sentence_vi_and_en(self):
        ds.run_draft(now=utc('2026-12-10T14:12:00'), poster=self.spdr_poster, waker=lambda b: None, root=self.root)
        item = self.read('macro-pending.json')['items'][0]['item']
        self.assertNotIn('SPDR', item['summary'])
        self.assertNotIn('SPDR', item['summary_en'])
        self.assertIn('Mức giảm chủ yếu do năng lượng.', item['summary'])
        self.assertIn('fell 0.1%', item['summary_en'])

    def test_refresh_cannot_restore_spdr_or_cleaned_text(self):
        self.draft('2026-12-10T14:12:00')
        ds.run_draft(now=utc('2026-12-10T15:02:00'), poster=self.spdr_poster, waker=lambda b: None, root=self.root)
        entry = self.read('macro-pending.json')['items'][0]
        self.assertEqual(entry['version'], 2)
        self.assertNotIn('SPDR', json.dumps(entry['item'], ensure_ascii=False))

    def test_late_first_draft_has_no_refresh_due(self):
        # The real CPI draft data-20261210-1330 was written at 17:01Z, T+211: no refresh is due.
        ds.run_draft(now=utc('2026-12-10T17:01:16'), poster=self.spdr_poster, waker=lambda b: None, root=self.root)
        ds.run_draft(now=utc('2026-12-10T21:00:00'), poster=self.spdr_poster, waker=lambda b: None, root=self.root)
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn('SPDR', (self.root / 'data' / 'macro-pending.json').read_text(encoding='utf-8'))

    def test_apply_drops_spdr_before_publishing(self):
        pend = {'items': [{'id': 'data-20261210-1330', 'status': 'approved', 'version': 1,
                           'event': {'titles': ['CPI m/m', 'Core CPI m/m']},
                           'item': {'title': 'CPI tháng 11', 'summary': 'CPI tháng 11 giảm 0,1%. ' + SPDR_VI,
                                    'summary_en': 'CPI fell 0.1%. ' + SPDR_EN,
                                    'source': {'name': 'Kitco', 'url': SRC}}}]}
        self.write('macro-pending.json', pend)
        ds.run_apply(now=utc('2026-12-10T18:00:00'), root=self.root)
        top = self.read('macro-news.json')['items'][0]
        self.assertEqual(top['summary'], 'CPI tháng 11 giảm 0,1%.')
        self.assertEqual(top['summary_en'], 'CPI fell 0.1%.')

    def test_jobs_release_keeps_jobs_sentences(self):
        item = {'summary': 'Nền kinh tế Mỹ tạo thêm 180.000 việc làm. Tỷ lệ thất nghiệp tăng lên 4,5%.',
                'summary_en': 'The U.S. economy added 180,000 jobs. The unemployment rate rose to 4.5%.'}
        before = dict(item)
        ds.focus_data_item(item, ['Nonfarm Payrolls', 'Unemployment Rate'])
        self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()

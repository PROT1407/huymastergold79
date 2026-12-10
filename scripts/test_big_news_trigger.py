import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

spec = importlib.util.spec_from_file_location('bnt', Path(__file__).with_name('big_news_trigger.py'))
bnt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bnt)


def utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


CAL = {'events': [
    {'title': 'Federal Funds Rate', 'impact': 'High', 'time_utc': '2026-12-09T19:00:00Z'},
    {'title': 'CPI m/m', 'impact': 'High', 'time_utc': '2026-12-10T13:30:00Z'},
    {'title': 'Crude Oil Inventories', 'impact': 'Medium', 'time_utc': '2026-12-10T15:30:00Z'},
]}
MACRO = {'fomc': {'meetings': [{'decision': '2026-12-09T19:00:00Z'}]}}


class BigNewsTrigger(unittest.TestCase):
    def setUp(self):
        self.targets = bnt.targets(bnt.release_times(CAL, MACRO))

    def test_runs_at_50_and_95_min_after_fomc_only(self):
        self.assertNotIn(utc('2026-12-09T19:20:00'), self.targets)
        self.assertIn(utc('2026-12-09T19:50:00'), self.targets)
        self.assertIn(utc('2026-12-09T20:35:00'), self.targets)
        # CPI (red US data) gets no extra run at all
        for t in ('2026-12-10T13:50:00', '2026-12-10T14:20:00', '2026-12-10T15:05:00', '2026-12-10T15:50:00'):
            self.assertNotIn(utc(t), self.targets)
        self.assertEqual(len(self.targets), 2)

    def test_late_cron_still_fires(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-09T20:05:00')), ('now', utc('2026-12-09T19:50:00')))

    def test_early_cron_holds(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-09T19:41:00')), ('hold', utc('2026-12-09T19:50:00')))

    def test_quiet_time_does_nothing(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-10T05:00:00')), (None, None))


SPEECH_XML = """<rss><channel>
<item><title>Waller, The Economic Outlook and Monetary Policy</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/waller20261211a.htm]]></link>
<pubDate><![CDATA[Fri, 11 Dec 2026 14:00:00 GMT]]></pubDate></item>
<item><title>Bowman, Modernizing Banking Supervision</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/bowman20261211a.htm]]></link>
<pubDate><![CDATA[Fri, 11 Dec 2026 15:00:00 GMT]]></pubDate></item>
<item><title>Barr, American Inequality and the Future of AI</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/barr20261211a.htm]]></link>
<pubDate><![CDATA[Fri, 11 Dec 2026 16:00:00 GMT]]></pubDate></item>
<item><title>Warsh, Opening Remarks</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/warsh20261211a.htm]]></link>
<pubDate><![CDATA[Fri, 11 Dec 2026 17:00:00 GMT]]></pubDate></item>
<item><title>Powell, Inflation and the Path of Policy</title>
<link><![CDATA[https://www.federalreserve.gov/newsevents/speech/powell20261212a.htm]]></link>
<pubDate><![CDATA[Sat, 12 Dec 2026 15:00:00 GMT]]></pubDate></item>
</channel></rss>"""


class FakeRes:
    def __init__(self, raw):
        self.raw = raw

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self.raw.encode()


class Speeches(unittest.TestCase):
    def test_only_policy_speeches_count(self):
        got = bnt.fetch_speeches(lambda req, timeout=0: FakeRes(SPEECH_XML))
        titles = [s['title'] for s in got]
        self.assertIn('Waller, The Economic Outlook and Monetary Policy', titles)
        self.assertIn('Powell, Inflation and the Path of Policy', titles)
        self.assertNotIn('Bowman, Modernizing Banking Supervision', titles)
        self.assertNotIn('Barr, American Inequality and the Future of AI', titles)
        self.assertNotIn('Warsh, Opening Remarks', titles)
        self.assertEqual(got[-1]['speaker'], 'Waller')

    def test_feed_failure_is_quiet(self):
        def boom(req, timeout=0):
            raise OSError('down')
        self.assertEqual(bnt.fetch_speeches(boom), [])

    def test_speech_triggers_macro_50_and_95_min_later(self):
        speeches = bnt.fetch_speeches(lambda req, timeout=0: FakeRes(SPEECH_XML))
        found = bnt.targets({}, speeches)
        self.assertNotIn(utc('2026-12-11T14:20:00'), found)
        self.assertIn(utc('2026-12-11T14:50:00'), found)
        self.assertIn(utc('2026-12-11T15:35:00'), found)
        self.assertNotIn(utc('2026-12-11T15:20:00'), found)  # Bowman supervision speech
        self.assertEqual(bnt.pick_target(found, utc('2026-12-11T14:55:00')), ('now', utc('2026-12-11T14:50:00')))


class PostEvent(unittest.TestCase):
    def test_after_fomc_is_post_event_mode(self):
        # 11:46 VN 10/12 = 04:46 UTC, about 10 hours after the 02:00 VN decision.
        ctx = bnt.post_event_context(CAL, {'fomc': {'meetings': [{'decision': '2026-12-09T19:00:00Z', 'sep': True}]}}, utc('2026-12-10T04:46:00'))
        self.assertEqual(ctx['kind'], 'fomc')
        self.assertEqual(ctx['time_utc'], '2026-12-09T19:00:00Z')
        self.assertTrue(ctx['sep'])
        self.assertIn('FOMC Press Conference', ctx['titles'])
        self.assertIn('2:00 PM ET Dec 9', ctx['time_et'])
        self.assertNotIn('VN', ctx['time_et'])

    def test_cpi_gets_no_post_event(self):
        # CPI out 30 min ago and no Fed news in the window: no summary mode at all.
        self.assertIsNone(bnt.post_event_context(CAL, {}, utc('2026-12-10T14:00:00')))
        # with an older FOMC still inside the window, FOMC stays the event, never CPI
        ctx = bnt.post_event_context(CAL, {'fomc': {'meetings': [{'decision': '2026-12-10T10:00:00Z'}]}}, utc('2026-12-10T14:00:00'))
        self.assertEqual(ctx['kind'], 'fomc')
        self.assertNotIn('CPI m/m', ctx['titles'])

    def test_calendar_fed_speaker_counts_as_speech(self):
        cal = {'events': [{'title': 'Fed Chair Powell Speaks', 'impact': 'High', 'time_utc': '2026-12-11T15:00:00Z'},
                          {'title': 'Core PPI m/m', 'impact': 'High', 'time_utc': '2026-12-11T15:20:00Z'}]}
        ctx = bnt.post_event_context(cal, {}, utc('2026-12-11T15:40:00'))
        self.assertEqual(ctx['kind'], 'speech')
        self.assertEqual(ctx['titles'], ['Fed Chair Powell Speaks'])

    def test_before_release_or_long_after_is_normal_mode(self):
        self.assertIsNone(bnt.post_event_context(CAL, MACRO, utc('2026-12-09T18:00:00')))
        self.assertIsNone(bnt.post_event_context(CAL, MACRO, utc('2026-12-11T06:00:00')))

    def test_new_speech_is_post_event_mode(self):
        speeches = bnt.fetch_speeches(lambda req, timeout=0: FakeRes(SPEECH_XML))
        ctx = bnt.post_event_context({}, {}, utc('2026-12-11T14:40:00'), speeches)
        self.assertEqual(ctx['kind'], 'speech')
        self.assertEqual(ctx['speaker'], 'Waller')
        self.assertTrue(ctx['url'].endswith('waller20261211a.htm'))


class Watcher(unittest.TestCase):
    """CPI 10/12 20:30 VN (13:30 UTC): the cron */10 never ran, so a watcher started by
    red-news-alert (18:08 VN) or h79-publish must hold and dispatch at 21:20 and 22:05 VN."""

    def setUp(self):
        # The same 13:30 UTC timing, as an FOMC-type release (CPI itself no longer triggers runs).
        fed_cal = {'events': [{'title': 'FOMC Statement', 'impact': 'High', 'time_utc': '2026-12-10T13:30:00Z'}]}
        self.found = bnt.targets(bnt.release_times(fed_cal, {}))

    def test_cpi_alone_starts_no_watcher_target(self):
        cpi_only = {'events': [{'title': 'CPI m/m', 'impact': 'High', 'time_utc': '2026-12-10T13:30:00Z'}]}
        self.assertEqual(bnt.targets(bnt.release_times(cpi_only, {})), [])

    def test_dispatch_marks_run_as_post_event(self):
        calls = []
        old_api, old_already = bnt.api, bnt.already_dispatched
        bnt.api = lambda path, method='GET', body=None: calls.append((path, method, body)) or {}
        bnt.already_dispatched = lambda target: False
        try:
            bnt.dispatch_macro(utc('2026-12-10T14:20:00'))
        finally:
            bnt.api, bnt.already_dispatched = old_api, old_already
        self.assertEqual(calls[0][2]['inputs'], {'task': 'macro', 'post_event': '1'})

    def test_holds_from_red_alert_start_until_t50(self):
        start = utc('2026-12-10T11:08:00')
        action, wait = bnt.watch_step(self.found, start, start, set())
        self.assertEqual(action, 'sleep')
        self.assertEqual(wait, 600)  # wakes every 10 min (Fed speeches), never past the target
        action, wait = bnt.watch_step(self.found, utc('2026-12-10T14:15:00'), start, set())
        self.assertEqual((action, wait), ('sleep', 300))

    def test_dispatches_t50_then_t95_then_ends(self):
        start = utc('2026-12-10T11:08:00')
        handled = set()
        self.assertEqual(bnt.watch_step(self.found, utc('2026-12-10T14:20:01'), start, handled), ('dispatch', utc('2026-12-10T14:20:00')))
        handled.add(utc('2026-12-10T14:20:00'))
        self.assertEqual(bnt.watch_step(self.found, utc('2026-12-10T14:20:05'), start, handled)[0], 'sleep')
        self.assertEqual(bnt.watch_step(self.found, utc('2026-12-10T15:05:02'), start, handled), ('dispatch', utc('2026-12-10T15:05:00')))
        handled.add(utc('2026-12-10T15:05:00'))
        self.assertEqual(bnt.watch_step(self.found, utc('2026-12-10T15:05:10'), start, handled), ('done', None))

    def test_chains_a_fresh_watcher_when_budget_runs_out(self):
        start = utc('2026-12-10T09:00:00')
        # 14:20 UTC target is 20 min away but only ~10 min of the 340 min budget is left
        self.assertEqual(bnt.watch_step(self.found, utc('2026-12-10T14:00:00'), start, set(), budget_min=310), ('chain', utc('2026-12-10T14:20:00')))

    def test_far_away_or_quiet_ends_at_once(self):
        now = utc('2026-12-10T05:00:00')
        self.assertEqual(bnt.watch_step(self.found, now, now, set()), ('done', None))

    def test_kick_only_for_upcoming_target(self):
        import io, os
        from contextlib import redirect_stdout
        old = os.environ.get('DRY_RUN')
        os.environ['DRY_RUN'] = '1'
        try:
            out = io.StringIO()
            with redirect_stdout(out):
                bnt.kick(utc('2026-12-10T11:30:00'), self.found)
                bnt.kick(utc('2026-12-10T05:00:00'), self.found)
            text = out.getvalue()
            self.assertIn('would start watcher for 21:20 10/12', text)
            self.assertIn('no big-news target', text)
        finally:
            if old is None:
                os.environ.pop('DRY_RUN', None)
            else:
                os.environ['DRY_RUN'] = old

    def test_kick_skips_when_watcher_active(self):
        calls = []
        old_api = bnt.api
        bnt.api = lambda path, method='GET', body=None: calls.append((path, method)) or ({'workflow_runs': [{'status': 'in_progress'}]} if method == 'GET' else {})
        try:
            import io
            from contextlib import redirect_stdout
            with redirect_stdout(io.StringIO()):
                bnt.kick(utc('2026-12-10T11:30:00'), self.found)
            self.assertEqual([c[1] for c in calls], ['GET'])
            bnt.api = lambda path, method='GET', body=None: calls.append((path, method)) or ({'workflow_runs': [{'status': 'completed'}]} if method == 'GET' else {})
            calls.clear()
            with redirect_stdout(io.StringIO()):
                bnt.kick(utc('2026-12-10T11:30:00'), self.found)
            self.assertEqual(calls[-1], ('actions/workflows/big-news-trigger.yml/dispatches', 'POST'))
        finally:
            bnt.api = old_api


class Workflows(unittest.TestCase):
    def read(self, name):
        return (Path(__file__).resolve().parent.parent / '.github' / 'workflows' / name).read_text(encoding='utf-8')

    def test_real_jobs_start_the_watcher(self):
        for name in ('h79-publish.yml', 'red-news-alert.yml'):
            text = self.read(name)
            self.assertIn('big_news_trigger.py --kick', text)
            self.assertIn('actions: write', text)
            self.assertIn('continue-on-error: true', text)
        self.assertIn('scripts/big_news_trigger.py', self.read('red-news-alert.yml'))

    def test_watcher_job_can_hold(self):
        text = self.read('big-news-trigger.yml')
        self.assertIn('timeout-minutes: 355', text)
        self.assertGreater(355, bnt.BUDGET)


if __name__ == '__main__':
    unittest.main()

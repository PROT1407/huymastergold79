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

    def test_fomc_gets_three_runs_and_red_news_two(self):
        self.assertIn(utc('2026-12-09T19:20:00'), self.targets)
        self.assertIn(utc('2026-12-09T19:50:00'), self.targets)
        self.assertIn(utc('2026-12-09T20:35:00'), self.targets)
        self.assertIn(utc('2026-12-10T13:50:00'), self.targets)
        self.assertIn(utc('2026-12-10T14:20:00'), self.targets)
        self.assertNotIn(utc('2026-12-10T15:50:00'), self.targets)

    def test_late_cron_still_fires(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-09T19:41:00')), ('now', utc('2026-12-09T19:20:00')))

    def test_early_cron_holds(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-09T19:12:00')), ('hold', utc('2026-12-09T19:20:00')))

    def test_quiet_time_does_nothing(self):
        self.assertEqual(bnt.pick_target(self.targets, utc('2026-12-10T05:00:00')), (None, None))


if __name__ == '__main__':
    unittest.main()

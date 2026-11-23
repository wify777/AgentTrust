"""Pure-function checks for the read-only status script (no logs, no network)."""
import unittest

from scripts.main_status import eta_days, headroom_forecast


class StatusMath(unittest.TestCase):
    def test_headroom_frees_when_old_usage_expires(self):
        now = 1_000_000.0
        events = [(now - 86400 + 600, 30000), (now - 100, 120000)]   # 150k used; the 30k expires in 600 s
        used, nxt = headroom_forecast(events, now, limit=160000, need=21700, step=60)
        self.assertEqual(used, 150000)
        self.assertGreaterEqual(nxt, now + 600)           # headroom 10k now; 40k after the old chunk expires
        self.assertLess(nxt, now + 700)

    def test_no_window_within_horizon(self):
        now = 1_000_000.0
        used, nxt = headroom_forecast([(now - 10, 160000)], now, horizon_h=2, step=600)
        self.assertEqual((used, nxt), (160000, None))

    def test_immediate_when_enough_headroom(self):
        now = 1_000_000.0
        _, nxt = headroom_forecast([(now - 10, 1000)], now)
        self.assertEqual(nxt, now)

    def test_eta(self):
        self.assertEqual(eta_days(140, 70), 2.0)
        self.assertIsNone(eta_days(10, 0))


if __name__ == '__main__':
    unittest.main()

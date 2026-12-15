import unittest

from core.scheduler import compute_daily_due


class TestDailyDue(unittest.TestCase):
    def test_due_once_per_day(self):
        tz = "Europe/Berlin"
        # 2026-12-15 10:00 UTC = 11:00 Berlin
        now_ts = 1765792800  # 2026-12-15 10:00:00 UTC
        job = {"id": 1, "daily_time": "09:00", "timezone": tz, "last_run": None}
        due = compute_daily_due([job], now_ts, tz)
        self.assertEqual([j["id"] for j in due], [1])

    def test_not_due_before_time(self):
        tz = "Europe/Berlin"
        now_ts = 1765792800  # 11:00 Berlin
        job = {"id": 1, "daily_time": "23:00", "timezone": tz, "last_run": None}
        self.assertEqual(compute_daily_due([job], now_ts, tz), [])

    def test_not_due_if_already_run_today(self):
        tz = "Europe/Berlin"
        now_ts = 1765792800  # 11:00 Berlin
        job = {"id": 1, "daily_time": "09:00", "timezone": tz, "last_run": now_ts - 3600}
        self.assertEqual(compute_daily_due([job], now_ts, tz), [])

    def test_invalid_time_skipped(self):
        job = {"id": 1, "daily_time": "kaputt", "timezone": "Europe/Berlin", "last_run": None}
        self.assertEqual(compute_daily_due([job], 1765792800, "Europe/Berlin"), [])


if __name__ == "__main__":
    unittest.main()

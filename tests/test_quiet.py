import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from modules.nightmode.quiet import is_quiet, is_quiet_hours


class TestQuietWindow(unittest.TestCase):
    def test_overnight_window(self):
        tz = ZoneInfo("Europe/Berlin")
        self.assertTrue(is_quiet("22:00", "07:00", datetime(2026, 12, 15, 23, 0, tzinfo=tz)))
        self.assertTrue(is_quiet("22:00", "07:00", datetime(2026, 12, 15, 3, 0, tzinfo=tz)))
        self.assertFalse(is_quiet("22:00", "07:00", datetime(2026, 12, 15, 12, 0, tzinfo=tz)))

    def test_same_day_window(self):
        tz = ZoneInfo("Europe/Berlin")
        self.assertTrue(is_quiet("12:00", "14:00", datetime(2026, 12, 15, 13, 0, tzinfo=tz)))
        self.assertFalse(is_quiet("12:00", "14:00", datetime(2026, 12, 15, 15, 0, tzinfo=tz)))


class _FakeCtx:
    def __init__(self, cfg):
        self._cfg = cfg
        self.timezone = "Europe/Berlin"

    def module_config(self, name):
        return self._cfg


class TestQuietHoursConfig(unittest.TestCase):
    def test_disabled_means_never_quiet(self):
        ctx = _FakeCtx({"enabled": False, "quiet_start": "00:00", "quiet_end": "23:59"})
        self.assertFalse(is_quiet_hours(ctx))

    def test_enabled_config_respected(self):
        ctx = _FakeCtx({"enabled": True, "quiet_start": "00:00", "quiet_end": "23:59"})
        self.assertTrue(is_quiet_hours(ctx))


if __name__ == "__main__":
    unittest.main()

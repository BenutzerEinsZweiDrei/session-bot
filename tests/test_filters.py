import time
import unittest

from modules.automod.filters import FloodTracker, RepeatTracker, match_keyword, match_regex


class TestKeyword(unittest.TestCase):
    def test_match_case_insensitive(self):
        self.assertEqual(match_keyword("Kaufe SPAM jetzt", ["spam"]), "spam")

    def test_no_match(self):
        self.assertIsNone(match_keyword("hallo welt", ["spam"]))

    def test_regex(self):
        self.assertEqual(match_regex("ruf 0171-123456 an", [r"\d{4}-\d+"]), r"\d{4}-\d+")
        self.assertIsNone(match_regex("nichts", [r"\d{4}-\d+"]))

    def test_invalid_regex_ignored(self):
        self.assertIsNone(match_regex("abc", ["(["]))


class TestFlood(unittest.TestCase):
    def test_flood_triggers_after_limit(self):
        tracker = FloodTracker(max_messages=2, window_seconds=60)
        now = time.time()
        self.assertFalse(tracker.check("a", now))
        self.assertFalse(tracker.check("a", now + 1))
        self.assertTrue(tracker.check("a", now + 2))

    def test_window_expires(self):
        tracker = FloodTracker(max_messages=1, window_seconds=10)
        now = time.time()
        self.assertFalse(tracker.check("a", now))
        self.assertFalse(tracker.check("a", now + 11))


class TestRepeat(unittest.TestCase):
    def test_repeated_message_detected(self):
        tracker = RepeatTracker(max_repeats=2, window_seconds=60)
        now = time.time()
        self.assertFalse(tracker.check("a", "hi", now))
        self.assertFalse(tracker.check("a", "Hi", now + 1))  # normalisiert
        self.assertTrue(tracker.check("a", "HI", now + 2))

    def test_different_messages_not_counted(self):
        tracker = RepeatTracker(max_repeats=1, window_seconds=60)
        now = time.time()
        self.assertFalse(tracker.check("a", "eins", now))
        self.assertFalse(tracker.check("a", "zwei", now + 1))


if __name__ == "__main__":
    unittest.main()

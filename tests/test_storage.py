import tempfile
import unittest
from pathlib import Path

from core.storage import Storage


class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp.name) / "test.db")

    def tearDown(self):
        self.storage.close()
        self.tmp.cleanup()

    def test_record_and_dedup(self):
        msg = {"hash": "abc", "namespace": 0, "from": "05abc", "timestamp": 1, "type": "data", "body": "hi"}
        self.assertFalse(self.storage.is_duplicate("abc"))
        self.storage.record_message(msg)
        self.storage.record_message(msg)  # INSERT OR IGNORE
        self.assertTrue(self.storage.is_duplicate("abc"))

    def test_users_welcome_flow(self):
        self.assertFalse(self.storage.is_known_user("05x"))
        self.storage.mark_user_seen("05x", welcomed=True)
        self.assertTrue(self.storage.is_known_user("05x"))

    def test_module_overrides(self):
        self.assertIsNone(self.storage.get_module_override("automod"))
        self.storage.set_module_override("automod", False)
        self.assertFalse(self.storage.get_module_override("automod"))
        self.storage.set_module_override("automod", True)
        self.assertTrue(self.storage.get_module_override("automod"))

    def test_scheduled_once_flow(self):
        job_id = self.storage.add_scheduled("05target", "hi", run_at=1000)
        due = self.storage.due_scheduled(1001)
        self.assertEqual([j["id"] for j in due], [job_id])
        self.storage.mark_scheduled_run(job_id, 1001)
        self.assertEqual(self.storage.due_scheduled(1002), [])
        jobs = self.storage.list_scheduled()
        self.assertEqual(jobs[0]["enabled"], 0)

    def test_scheduled_interval_flow(self):
        job_id = self.storage.add_scheduled("05target", "hi", interval_seconds=60)
        due = self.storage.due_scheduled(int(__import__("time").time()) + 1)
        self.assertIn(job_id, [j["id"] for j in due])
        self.storage.mark_scheduled_run(job_id, 5000)
        self.assertEqual(self.storage.due_scheduled(5000 + 30), [])
        self.assertEqual([j["id"] for j in self.storage.due_scheduled(5000 + 61)], [job_id])

    def test_remove_scheduled(self):
        job_id = self.storage.add_scheduled("05t", "x", run_at=1)
        self.assertTrue(self.storage.remove_scheduled(job_id))
        self.assertFalse(self.storage.remove_scheduled(job_id))


if __name__ == "__main__":
    unittest.main()

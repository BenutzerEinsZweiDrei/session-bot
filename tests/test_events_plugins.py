import tempfile
import unittest
from pathlib import Path

from core.events import EventBus, normalize_message
from core.storage import Storage


class TestNormalize(unittest.TestCase):
    def test_normalize_data_message(self):
        raw = {
            "hash": "h1",
            "namespace": 0,
            "timestamp": 123,
            "from": "05abc",
            "type": "data",
            "body": "hi",
            "attachments": [],
            "syncTarget": None,
        }
        msg = normalize_message(raw)
        self.assertEqual(msg["type"], "data")
        self.assertEqual(msg["body"], "hi")
        self.assertEqual(msg["sync_target"], None)

    def test_unknown_type_mapped(self):
        msg = normalize_message({"type": "weird"})
        self.assertEqual(msg["type"], "unknown")


class TestEventBus(unittest.TestCase):
    def test_dispatch_and_wildcard(self):
        bus = EventBus()
        seen = []
        bus.on("data", lambda m: seen.append(("data", m["body"])))
        bus.on("*", lambda m: seen.append(("*", m["body"])))
        bus.emit("data", {"body": "hallo"})
        self.assertEqual(seen, [("data", "hallo"), ("*", "hallo")])


class TestAutoreplyPlugin(unittest.TestCase):
    def test_reply_on_keyword(self):
        with tempfile.TemporaryDirectory() as tmp:
            storage = Storage(Path(tmp) / "t.db")
            sent = []

            class FakeCtx:
                pass

            from modules.autoreply.plugin import Plugin

            ctx = FakeCtx()
            ctx.storage = storage
            ctx.timezone = "Europe/Berlin"
            ctx.logger = __import__("logging").getLogger("test")
            ctx.module_config = lambda name: {
                "enabled": True,
                "rules": [{"match": "keyword", "pattern": "hallo", "reply": "hi!"}],
            }
            ctx.send = lambda to, text: sent.append((to, text)) or True

            plugin = Plugin(ctx)
            plugin.handle({"type": "data", "from": "05x", "body": "hallo bot"})
            self.assertEqual(sent, [("05x", "hi!")])

            storage.close()


if __name__ == "__main__":
    unittest.main()

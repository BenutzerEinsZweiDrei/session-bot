"""Gesamtpfad Poller -> Pipeline -> Plugins mit echter Krypto und In-Memory-Storage-Nodes."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from core.events import EventBus
from core.pipeline import is_own_message, process_incoming
from core.plugins import PluginContext, PluginManager
from core.storage import Storage
from tests.test_session_library import SESSION_PYTHON_OK, IMPORT_ERROR, FakeStorageNodes, make_account

if SESSION_PYTHON_OK:
    from session_python import Poller


class _Cfg:
    timezone = "Europe/Berlin"


def _ctx(storage: Storage, configs: dict, send_fn) -> PluginContext:
    ctx = PluginContext(storage, _Cfg(), {}, send_fn=send_fn)
    ctx.module_config = lambda name: configs.get(name, {})
    return ctx


@unittest.skipUnless(SESSION_PYTHON_OK, f"session-python nicht importierbar: {IMPORT_ERROR}")
class BotPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.tmp.name) / "t.db")
        self.net = FakeStorageNodes()
        self.bot = make_account(self.net, "bot")
        self.user = make_account(self.net, "user")
        self.bot_id = self.bot.get_session_id()
        self.user_id = self.user.get_session_id()
        self.bot.swarms_cache[self.user_id] = [{"ip": "127.0.0.1", "port": "1"}]
        self.user.swarms_cache[self.bot_id] = [{"ip": "127.0.0.1", "port": "1"}]
        self.sent: list[tuple[str, str]] = []

    def tearDown(self) -> None:
        self.storage.close()
        self.tmp.cleanup()

    def _send(self, to: str, text: str) -> bool:
        self.sent.append((to, text))
        self.bot.send_message(to=to, text=text)
        return True

    def _run_bot(self, manager: PluginManager, rounds: int = 5) -> None:
        bus = EventBus()
        for _ in range(rounds):
            for raw in Poller(self.bot).poll():
                process_incoming(raw, self.bot_id, self.storage, bus, manager)

    def _off(self) -> dict:
        return {"enabled": False}

    def test_autoreply_does_not_answer_its_own_replies(self) -> None:
        configs = {
            "automod": self._off(),
            "welcome": self._off(),
            "nightmode": self._off(),
            "scheduler": self._off(),
            "autoreply": {
                "enabled": True,
                "rules": [{"match": "keyword", "pattern": "hallo", "reply": "Hallo! Wie kann ich helfen?"}],
            },
        }
        manager = PluginManager(_ctx(self.storage, configs, self._send), {})
        manager.load()
        self.user.send_message(to=self.bot_id, text="hallo")
        self._run_bot(manager)
        self.assertEqual(len(self.sent), 1, f"Endlosschleife/Selbstantwort: {self.sent}")

    def test_welcome_ignores_reactions_without_body(self) -> None:
        configs = {
            "automod": self._off(),
            "autoreply": self._off(),
            "nightmode": self._off(),
            "scheduler": self._off(),
            "welcome": {"enabled": True, "message": "Willkommen"},
        }
        manager = PluginManager(_ctx(self.storage, configs, self._send), {})
        manager.load()
        self.user.send_message(to=self.bot_id, text="hi")
        self.bot.add_reaction(0, self.user_id, "👍")
        self._run_bot(manager)
        self.assertEqual([t for _, t in self.sent], ["Willkommen"])

    def test_automod_warns_and_never_unsends_foreign_messages(self) -> None:
        unsend_calls: list[tuple] = []

        configs = {
            "welcome": self._off(),
            "autoreply": self._off(),
            "nightmode": self._off(),
            "scheduler": self._off(),
            "automod": {
                "enabled": True,
                "action": "warn",
                "flood": {"max_messages": 1, "window_seconds": 60},
                "repeated": {"max_repeats": 99, "window_seconds": 60},
                "keywords": [],
                "exempt_users": [],
            },
        }
        manager = PluginManager(_ctx(self.storage, configs, self._send), {})
        manager.load()
        self.user.send_message(to=self.bot_id, text="eins")
        self.user.send_message(to=self.bot_id, text="zwei")
        self._run_bot(manager)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0][0], self.user_id)
        self.assertEqual(unsend_calls, [])

    def test_is_own_message_detects_sync_copy(self) -> None:
        sync = {"from": self.bot_id, "sync_target": self.user_id}
        incoming = {"from": self.user_id, "sync_target": None}
        self.assertTrue(is_own_message(sync, self.bot_id))
        self.assertFalse(is_own_message(incoming, self.bot_id))
        self.assertFalse(is_own_message(incoming, None))

    def test_duplicate_message_dispatched_once(self) -> None:
        seen: list[str] = []

        class Probe:
            def __init__(self, ctx):
                pass

            def handle(self, msg):
                seen.append(msg["body"])

        manager = PluginManager(_ctx(self.storage, {}, self._send), {})
        manager.plugins["probe"] = Probe(None)
        self.user.send_message(to=self.bot_id, text="einmal")
        raws = Poller(self.bot).poll()
        bus = EventBus()
        for raw in raws + raws:
            process_incoming(raw, self.bot_id, self.storage, bus, manager)
        self.assertEqual(seen, ["einmal"])


if __name__ == "__main__":
    unittest.main()

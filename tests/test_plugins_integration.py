"""Integration tests: repo plugins wired through the new framework."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from core.framework import Event, PluginManager
from core.framework.permissions import PermissionManager
from core.storage import Storage

REPO = Path(__file__).resolve().parent.parent
AUTHOR = "05" + "cd" * 32
CONVO = "05" + "ab" * 32


def msg_event(body, outgoing=False, author=AUTHOR, conversation=CONVO, event_type="message_received"):
    payload = {
        "id": f"id-{body}-{outgoing}",
        "conversation_id": conversation,
        "author": author,
        "outgoing": outgoing,
        "sent_at": 1_700_000_000_000,
        "received_at": 1_700_000_000_001,
        "kind": "visible",
        "body": body,
        "status": None,
        "expires_at": None,
    }
    return Event(event_type, {"message": payload, "conversation_id": conversation})


class FakeSession:
    def __init__(self):
        self.sent = []

    async def send_message(self, conversation_id, text):
        self.sent.append((conversation_id, text))
        return {"id": f"out-{len(self.sent)}", "conversation_id": conversation_id, "body": text}

    async def get_status(self):
        return SimpleNamespace(net_status="online", connected=True, session_id=AUTHOR)


class IntegrationTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.storage = Storage(self.tmp / "test.db")
        self.session = FakeSession()
        (self.tmp / "plugins.yml").write_text("plugins: {}\n", encoding="utf-8")

    def tearDown(self):
        self.storage.close()
        self._tmp.cleanup()

    def make_manager(self, permissions=None, config_yml="plugins: {}\n") -> PluginManager:
        (self.tmp / "plugins.yml").write_text(config_yml, encoding="utf-8")
        return PluginManager(
            self.storage,
            session=self.session,
            permissions=permissions,
            plugins_dir=REPO / "plugins",
            config_path=self.tmp / "plugins.yml",
        )


class TestRepoPluginsLoad(IntegrationTestBase):
    def test_all_repo_plugins_load_without_errors(self):
        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            errors = {r.name: r.last_error for r in mgr.records.values() if r.state == "error"}
            self.assertEqual(errors, {})
            await mgr.start_all()
            await mgr.stop_all()
        asyncio.run(run())


class TestLegacyAutoreply(IntegrationTestBase):
    def test_autoreply_answers_incoming_message(self):
        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            await mgr.start_all()
            await mgr.bus.emit(msg_event("hallo bot"))
            await asyncio.sleep(0.1)
            self.assertTrue(any(AUTHOR == cid and "Hello" in text for cid, text in self.session.sent), f"sent={self.session.sent}")
            await mgr.stop_all()
        asyncio.run(run())

    def test_own_messages_do_not_trigger_reply(self):
        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            await mgr.start_all()
            # outgoing messages are delivered as message_sent, never as message_received
            await mgr.bus.emit(msg_event("hallo", outgoing=True, event_type="message_sent"))
            await asyncio.sleep(0.1)
            self.assertEqual(self.session.sent, [])
            await mgr.stop_all()
        asyncio.run(run())


class TestCommandsPlugin(IntegrationTestBase):
    def test_ping_and_help(self):
        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            await mgr.start_all()
            await mgr.bus.emit(msg_event("!ping"))
            await asyncio.sleep(0.1)
            self.assertTrue(any(text == "pong" for _, text in self.session.sent))
            await mgr.stop_all()
        asyncio.run(run())

    def test_status_requires_admin(self):
        async def run():
            mgr = self.make_manager()  # no admin configured -> everyone is 'user'
            await mgr.load_all()
            await mgr.start_all()
            await mgr.bus.emit(msg_event("!status"))
            await asyncio.sleep(0.1)
            self.assertTrue(any("admin" in text for _, text in self.session.sent))
            await mgr.stop_all()
        asyncio.run(run())

    def test_status_allowed_for_admin(self):
        async def run():
            perms = PermissionManager(roles={"admin": [AUTHOR]})
            mgr = self.make_manager(permissions=perms)
            await mgr.load_all()
            await mgr.start_all()
            await mgr.bus.emit(msg_event("!status"))
            await asyncio.sleep(0.1)
            self.assertTrue(any("net_status=online" in text for _, text in self.session.sent))
            await mgr.stop_all()
        asyncio.run(run())


class TestStatisticsPlugin(IntegrationTestBase):
    def test_counts_and_persists_on_stop(self):
        async def run():
            mgr = self.make_manager(config_yml="plugins:\n  statistics:\n    enabled: true\n")
            await mgr.load_all()
            self.assertTrue(mgr.get("statistics").enabled)
            await mgr.start_all()
            await mgr.bus.emit(msg_event("eins"))
            await mgr.bus.emit(msg_event("zwei"))
            await mgr.stop_all()
            self.assertEqual(self.storage.get_meta("stats:received"), "2")

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()

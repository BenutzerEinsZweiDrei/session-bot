"""Offline tests for the plugin framework (no Session network access)."""
import asyncio
import tempfile
import unittest
from pathlib import Path

from core.framework import EventBus, Event, PluginManager
from core.framework.permissions import PermissionManager
from core.storage import Storage

REPO = Path(__file__).resolve().parent.parent


def make_storage(tmp: str) -> Storage:
    return Storage(Path(tmp) / "test.db")


def msg_event(body="hallo", author="05" + "cd" * 32, conversation="05" + "ab" * 32,
               event_id=None, outgoing=False):
    payload = {
        "id": event_id or f"msg-{body}-{author}",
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
    return Event("message_received", {"message": payload, "conversation_id": conversation})


def write_plugin(root: Path, name: str, code: str, config: str | None = None) -> None:
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "__init__.py").write_text("", encoding="utf-8")
    (d / "plugin.py").write_text(code, encoding="utf-8")
    if config is not None:
        (d / "config.yml").write_text(config, encoding="utf-8")


SIMPLE_PLUGIN = """
from core.framework import BasePlugin

class Plugin(BasePlugin):
    name = "{name}"
    description = "test plugin"
    default_config = {{"greeting": "hi"}}
    def __init__(self):
        super().__init__()
        self.events = []
        self.started = False
        self.stopped = False
    async def setup(self, context):
        super().setup(context)
        self.context.subscribe("message_received", self._on_msg)
    async def start(self):
        self.started = True
    async def stop(self):
        self.stopped = True
    async def _on_msg(self, event):
        self.events.append(event.body)
"""


class ManagerTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.plugins_dir = self.tmp / "plugins"
        self.plugins_dir.mkdir()
        self.storage = make_storage(self.tmp)

    def tearDown(self):
        self.storage.close()
        self._tmp.cleanup()

    def make_manager(self) -> PluginManager:
        return PluginManager(self.storage, plugins_dir=self.plugins_dir, config_path=self.tmp / "plugins.yml")

    def test_discovery_and_enable_disable(self):
        write_plugin(self.plugins_dir, "alpha", SIMPLE_PLUGIN.format(name="alpha"))
        write_plugin(self.plugins_dir, "beta", SIMPLE_PLUGIN.format(name="beta"))

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            self.assertEqual(sorted(mgr.discover()), ["alpha", "beta"])
            self.assertTrue(all(r.state == "loaded" for r in mgr.records.values()))
            self.assertTrue(await mgr.disable("alpha"))
            self.assertEqual(mgr.get("alpha").state, "disabled")
            # second manager must see the persisted override
            mgr2 = self.make_manager()
            await mgr2.load_all()
            self.assertFalse(mgr2.get("alpha").enabled)
            self.assertTrue(await mgr2.enable("alpha"))
            self.assertTrue(mgr2.get("alpha").enabled)

        asyncio.run(run())

    def test_error_isolation_between_plugins(self):
        write_plugin(self.plugins_dir, "bad", """
from core.framework import BasePlugin
class Plugin(BasePlugin):
    name = "bad"
    async def handle_event(self, event):
        raise RuntimeError("boom")
""")
        write_plugin(self.plugins_dir, "good", SIMPLE_PLUGIN.format(name="good"))

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            await mgr.start_all()
            event = msg_event()
            await mgr.bus.emit(event)
            good = mgr.get("good").plugin
            self.assertEqual(good.events, ["hallo"])
            self.assertIn("boom", mgr.get("bad").last_error)
            await mgr.stop_all()

        asyncio.run(run())

    def test_multiple_plugins_receive_same_event(self):
        write_plugin(self.plugins_dir, "one", SIMPLE_PLUGIN.format(name="one"))
        write_plugin(self.plugins_dir, "two", SIMPLE_PLUGIN.format(name="two"))

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            await mgr.start_all()
            count = await mgr.bus.emit(msg_event(body="x"))
            self.assertGreaterEqual(count, 2)
            self.assertEqual(mgr.get("one").plugin.events, ["x"])
            self.assertEqual(mgr.get("two").plugin.events, ["x"])
            await mgr.stop_all()

        asyncio.run(run())

    def test_error_plugin_is_marked_and_others_load(self):
        write_plugin(self.plugins_dir, "broken", "def not_a_plugin():\n    pass\n")
        write_plugin(self.plugins_dir, "fine", SIMPLE_PLUGIN.format(name="fine"))

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            self.assertEqual(mgr.get("broken").state, "error")
            self.assertIsNotNone(mgr.get("broken").last_error)
            self.assertEqual(mgr.get("fine").state, "loaded")

        asyncio.run(run())

    def test_config_validation_and_defaults(self):
        write_plugin(self.plugins_dir, "cfg", """
from core.framework import BasePlugin
class Plugin(BasePlugin):
    name = "cfg"
    default_config = {"n": 3}
    def validate_config(self, config):
        if not isinstance(config.get("n"), int) or config["n"] < 0:
            raise ValueError("n must be a non-negative integer")
        return config
""", config="n: -1\n")
        write_plugin(self.plugins_dir, "cfg_ok", """
from core.framework import BasePlugin
class Plugin(BasePlugin):
    name = "cfg_ok"
    default_config = {"n": 7}
    def validate_config(self, config):
        return config
""")

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            self.assertEqual(mgr.get("cfg").state, "error")
            self.assertIn("non-negative integer", mgr.get("cfg").last_error)
            self.assertEqual(mgr.get("cfg_ok").config, {"n": 7})

        asyncio.run(run())

    def test_invalid_enabled_value_only_affects_that_plugin(self):
        write_plugin(self.plugins_dir, "alpha", SIMPLE_PLUGIN.format(name="alpha"))
        write_plugin(self.plugins_dir, "beta", SIMPLE_PLUGIN.format(name="beta"))
        (self.tmp / "plugins.yml").write_text(
            "plugins:\n  alpha:\n    enabled: 'yes'\n  beta:\n    enabled: true\n", encoding="utf-8")

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            self.assertEqual(mgr.get("alpha").state, "error")
            self.assertIn("'enabled' must be true or false", mgr.get("alpha").last_error)
            self.assertEqual(mgr.get("beta").state, "loaded")

        asyncio.run(run())

    def test_broken_plugins_yml_syntax_is_reported(self):
        (self.tmp / "plugins.yml").write_text("plugins: [unclosed\n", encoding="utf-8")
        from core.framework.config import PluginConfigError, load_plugins_config
        with self.assertRaises(PluginConfigError):
            load_plugins_config(self.tmp / "plugins.yml")

    def test_reload_picks_up_config_change(self):
        write_plugin(self.plugins_dir, "cfg", SIMPLE_PLUGIN.format(name="cfg"), config="greeting: hello\n")

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            self.assertEqual(mgr.get("cfg").config["greeting"], "hello")
            (self.plugins_dir / "cfg" / "config.yml").write_text("greeting: hallo\n", encoding="utf-8")
            await mgr.reload_plugin("cfg")
            self.assertEqual(mgr.get("cfg").config["greeting"], "hallo")

        asyncio.run(run())

    def test_shutdown_calls_stop_on_all(self):
        write_plugin(self.plugins_dir, "one", SIMPLE_PLUGIN.format(name="one"))

        async def run():
            mgr = self.make_manager()
            await mgr.load_all()
            lifecycle = []
            mgr.bus.subscribe("plugin_started", lambda e: lifecycle.append(("start", e.data["name"])), owner="test")
            mgr.bus.subscribe("plugin_stopped", lambda e: lifecycle.append(("stop", e.data["name"])), owner="test")
            await mgr.start_all()
            await mgr.stop_all()
            self.assertTrue(mgr.get("one").plugin.stopped)
            self.assertIn(("start", "one"), lifecycle)
            self.assertIn(("stop", "one"), lifecycle)

        asyncio.run(run())

    def test_duplicate_event_not_dispatched_twice(self):
        async def run():
            bus = EventBus()
            hits = []

            def handler(event):
                hits.append(event.id)

            bus.subscribe("message_received", handler, owner="t")
            ev = msg_event()
            await bus.emit(ev)
            await bus.emit(ev)
            self.assertEqual(hits, [ev.id])

        asyncio.run(run())

    def test_handler_exception_does_not_stop_others(self):
        async def run():
            bus = EventBus()
            hits = []

            def bad(event):
                raise RuntimeError("boom")

            bus.subscribe("message_received", bad, owner="bad")
            bus.subscribe("message_received", lambda e: hits.append(e.id), owner="good")
            await bus.emit(msg_event())
            self.assertEqual(len(hits), 1)

        asyncio.run(run())


class PermissionTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "permissions.yml"

    def tearDown(self):
        self._tmp.cleanup()

    def test_roles_and_blocked_override(self):
        owner = "05" + "11" * 32
        admin = "05" + "22" * 32
        blocked = "05" + "33" * 32
        self.path.write_text(f'owner: ["{owner}"]\nadmin: ["{admin}"]\nblocked: ["{blocked}"]\n', encoding="utf-8")
        pm = PermissionManager(path=self.path)
        self.assertEqual(pm.role(owner), "owner")
        self.assertEqual(pm.role(admin), "admin")
        self.assertEqual(pm.role("05" + "99" * 32), "user")
        self.assertFalse(pm.has(admin, "owner"))
        self.assertTrue(pm.has(admin, "trusted"))
        self.assertTrue(pm.has(owner, "admin"))
        # blocked wins even over owner/admin
        self.path.write_text(f'owner: ["{blocked}"]\nblocked: ["{blocked}"]\n', encoding="utf-8")
        pm.reload()
        self.assertEqual(pm.role(blocked), "blocked")
        self.assertFalse(pm.has(blocked, "user"))

    def test_missing_file_means_everyone_user(self):
        pm = PermissionManager(path=self.path.with_name("does-not-exist.yml"))
        self.assertEqual(pm.role("05" + "00" * 32), "user")

    def test_invalid_yaml_keeps_safe_default(self):
        self.path.write_text("owner: [unclosed\n", encoding="utf-8")
        pm = PermissionManager(path=self.path)
        self.assertEqual(pm.role("05" + "11" * 32), "user")


class PermissionsErrorTests(unittest.TestCase):
    def test_require_raises(self):
        pm = PermissionManager(roles={"trusted": ["05" + "aa" * 32]})
        with self.assertRaises(Exception):
            pm.require("05" + "bb" * 32, "trusted")


if __name__ == "__main__":
    unittest.main()

"""Adapter that runs the existing synchronous modules in modules/ as
framework plugins, without duplicating their logic.

Legacy modules (automod, welcome, autoreply, nightmode, scheduler) are built
against the old `core.plugins.PluginContext` (sync, with a `send` callable).
The adapter builds that legacy context inside a new-style plugin, bridges
sync -> async via asyncio and maps framework events to legacy message dicts.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Optional

from core.config import load_yaml
from core.framework.base import BasePlugin
from core.framework.events import EVENT_MESSAGE_RECEIVED, Event
from core.plugins import PluginContext as LegacyContext


def _legacy_message(event: Event) -> Optional[dict[str, Any]]:
    msg = event.message
    if not msg:
        return None
    return {
        "type": "data",
        "hash": msg.get("id") or f"{msg.get('author')}:{msg.get('sent_at')}",
        "namespace": 0,
        "timestamp": msg.get("sent_at") or 0,
        "from": msg.get("author"),
        "body": msg.get("body") or "",
        "attachments": [],
        "sync_target": None,
    }


class LegacyPlugin(BasePlugin):
    """Wraps a legacy `plugins-style` module (class `Plugin`) as a new-style plugin."""

    legacy_module: str = ""      # import path, e.g. "modules.autoreply.plugin"
    tick_interval: float = 5.0    # seconds between tick() calls (scheduler)

    def __init__(self) -> None:
        super().__init__()
        self._legacy = None
        self._tick_task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    # -- new-style lifecycle --------------------------------------------------
    def setup(self, context):
        self.context = context
        self._loop = None  # captured on first async start
        legacy = self._build_legacy()
        self._legacy = legacy

    async def start(self):
        self._loop = asyncio.get_running_loop()
        start = getattr(self._legacy, "on_start", None)
        if callable(start):
            await asyncio.to_thread(start)
        if getattr(self._legacy, "tick", None) is not None:
            self._tick_task = asyncio.create_task(self._tick_loop(self.tick_interval))

    async def stop(self):
        if self._tick_task:
            self._tick_task.cancel()
            try:
                await self._tick_task
            except (asyncio.CancelledError, Exception):
                pass
            self._tick_task = None
        stop = getattr(self._legacy, "on_stop", None)
        if callable(stop):
            try:
                await asyncio.to_thread(stop)
            except Exception:
                self.context.logger.exception("legacy on_stop failed in %s", self.name)

    async def handle_event(self, event: Event) -> None:
        # Own messages are delivered as message_sent events; legacy modules only
        # understand incoming messages (the old pipeline filtered own messages).
        if event.type != EVENT_MESSAGE_RECEIVED:
            return
        legacy_msg = _legacy_message(event)
        if legacy_msg is None:
            return
        handle = getattr(self._legacy, "handle", None)
        if callable(handle):
            await asyncio.to_thread(handle, legacy_msg)

    async def _tick_loop(self, interval: float) -> None:
        while True:
            await asyncio.sleep(interval)
            try:
                await asyncio.to_thread(self._legacy.tick)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.context.logger.exception("legacy tick failed in %s", self.name)

    # -- legacy bridge -------------------------------------------------------
    def _build_legacy(self):
        import importlib

        module = importlib.import_module(self.legacy_module)
        legacy_cls = module.Plugin

        send_fn = self._make_send_fn()
        legacy_ctx = LegacyContext(
            storage=self.context.storage,
            bot_config=self._load_bot_config(),
            groups=self._load_groups(),
            send_fn=send_fn,
        )
        legacy_ctx.logger = logging.getLogger(f"sessionbot.legacy.{self.name}")
        return legacy_cls(legacy_ctx)

    def _make_send_fn(self):
        def send(to: str, text: str) -> bool:
            session = self.context.session
            if session is None:
                self.context.logger.warning("no session; cannot send to %s", to)
                return False
            coro = session.send_message(to, text)
            loop = self._loop
            try:
                if loop is not None and loop.is_running():
                    future = asyncio.run_coroutine_threadsafe(coro, loop)
                    future.result(timeout=30)
                    return True
                return bool(asyncio.run(coro))
            except Exception:
                self.context.logger.exception("legacy send to %s failed", to)
                return False

        return send

    @staticmethod
    def _load_bot_config():
        from core.config import load_bot_config

        return load_bot_config()

    @staticmethod
    def _load_groups() -> dict:
        raw = load_yaml("groups.yml")
        groups = raw.get("groups", {}) if isinstance(raw, dict) else {}
        return groups or {}


def legacy_plugin(module: str, *, name: Optional[str] = None, description: str = "",
                  tick_interval: float = 5.0, priority: int = 100):
    """Build a plugin class wrapping a legacy module. Usage in plugins/<name>/plugin.py:

        from core.framework.legacy import legacy_plugin
        Plugin = legacy_plugin('modules.autoreply.plugin', description='...')
    """

    attrs = {
        "legacy_module": module,
        "tick_interval": tick_interval,
        "description": description,
        "priority": priority,
    }
    if name:
        attrs["name"] = name
    return type("LegacyPlugin_" + module.replace(".", "_"), (LegacyPlugin,), attrs)

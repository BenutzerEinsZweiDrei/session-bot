"""Counts received/sent messages; persists totals in the shared SQLite meta table."""
from core.framework import BasePlugin, Event
import asyncio

DEFAULTS = {"flush_seconds": 300}


class Plugin(BasePlugin):
    name = "statistics"
    description = "Counts messages and stores totals in the bot database"
    version = "1.0.0"
    default_enabled = False
    default_config = DEFAULTS

    def validate_config(self, config):
        try:
            flush = int(config.get("flush_seconds", DEFAULTS["flush_seconds"]))
        except (TypeError, ValueError):
            raise ValueError("'flush_seconds' must be an integer") from None
        if flush < 5:
            raise ValueError("'flush_seconds' must be >= 5")
        return {"flush_seconds": flush}

    async def setup(self, context):
        super().setup(context)
        self._received = 0
        self._sent = 0
        self._task = None

    async def start(self):
        self._task = asyncio.create_task(self._flush_loop())

    async def stop(self):
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._flush()

    async def handle_event(self, event: Event) -> None:
        if event.type == "message_received":
            self._received += 1
        elif event.type == "message_sent":
            self._sent += 1

    async def _flush_loop(self):
        while True:
            await asyncio.sleep(self.context.config["flush_seconds"])
            self._flush()

    def _flush(self):
        storage = self.context.storage
        for key, value in (("stats:received", self._received), ("stats:sent", self._sent)):
            try:
                current = int(storage.get_meta(key) or 0)
                storage.set_meta(key, str(current + value))
            except Exception:
                self.context.logger.exception("failed to persist %s", key)
        self._received = 0
        self._sent = 0

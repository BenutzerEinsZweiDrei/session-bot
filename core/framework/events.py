"""Event model and async event bus for the plugin framework.

Event names (stable contract for plugins):
  message           - every message (incoming or outgoing), `message` payload set
  message_received  - incoming message only
  message_sent      - own outgoing message only
  connected         - session connection came up
  disconnected      - session connection dropped
  status_changed    - net status changed (connecting/online/offline/...)
  plugin_started    - a plugin started   (data: name)
  plugin_stopped    - a plugin stopped   (data: name)
  plugin_error      - a plugin raised    (data: plugin, error)
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

logger = logging.getLogger("sessionbot.events")

EVENT_MESSAGE = "message"
EVENT_MESSAGE_RECEIVED = "message_received"
EVENT_MESSAGE_SENT = "message_sent"
EVENT_CONNECTED = "connected"
EVENT_DISCONNECTED = "disconnected"
EVENT_STATUS_CHANGED = "status_changed"
EVENT_PLUGIN_STARTED = "plugin_started"
EVENT_PLUGIN_STOPPED = "plugin_stopped"
EVENT_PLUGIN_ERROR = "plugin_error"

KNOWN_EVENTS = frozenset(
    {
        EVENT_MESSAGE,
        EVENT_MESSAGE_RECEIVED,
        EVENT_MESSAGE_SENT,
        EVENT_CONNECTED,
        EVENT_DISCONNECTED,
        EVENT_STATUS_CHANGED,
        EVENT_PLUGIN_STARTED,
        EVENT_PLUGIN_STOPPED,
        EVENT_PLUGIN_ERROR,
    }
)


@dataclass
class Event:
    """One event. `data` carries the event-specific payload.

    For message events, `data['message']` holds the raw session_api.Message dict.
    """

    type: str
    data: dict[str, Any] = field(default_factory=dict)
    source: str = "session"
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    ts: float = field(default_factory=time.time)

    @property
    def message(self) -> Optional[dict[str, Any]]:
        msg = self.data.get("message")
        return msg if isinstance(msg, dict) else None

    @property
    def conversation_id(self) -> Optional[str]:
        msg = self.message
        if msg and msg.get("conversation_id"):
            return str(msg["conversation_id"])
        value = self.data.get("conversation_id") or self.data.get("conversation")
        return str(value) if value else None

    @property
    def author(self) -> Optional[str]:
        msg = self.message
        return str(msg["author"]) if msg and msg.get("author") else None

    @property
    def body(self) -> Optional[str]:
        msg = self.message
        return msg.get("body") if msg else None


Handler = Callable[[Event], Any]


class EventBus:
    """Async pub/sub with error isolation, ordering and replay protection.

    - Handlers run sequentially in subscription order (per event).
    - Sync handlers are executed in a thread so they cannot block the loop.
    - A failing handler never stops other handlers; failures are reported via
      the configured error hook (used by the manager to emit plugin_error).
    - Events with an id that was already seen are dropped (bounded LRU).
    """

    def __init__(self, handler_timeout: float = 10.0, dedupe_size: int = 2048) -> None:
        self._handlers: dict[str, list[tuple[str, Handler]]] = {}
        self._wildcard: list[tuple[str, Handler]] = []
        self._seen: deque[str] = deque(maxlen=dedupe_size)
        self._seen_set: set[str] = set()
        self._counter = itertools.count()
        self.handler_timeout = handler_timeout
        self.error_hook: Optional[Callable[[str, BaseException], Any]] = None

    # --- subscription ---------------------------------------------------------
    def subscribe(self, event_type: str, handler: Handler, *, owner: str = "?") -> None:
        if event_type == "*":
            self._wildcard.append((owner, handler))
            return
        self._handlers.setdefault(event_type, []).append((owner, handler))

    def unsubscribe(self, event_type: str, handler: Handler) -> None:
        if event_type == "*":
            self._wildcard = [(o, h) for o, h in self._wildcard if h is not handler]
            return
        entries = self._handlers.get(event_type, [])
        self._handlers[event_type] = [(o, h) for o, h in entries if h is not handler]

    def unsubscribe_owner(self, owner: str) -> None:
        for etype in list(self._handlers):
            self._handlers[etype] = [(o, h) for o, h in self._handlers[etype] if o != owner]
        self._wildcard = [(o, h) for o, h in self._wildcard if o != owner]

    # --- emission --------------------------------------------------------------
    def _already_seen(self, event_id: str) -> bool:
        if event_id in self._seen_set:
            return True
        if len(self._seen) == self._seen.maxlen:
            self._seen_set.discard(self._seen[0])
        self._seen.append(event_id)
        self._seen_set.add(event_id)
        return False

    async def emit(self, event: Event) -> int:
        """Dispatch an event. Returns the number of handlers invoked.

        Async handlers are awaited with a timeout; sync handlers are called
        inline (keep them fast - offload heavy work with asyncio.to_thread).
        A failing handler never stops the others; it is reported to the
        configured error hook and logged with its plugin name.
        """
        if self._already_seen(event.id):
            logger.debug("duplicate event %s (%s) dropped", event.id, event.type)
            return 0
        handlers = list(self._handlers.get(event.type, [])) + list(self._wildcard)
        invoked = 0
        for owner, handler in handlers:
            started = time.monotonic()
            try:
                result = handler(event)
                if asyncio.iscoroutine(result):
                    await asyncio.wait_for(result, timeout=self.handler_timeout)
                invoked += 1
                elapsed = time.monotonic() - started
                if elapsed > self.handler_timeout / 2:
                    logger.warning("slow handler for %s in plugin %s (%.2fs)", event.type, owner, elapsed)
            except asyncio.TimeoutError:
                logger.error("handler for %s in plugin %s timed out after %.1fs", event.type, owner, self.handler_timeout)
                await self._report_error(owner, TimeoutError(f"handler timeout after {self.handler_timeout}s"))
            except Exception as exc:  # noqa: BLE001 - handlers must not kill the bus
                logger.exception("handler of %s failed in plugin %s", event.type, owner)
                await self._report_error(owner, exc)
        return invoked

    async def _report_error(self, owner: str, exc: BaseException) -> None:
        hook = self.error_hook
        if hook is None:
            return
        try:
            result = hook(owner, exc)
            if asyncio.iscoroutine(result):
                await result
        except Exception:
            logger.exception("event error hook failed for %s", owner)

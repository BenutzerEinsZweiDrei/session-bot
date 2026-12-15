"""Context object handed to every plugin.

Plugins never create their own Session client; they use `ctx.session`
(an async facade over the local sidecar). Database access goes through the
shared Storage instance. `ctx.permissions` is the internal permission check
(NOT a cryptographic guarantee - see core/framework/permissions.py).
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from core.framework.events import Event, EventBus
from core.framework.permissions import PermissionManager


@dataclass
class PluginContext:
    name: str
    bus: EventBus
    storage: Any  # core.storage.Storage
    config: dict[str, Any]
    permissions: PermissionManager
    logger: logging.Logger
    session: Any = None  # session_api.Session or compatible async stub; None in CLI tools
    plugin_dir: Optional[Path] = None

    async def send_message(self, conversation_id: str, body: str) -> Any:
        if self.session is None:
            raise RuntimeError("no session available (plugin runs without a sidecar connection)")
        return await self.session.send_message(conversation_id, body)

    async def run_blocking(self, func, *args, **kwargs):
        """Offload blocking work to a worker thread."""
        return await asyncio.to_thread(func, *args, **kwargs)

    def subscribe(self, event_type: str, handler) -> None:
        """Subscribe to an event; handler may be sync or async."""
        self.bus.subscribe(event_type, handler, owner=self.name)

    async def emit(self, event: Event) -> int:
        return await self.bus.emit(event)

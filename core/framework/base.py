"""Plugin base class. Every plugin (new-style or adapted legacy module)
implements exactly this interface:

    setup(context)  -> called once when loaded (sync or async)
    start()         -> enable work (start subscriptions/timers)
    stop()          -> cancel work started in start()/setup()
    handle_event(event) -> (optional) called for events the plugin subscribed to
"""
from __future__ import annotations

import inspect
from typing import Any, Optional

from core.framework.context import PluginContext
from core.framework.events import Event


class BasePlugin:
    name: Optional[str] = None          # defaults to the plugins/<dir> name
    description: str = ""
    version: str = "0.0.0"
    default_enabled: bool = True
    default_config: dict = {}
    priority: int = 100                  # lower starts earlier

    def __init__(self) -> None:
        self.context: Optional[PluginContext] = None

    # -- lifecycle ------------------------------------------------------------
    def setup(self, context: PluginContext) -> Any:
        self.context = context

    def start(self) -> Any:
        return None

    def stop(self) -> Any:
        return None

    # -- events ---------------------------------------------------------------
    async def handle_event(self, event: Event) -> None:
        handler = getattr(self, f"on_{event.type}", None)
        if handler is None:
            return
        result = handler(event)
        if inspect.isawaitable(result):
            await result

    # -- config ----------------------------------------------------------------
    def validate_config(self, config: dict) -> dict:
        """Return the (possibly normalised) config or raise ValueError."""
        return config

    @property
    def plugin_name(self) -> str:
        return self.name or self.__class__.__name__

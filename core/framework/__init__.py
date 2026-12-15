"""Plugin framework for the Session bot (asyncio-based)."""
from core.framework.base import BasePlugin
from core.framework.context import PluginContext
from core.framework.events import (
    EVENT_CONNECTED,
    EVENT_DISCONNECTED,
    EVENT_MESSAGE,
    EVENT_MESSAGE_RECEIVED,
    EVENT_MESSAGE_SENT,
    EVENT_PLUGIN_ERROR,
    EVENT_PLUGIN_STARTED,
    EVENT_PLUGIN_STOPPED,
    EVENT_STATUS_CHANGED,
    Event,
    EventBus,
)
from core.framework.manager import PluginManager
from core.framework.permissions import PermissionManager, PermissionDenied

__all__ = [
    "BasePlugin",
    "PluginContext",
    "Event",
    "EventBus",
    "PluginManager",
    "PermissionManager",
    "PermissionDenied",
    "EVENT_MESSAGE",
    "EVENT_MESSAGE_RECEIVED",
    "EVENT_MESSAGE_SENT",
    "EVENT_CONNECTED",
    "EVENT_DISCONNECTED",
    "EVENT_STATUS_CHANGED",
    "EVENT_PLUGIN_STARTED",
    "EVENT_PLUGIN_STOPPED",
    "EVENT_PLUGIN_ERROR",
]

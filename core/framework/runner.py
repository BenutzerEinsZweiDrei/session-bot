"""Runs the plugin framework against the session-sidecar (Node, session-web).

Started via `python main.py run-web`. The sidecar owns the Session connection;
this process subscribes to its event stream and feeds the plugin bus.
"""
from __future__ import annotations

import asyncio
import logging
import signal
from dataclasses import asdict

from core.config import load_bot_config  # noqa: F401  (kept for parity with run)
from core.framework.events import (
    EVENT_CONNECTED,
    EVENT_DISCONNECTED,
    EVENT_MESSAGE,
    EVENT_MESSAGE_RECEIVED,
    EVENT_MESSAGE_SENT,
    EVENT_STATUS_CHANGED,
    Event,
    EventBus,
)
from core.framework.manager import PluginManager
from core.framework.permissions import PermissionManager
from core.storage import Storage

logger = logging.getLogger("sessionbot.runner")


def _map_event(event) -> list[Event]:
    """Map a session_api Event to one or more framework events."""
    et = event.type
    raw = event.raw or {}
    if et == "connected":
        return [Event(EVENT_CONNECTED, {}, source="session")]
    if et == "disconnected":
        return [Event(EVENT_DISCONNECTED, {"reason": raw.get("reason")}, source="session")]
    if et in ("status", "status_changed"):
        return [Event(EVENT_STATUS_CHANGED, {"net_status": raw.get("net_status")}, source="session")]
    if et == "message":
        msg = event.message
        if msg is None:
            return []
        payload = asdict(msg)
        out = [Event(EVENT_MESSAGE, {"message": payload, "conversation_id": msg.conversation_id}, source="session")]
        if msg.outgoing:
            out.append(Event(EVENT_MESSAGE_SENT, {"message": payload, "conversation_id": msg.conversation_id}, source="session"))
        else:
            out.append(Event(EVENT_MESSAGE_RECEIVED, {"message": payload, "conversation_id": msg.conversation_id}, source="session"))
        return out
    return []


async def run_web_bot() -> int:
    from session_api import Session, SessionUnavailableError

    storage = Storage()
    bus = EventBus()
    session = Session()
    manager = PluginManager(storage, bus=bus, session=session, permissions=PermissionManager())
    stop = asyncio.Event()

    loop = asyncio.get_running_loop()

    def _handle_signal(signum):
        logger.info("signal %s received, shutting down", signum)
        stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal, sig)
    # SIGHUP: reload plugin configs and re-import plugins (no full restart)
    try:
        loop.add_signal_handler(signal.SIGHUP, lambda: asyncio.create_task(manager.reload_all()))
    except (NotImplementedError, RuntimeError):
        pass

    try:
        await manager.load_all()
        await manager.start_all()
    except Exception:
        logger.exception("failed to start plugins")
        await manager.stop_all()
        storage.close()
        return 1

    async def _handle_event(event):
        for mapped in _map_event(event):
            await bus.emit(mapped)

    try:
        status = await session.connect()
        own = (status.session_id or "")[:8] + "..." if status.session_id else "none"
        logger.info("connected to sidecar: session_id=%s net_status=%s", own, status.net_status)
    except SessionUnavailableError as exc:
        logger.error("%s", exc)
        await manager.stop_all()
        storage.close()
        return 2

    subscription = await session.subscribe(_handle_event)

    await stop.wait()

    await subscription.close()
    await manager.stop_all()
    await session.close()
    storage.close()
    logger.info("shutdown complete")
    return 0

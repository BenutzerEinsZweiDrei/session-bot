"""Event-System.

Normalisiert Nachrichten aus session_python.Poller.poll() zu einheitlichen
Dicts und verteilt sie ueber einen synchronen EventBus.

Event-Typen entsprechen msg['type']: data, typing, unsend, receipt,
request_response, unknown. Zusaetzlich feuert der Bus '*' fuer alle Typen.

Hinweis: session-python liefert KEINE Gruppen-Events (Beitritt/Austritt) -
Welcome-Logik kann daher nur auf eingehende Direktnachrichten reagieren.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any, Callable

Handler = Callable[[dict[str, Any]], None]

KNOWN_TYPES = {"data", "typing", "unsend", "receipt", "request_response", "unknown"}


def normalize_message(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalisiert ein rohes Poller-Dict auf feste Keys."""
    msg_type = raw.get("type") or "unknown"
    if msg_type not in KNOWN_TYPES:
        msg_type = "unknown"
    return {
        "hash": raw.get("hash"),
        "namespace": raw.get("namespace"),
        "timestamp": raw.get("timestamp"),
        "from": raw.get("from"),
        "type": msg_type,
        "body": raw.get("body"),
        "attachments": raw.get("attachments") or [],
        "sync_target": raw.get("syncTarget"),
        "raw": raw,
    }


class EventBus:
    def __init__(self) -> None:
        self._handlers: dict[str, list[Handler]] = defaultdict(list)

    def on(self, event_type: str, handler: Handler) -> None:
        self._handlers[event_type].append(handler)

    def off(self, event_type: str, handler: Handler) -> None:
        handlers = self._handlers.get(event_type)
        if handlers and handler in handlers:
            handlers.remove(handler)

    def emit(self, event_type: str, payload: dict[str, Any]) -> None:
        for handler in list(self._handlers.get(event_type, [])):
            handler(payload)
        if event_type != "*":
            for handler in list(self._handlers.get("*", [])):
                handler(payload)

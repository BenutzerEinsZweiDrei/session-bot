"""Verarbeitungspipeline fuer eingehende Nachrichten (main.run und Tests).

Eigene Nachrichten werden NICHT an Plugins verteilt: session-python liefert
die Sync-Kopie jeder gesendeten Nachricht auch im Poll des Absenders zurueck
(from == eigene ID, syncTarget == Empfaenger). Ohne diesen Filter wuerde der
Bot auf seine eigenen Antworten reagieren.
"""
from __future__ import annotations

from typing import Any, Optional

from core.events import EventBus, normalize_message
from core.storage import Storage


def is_own_message(msg: dict[str, Any], own_id: Optional[str]) -> bool:
    if msg.get("sync_target"):
        return True
    return bool(own_id) and msg.get("from") == own_id


def process_incoming(
    raw: dict[str, Any],
    own_id: Optional[str],
    storage: Storage,
    bus: EventBus,
    manager: Any,
) -> bool:
    """Gibt True zurueck, wenn die Nachricht an die Plugins verteilt wurde."""
    msg = normalize_message(raw)
    if storage.is_duplicate(msg["hash"]):
        return False
    storage.record_message(msg)
    if is_own_message(msg, own_id):
        return False
    bus.emit(msg["type"], msg)
    manager.dispatch(msg)
    return True

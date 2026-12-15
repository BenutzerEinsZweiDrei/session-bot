"""Zentrale Client-Abstraktion ueber session-python.

WICHTIG: session-python (towux/session-python, v1.0.5) ist KEINE offizielle
Session-Foundation-Bibliothek. Siehe docs/session-python-analyse.md.

Nicht unterstuetzt (Stand 1.0.5) und hier bewusst nicht vorgetaeuscht:
- Gruppenverwaltung/-infos/-mitglieder (keine API vorhanden)
- Open-Group/Community-Nachrichten (blind_session_id/encode_sogs_message -> NotImplementedError)
- Nachrichten bearbeiten (nur Unsend via delete_message)
- Gruppenbeitritts-Events (kein Event im Protokoll-Mapping)
"""
from __future__ import annotations

import os
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from core.logger import setup_logging

logger = setup_logging()


@dataclass
class BotConfig:
    name: str = "SessionBot"
    timezone: str = "Europe/Berlin"
    poll_interval_seconds: int = 5
    proxy: Optional[str] = None
    modules: dict[str, bool] = field(default_factory=dict)


class SessionBotClient:
    """Kapselt session_python.Session + Poller. Lazy import, damit das CLI
    auch ohne installiertes Paket startet (z.B. fuer 'status')."""

    def __init__(self, config: BotConfig, mnemonic: Optional[str] = None):
        self.config = config
        self.mnemonic = mnemonic or os.environ.get("SESSION_MNEMONIC")
        self._session: Any = None
        self._poller: Any = None
        self._stop = threading.Event()

    # --- Verbindung -----------------------------------------------------------
    def connect(self) -> None:
        if self._session is not None:
            return
        if not self.mnemonic:
            raise RuntimeError(
                "Kein Mnemonic gesetzt. Umgebungsvariable SESSION_MNEMONIC setzen "
                "oder config/secrets.yml verwenden. Siehe README.md."
            )
        try:
            from session_python import Session, Poller
        except ImportError as exc:
            raise RuntimeError(
                "session-python ist nicht installiert. 'pip install -r requirements.txt' ausfuehren."
            ) from exc

        proxy = self.config.proxy or os.environ.get("SESSION_PROXY") or None
        self._session = Session(proxy=proxy)
        self._session.set_mnemonic(self.mnemonic, display_name=self.config.name)
        self._poller = Poller(self._session)
        logger.info("Verbunden als Session-ID %s", self._session.get_session_id())

    @property
    def session_id(self) -> Optional[str]:
        if self._session is None:
            return None
        try:
            return self._session.get_session_id()
        except Exception:
            return None

    # --- Messaging -------------------------------------------------------------
    def send_message(self, to: str, text: str) -> dict[str, Any]:
        self._require_connection()
        return self._session.send_message(to=to, text=text)

    def send_attachment(self, to: str, data: bytes, name: str, content_type: str) -> dict[str, Any]:
        self._require_connection()
        return self._session.send_message(
            to=to, attachments=[{"data": data, "name": name, "content_type": content_type}]
        )

    def delete_message(self, conversation: str, timestamp: int, hash_value: str) -> Any:
        """Unsend (kein Edit). conversation = Empfaenger-Session-ID."""
        self._require_connection()
        return self._session.delete_message(conversation, timestamp, hash_value)

    def add_reaction(self, conversation: str, message_timestamp: int, message_author: str, emoji: str) -> Any:
        self._require_connection()
        return self._session.add_reaction(message_timestamp, message_author, emoji)

    def mark_read(self, conversation: str, timestamps: list[int]) -> Any:
        self._require_connection()
        return self._session.mark_messages_as_read(conversation, timestamps)

    def poll_once(self) -> list[dict[str, Any]]:
        self._require_connection()
        return self._poller.poll()

    # --- Dauerbetrieb -----------------------------------------------------------
    def stop(self) -> None:
        self._stop.set()

    def run_forever(
        self,
        handler: Callable[[dict[str, Any]], None],
        on_cycle: Optional[Callable[[], None]] = None,
    ) -> None:
        self._require_connection()
        logger.info("Polling gestartet (Intervall: %ss)", self.config.poll_interval_seconds)
        backoff = self.config.poll_interval_seconds
        try:
            while not self._stop.is_set():
                try:
                    for msg in self._poller.poll():
                        handler(msg)
                    if on_cycle is not None:
                        try:
                            on_cycle()
                        except Exception:
                            logger.exception("Fehler in on_cycle-Callback")
                    backoff = self.config.poll_interval_seconds
                except Exception:
                    logger.exception("Fehler beim Pollen - Reconnect in %ss", backoff)
                    self._stop.wait(backoff)
                    backoff = min(backoff * 2, 60)
                    self._reset_connection()
                    continue
                self._stop.wait(self.config.poll_interval_seconds)
        finally:
            self.close()

    def _reset_connection(self) -> None:
        try:
            if self._session is not None:
                try:
                    self._session.close()
                except Exception:
                    pass
        finally:
            self._session = None
            self._poller = None
            try:
                self.connect()
            except Exception:
                logger.exception("Reconnect fehlgeschlagen")

    def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception:
                logger.exception("Fehler beim Schliessen der Session")
            self._session = None
            self._poller = None

    def _require_connection(self) -> None:
        if self._session is None or self._poller is None:
            self.connect()

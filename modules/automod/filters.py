"""Reine Filterfunktionen fuer die Automoderation (ohne Seiteneffekte)."""
from __future__ import annotations

import re
import time
from collections import deque
from typing import Iterable, Optional


def match_keyword(body: str, keywords: Iterable[str]) -> Optional[str]:
    """Gibt das erste passende Keyword zurueck (case-insensitiv, Substring)."""
    lowered = body.lower()
    for kw in keywords:
        kw = str(kw).strip()
        if kw and kw.lower() in lowered:
            return kw
    return None


def match_regex(body: str, patterns: Iterable[str]) -> Optional[str]:
    for pattern in patterns:
        try:
            if re.search(str(pattern), body, re.IGNORECASE):
                return str(pattern)
        except re.error:
            continue
    return None


class FloodTracker:
    """Zaehlt Nachrichten pro Sender innerhalb eines Zeitfensters."""

    def __init__(self, max_messages: int = 5, window_seconds: int = 10):
        self.max_messages = int(max_messages)
        self.window_seconds = int(window_seconds)
        self._hits: dict[str, deque] = {}

    def check(self, sender: str, now: Optional[float] = None) -> bool:
        """True, wenn der Sender das Limit ueberschritten hat."""
        now = now if now is not None else time.time()
        dq = self._hits.setdefault(sender, deque())
        while dq and dq[0] <= now - self.window_seconds:
            dq.popleft()
        dq.append(now)
        return len(dq) > self.max_messages


class RepeatTracker:
    """Erkennt wiederholte identische Nachrichten pro Sender."""

    def __init__(self, max_repeats: int = 3, window_seconds: int = 60):
        self.max_repeats = int(max_repeats)
        self.window_seconds = int(window_seconds)
        self._hits: dict[tuple[str, str], deque] = {}

    @staticmethod
    def _normalize(body: str) -> str:
        return " ".join(body.lower().split())

    def check(self, sender: str, body: str, now: Optional[float] = None) -> bool:
        """True, wenn dieselbe Nachricht max_repeats mal im Fenster gesendet wurde."""
        now = now if now is not None else time.time()
        key = (sender, self._normalize(body))
        dq = self._hits.setdefault(key, deque())
        while dq and dq[0] <= now - self.window_seconds:
            dq.popleft()
        dq.append(now)
        return len(dq) > self.max_repeats

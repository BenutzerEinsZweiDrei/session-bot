"""Automoderation: Keyword-Filter, Spam, Wiederholungen, Flood-Schutz.

Konfiguration: config/automod.yml
  automod:
    enabled: true
    flood: {max_messages: 5, window_seconds: 10}
    repeated: {max_repeats: 3, window_seconds: 60}
    keywords: ["spamwort"]
    regex_patterns: []
    exempt_users: ["05..."]

EINSCHRAENKUNG: Fremde Nachrichten koennen NICHT entfernt werden. Ein Unsend
ist nur fuer eigene Nachrichten protokollkonform (session-python prueft das
nicht, der Empfaenger wuerde einen Unsend mit fremder Autorenschaft
ignorieren). Automod verwarnt daher nur per Direktnachricht an den Absender.
"""
from __future__ import annotations

from typing import Any

from modules.automod.filters import FloodTracker, RepeatTracker, match_keyword, match_regex


class Plugin:
    name = "automod"

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        cfg = ctx.module_config("automod")
        self.enabled = bool(cfg.get("enabled", True))
        flood = cfg.get("flood", {}) or {}
        repeated = cfg.get("repeated", {}) or {}
        self.flood = FloodTracker(flood.get("max_messages", 5), flood.get("window_seconds", 10))
        self.repeat = RepeatTracker(repeated.get("max_repeats", 3), repeated.get("window_seconds", 60))
        self.keywords = list(cfg.get("keywords", []) or [])
        self.regex_patterns = list(cfg.get("regex_patterns", []) or [])
        self.exempt_users = set(cfg.get("exempt_users", []) or [])

    def handle(self, msg: dict[str, Any]) -> None:
        if not self.enabled:
            return
        if msg.get("type") != "data":
            return
        sender = msg.get("from")
        body = msg.get("body") or ""
        if not sender or not body:
            return
        if sender in self.exempt_users:
            return

        reason = None
        kw = match_keyword(body, self.keywords)
        if kw:
            reason = f"Keyword '{kw}'"
        else:
            rx = match_regex(body, self.regex_patterns)
            if rx:
                reason = f"Regex '{rx}'"
        if reason is None and self.flood.check(sender):
            reason = "Flood-Limit ueberschritten"
        if reason is None and self.repeat.check(sender, body):
            reason = "Wiederholte Nachricht"
        if reason is None:
            return

        self.ctx.logger.info("Automod: %s von %s...", reason, sender[:8])
        self.ctx.send(sender, f"Bitte beachte die Regeln ({reason}).")

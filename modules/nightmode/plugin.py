"""Nightmode: konfigurierbare Ruhezeiten.

Waehrend der Ruhezeit werden Autoreply- und Welcome-Antworten unterdrueckt
(die Module pruefen is_quiet_hours()). Optional kann eine Away-Nachricht
hinterlegt werden, die 1x pro Absender und Ruhezeit gesendet wird.

Konfiguration: config/nightmode.yml
  nightmode:
    enabled: true
    quiet_start: "22:00"
    quiet_end: "07:00"
    timezone: "Europe/Berlin"   # optional, sonst bot.timezone
    away_message: ""            # leer = still
    exempt_users: []
"""
from __future__ import annotations

from typing import Any

from modules.nightmode.quiet import is_quiet_hours


class Plugin:
    name = "nightmode"

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        cfg = ctx.module_config("nightmode")
        self.enabled = bool(cfg.get("enabled", True))
        self.away_message = str(cfg.get("away_message", "") or "").strip()
        self.exempt_users = set(cfg.get("exempt_users", []) or [])
        self._away_notified: set[str] = set()

    def handle(self, msg: dict[str, Any]) -> None:
        if not self.enabled:
            return
        if msg.get("type") != "data":
            return
        if not is_quiet_hours(self.ctx):
            self._away_notified.clear()
            return
        sender = msg.get("from")
        if not sender or sender in self.exempt_users:
            return
        if self.away_message and sender not in self._away_notified:
            if self.ctx.send(sender, self.away_message):
                self._away_notified.add(sender)

"""Willkommens-Nachrichten fuer neue Nutzer.

EINSCHRAENKUNG: session-python liefert kein 'Mitglied beigetreten'-Event.
Dieses Modul begruesst daher jeden Absender, den der Bot noch nie gesehen
hat (erster Kontakt = Direktnachricht in der Regel). Echte Gruppen-Beitritte
koennen nicht erkannt werden.

Konfiguration: config/welcome.yml
  welcome:
    enabled: true
    message: "Willkommen! ..."
"""
from __future__ import annotations

from typing import Any


class Plugin:
    name = "welcome"

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        cfg = ctx.module_config("welcome")
        self.enabled = bool(cfg.get("enabled", True))
        self.message = cfg.get("message", "Willkommen! Wie kann ich dir helfen?")

    def handle(self, msg: dict[str, Any]) -> None:
        if not self.enabled:
            return
        if msg.get("type") != "data":
            return
        sender = msg.get("from")
        if not sender or not msg.get("body"):
            return
        try:
            from modules.nightmode.quiet import is_quiet_hours

            if is_quiet_hours(self.ctx):
                return
        except Exception:
            pass
        if self.ctx.storage.is_known_user(sender):
            return
        if self.ctx.send(sender, self.message):
            self.ctx.storage.mark_user_seen(sender, welcomed=True)
            self.ctx.logger.info("Welcome: Begruessung an %s gesendet", sender)
        else:
            self.ctx.storage.mark_user_seen(sender, welcomed=False)

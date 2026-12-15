"""Autoreply: schluesselwort- und regex-basierte Antworten.

Konfiguration: config/autoreply.yml
  autoreply:
    enabled: true
    rules:
      - match: keyword        # keyword | regex
        pattern: "hallo"
        reply: "Hallo! Wie kann ich helfen?"
        case_sensitive: false

EINSCHRAENKUNG: session-python empfaengt keine Gruppennachrichten. Regeln
gelten daher nur fuer Direktnachrichten; gruppenspezifisches Routing ist
nicht moeglich. Eigene Antworten werden nicht erneut beantwortet
(siehe core/pipeline.py).
"""
from __future__ import annotations

import re
from typing import Any


class Plugin:
    name = "autoreply"

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        cfg = ctx.module_config("autoreply")
        self.enabled = bool(cfg.get("enabled", True))
        self.rules = []
        for rule in cfg.get("rules", []) or []:
            try:
                flags = 0 if rule.get("case_sensitive") else re.IGNORECASE
                if str(rule.get("match", "keyword")).lower() == "regex":
                    compiled = re.compile(str(rule["pattern"]), flags)
                    self.rules.append(("regex", compiled, rule.get("reply", "")))
                else:
                    self.rules.append(("keyword", str(rule["pattern"]), rule.get("reply", ""), rule.get("case_sensitive", False)))
            except (re.error, KeyError) as exc:
                self.ctx.logger.warning("Autoreply: ungueltige Regel %r: %s", rule, exc)

    def _match(self, body: str) -> str | None:
        for rule in self.rules:
            if rule[0] == "regex":
                if rule[1].search(body):
                    return rule[2]
            else:
                _, pattern, reply, case_sensitive = rule
                haystack = body if case_sensitive else body.lower()
                needle = pattern if case_sensitive else pattern.lower()
                if needle in haystack:
                    return reply
        return None

    def handle(self, msg: dict[str, Any]) -> None:
        if not self.enabled:
            return
        if msg.get("type") != "data":
            return
        sender = msg.get("from")
        body = msg.get("body") or ""
        if not sender or not body:
            return
        try:
            from modules.nightmode.quiet import is_quiet_hours

            if is_quiet_hours(self.ctx):
                return
        except Exception:
            pass  # Nightmode nicht verfuegbar/fehlerhaft -> Autoreply laeuft normal
        reply = self._match(body)
        if reply:
            self.ctx.send(sender, reply)

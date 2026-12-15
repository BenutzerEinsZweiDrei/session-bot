"""Scheduler-Modul: geplante und wiederkehrende Nachrichten.

Jobs liegen in SQLite (scheduled_messages) und werden ueber die CLI verwaltet:
  python main.py schedule add <ziel> "text" --at "2026-12-20 09:00"
  python main.py schedule add <ziel> "text" --daily "09:00" [--timezone Europe/Berlin]
  python main.py schedule add <ziel> "text" --every 3600
  python main.py schedule list
  python main.py schedule remove <id>

Das Modul prueft bei jedem Poll-Zyklus (tick()), welche Jobs faellig sind.
"""
from __future__ import annotations

import time
from typing import Any

from core.scheduler import get_due_jobs


class Plugin:
    name = "scheduler"

    def __init__(self, ctx) -> None:
        self.ctx = ctx
        cfg = ctx.module_config("scheduler")
        self.enabled = bool(cfg.get("enabled", True))

    def handle(self, msg: dict[str, Any]) -> None:  # keine Reaktion auf Nachrichten
        return None

    def tick(self) -> None:
        if not self.enabled:
            return
        now = int(time.time())
        try:
            due = get_due_jobs(self.ctx.storage, now, self.ctx.timezone)
        except Exception:
            self.ctx.logger.exception("Scheduler: Fehler beim Ermitteln faelliger Jobs")
            return
        for job in due:
            target = job.get("target")
            body = job.get("body")
            if not target or not body:
                continue
            if self.ctx.send(target, body):
                self.ctx.storage.mark_scheduled_run(int(job["id"]), now)
                self.ctx.logger.info("Scheduler: Job %s an %s gesendet", job.get("id"), target)
            else:
                self.ctx.logger.warning("Scheduler: Job %s an %s fehlgeschlagen", job.get("id"), target)

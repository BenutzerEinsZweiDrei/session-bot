"""Scheduler-Logik fuer geplante Nachrichten.

Einmalige Jobs (run_at) und Intervalle (interval_seconds) werden ueber
Storage.due_scheduled() aufgeloest. Taegliche Jobs (daily_time 'HH:MM')
werden hier mit Zeitzonen-Unterstuetzung (zoneinfo) berechnet.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from core.storage import Storage


def compute_daily_due(
    jobs: list[dict[str, Any]], now_ts: int, default_tz: str = "Europe/Berlin"
) -> list[dict[str, Any]]:
    """Liefert daily_time-Jobs, die heute faellig sind und noch nicht liefen.

    Faellig, sobald die lokale Zeit des Jobs >= daily_time liegt und der
    letzte Lauf nicht am selben lokalen Kalendertag stattfand.
    """
    due = []
    for job in jobs:
        daily = job.get("daily_time")
        if not daily:
            continue
        tz_name = job.get("timezone") or default_tz
        try:
            tz = ZoneInfo(tz_name)
            now_local = datetime.fromtimestamp(now_ts, tz)
            hh, mm = (int(part) for part in str(daily).split(":", 1))
            scheduled_today = now_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
        except (ValueError, KeyError):
            continue
        if now_local < scheduled_today:
            continue
        last_run = job.get("last_run")
        if last_run:
            last_local = datetime.fromtimestamp(int(last_run), tz)
            if last_local.date() == now_local.date():
                continue
        due.append(job)
    return due


def get_due_jobs(storage: Storage, now_ts: int | None = None, default_tz: str = "Europe/Berlin") -> list[dict[str, Any]]:
    if now_ts is None:
        now_ts = int(time.time())
    jobs = storage.due_scheduled(now_ts)
    daily = storage.list_daily_scheduled()
    return jobs + compute_daily_due(daily, now_ts, default_tz)

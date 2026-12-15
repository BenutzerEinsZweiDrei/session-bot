"""Ruhezeiten-Logik (Nightmode). Separates Modul, damit autoreply/welcome
pruefen koennen, ob gerade Ruhezeit ist, ohne vom Plugin-System abzuhaengen.
"""
from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo


def parse_hhmm(value: str) -> time:
    hh, mm = str(value).split(":", 1)
    return time(int(hh), int(mm))


def is_quiet(start: str, end: str, now: datetime) -> bool:
    """True, wenn `now` in [start, end) liegt. Fenster ueber Mitternacht erlaubt."""
    start_t, end_t = parse_hhmm(start), parse_hhmm(end)
    current = now.time()
    if start_t <= end_t:
        return start_t <= current < end_t
    return current >= start_t or current < end_t


def is_quiet_hours(ctx, now: datetime | None = None) -> bool:
    cfg = ctx.module_config("nightmode")
    if not cfg.get("enabled", True):
        return False
    start = cfg.get("quiet_start", "22:00")
    end = cfg.get("quiet_end", "07:00")
    tz_name = cfg.get("timezone") or ctx.timezone
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Europe/Berlin")
    now = now or datetime.now(tz)
    return is_quiet(start, end, now)

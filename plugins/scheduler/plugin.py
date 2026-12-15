"""Scheduler (legacy module modules/scheduler, adapted)."""
from core.framework.legacy import legacy_plugin

Plugin = legacy_plugin(
    "modules.scheduler.plugin",
    name="scheduler",
    description="One-shot, interval and daily scheduled messages (legacy module)",
    tick_interval=5.0,
)

"""Automod (legacy module modules/automod, adapted)."""
from core.framework.legacy import legacy_plugin

Plugin = legacy_plugin(
    "modules.automod.plugin",
    name="automod",
    description="Flood/spam/keyword protection with DM warning (legacy module)",
)

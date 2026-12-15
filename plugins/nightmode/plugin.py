"""Nightmode (legacy module modules/nightmode, adapted)."""
from core.framework.legacy import legacy_plugin

Plugin = legacy_plugin(
    "modules.nightmode.plugin",
    name="nightmode",
    description="Quiet hours; suppresses autoreplies, optional away message (legacy module)",
)

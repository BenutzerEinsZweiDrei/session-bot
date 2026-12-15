"""Autoreply (legacy module modules/autoreply, adapted)."""
from core.framework.legacy import legacy_plugin

Plugin = legacy_plugin(
    "modules.autoreply.plugin",
    name="autoreply",
    description="Keyword/regex auto-replies to incoming messages (legacy module)",
)

"""Welcome (legacy module modules/welcome, adapted)."""
from core.framework.legacy import legacy_plugin

Plugin = legacy_plugin(
    "modules.welcome.plugin",
    name="welcome",
    description="Greet first-time senders once (legacy module)",
)

"""Minimal example plugin: logs selected events. Shows the plugin API."""
from core.framework import BasePlugin, Event

DEFAULTS = {"log_events": ["message_received", "message_sent", "connected", "disconnected", "status_changed"]}


class Plugin(BasePlugin):
    name = "example_logger"
    description = "Logs selected bus events (example plugin)"
    version = "1.0.0"
    default_config = DEFAULTS

    def validate_config(self, config):
        events = config.get("log_events")
        if events is None:
            return dict(DEFAULTS)
        if not isinstance(events, list) or not all(isinstance(e, str) for e in events):
            raise ValueError("'log_events' must be a list of event name strings")
        config["log_events"] = events
        return config

    async def handle_event(self, event: Event) -> None:
        # Logs metadata only. Message bodies are personal data and are not logged.
        allowed = self.context.config.get("log_events", DEFAULTS["log_events"])
        if event.type in allowed:
            self.context.logger.info(
                "event=%s source=%s id=%s conversation=%s",
                event.type, event.source, event.id, event.conversation_id,
            )

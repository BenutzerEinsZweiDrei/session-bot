"""Minimal built-in chat commands: !help, !ping, !status (admin+).

Demonstrates permission checks against config/permissions.yml. Commands reply
in the same conversation. Note: role checks are not cryptographic identity;
see core/framework/permissions.py.
"""
from core.framework import BasePlugin, Event

DEFAULTS = {"prefix": "!"}


class Plugin(BasePlugin):
    name = "commands"
    description = "Built-in chat commands (!help, !ping, !status)"
    version = "1.0.0"
    default_config = DEFAULTS

    def validate_config(self, config):
        prefix = config.get("prefix", DEFAULTS["prefix"])
        if not isinstance(prefix, str) or len(prefix) != 1:
            raise ValueError("'prefix' must be a single character")
        return {"prefix": prefix}

    async def handle_event(self, event: Event) -> None:
        if event.type != "message_received":
            return
        body = (event.body or "").strip()
        prefix = self.context.config.get("prefix", "!")
        if not body.startswith(prefix):
            return
        parts = body[len(prefix):].split()
        if not parts:
            return
        cmd = parts[0].lower()
        author = event.author
        conversation = event.conversation_id
        if author is None or conversation is None:
            return

        if cmd == "help":
            await self._reply(conversation, "Commands: !help, !ping, !status (admin role required)")
        elif cmd == "ping":
            await self._reply(conversation, "pong")
        elif cmd == "status":
            if not self.context.permissions.has(author, "admin"):
                await self._reply(conversation, "Permission denied (required: admin).")
                return
            status = await self.context.session.get_status() if self.context.session else None
            net = getattr(status, "net_status", "unknown") if status else "no-session"
            await self._reply(conversation, f"Bot is running. net_status={net}")
        # unknown commands are ignored on purpose

    async def _reply(self, conversation_id: str, text: str) -> None:
        try:
            await self.context.send_message(conversation_id, text)
        except Exception:
            self.context.logger.exception("failed to reply in %s", conversation_id)

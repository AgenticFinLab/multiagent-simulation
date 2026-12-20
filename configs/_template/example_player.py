"""Minimal Player used by the MASim configuration template."""

from typing import Any, Dict

from masim.player.base import Info
from masim.player.general_player import GeneralPlayer


class TemplatePlayer(GeneralPlayer):
    """Forward one echo Info to every declared topology target."""

    async def decide(self) -> Dict[str, Any]:
        """Return a payload whose outbound_messages cover all local targets."""
        payload = await super().decide()
        return {
            "outbound_messages": [
                Info(payload=payload, content_type="template")
                for _ in self.topology_targets
            ]
        }

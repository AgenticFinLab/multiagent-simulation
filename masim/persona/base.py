"""Backward-compatible aliases for the former Persona layer.

New code should import BaseNodeActor from masim.node_actor.
"""

from masim.node_actor.base import BaseNodeActor

BasePersona = BaseNodeActor

__all__ = ["BasePersona"]

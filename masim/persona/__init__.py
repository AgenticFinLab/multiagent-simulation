"""Compatibility package for the retired Persona naming.

NodeActor is the Simulator-facing actor boundary; import it from
masim.node_actor. This package only keeps old import paths working.
"""

from masim.node_actor.base import BaseNodeActor
from masim.node_actor.implementation import NodeActor

BasePersona = BaseNodeActor
PlayerPersona = NodeActor

__all__ = ["BasePersona", "BaseNodeActor", "NodeActor", "PlayerPersona"]

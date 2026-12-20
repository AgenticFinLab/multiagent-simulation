"""Abstract NodeActor boundary for the MASim framework.

The NodeActor is the only Ray-addressable object in the runtime. It owns the
Node, its Player, and actor-scoped infrastructure proxies.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple, Type, TYPE_CHECKING

if TYPE_CHECKING:
    from masim.communication.base import Message
    from masim.node.base import BaseNode
    from masim.player.base import BasePlayer, PlayerConfig, TurnResult
    from masim.topology.base import NodeSpec


class BaseNodeActor(ABC):
    """Simulator-facing actor boundary for one topology node."""

    def __init__(
        self,
        player_class: Type["BasePlayer"],
        player_config: "PlayerConfig",
        node_actor_config: Optional[Dict[str, Any]] = None,
        node_spec: Optional["NodeSpec"] = None,
    ) -> None:
        """Initialize shared actor-boundary state before Node/Proxy construction."""
        self.config: Dict[str, Any] = node_actor_config or {}
        self.player_class: Type["BasePlayer"] = player_class
        self.player_config: "PlayerConfig" = player_config
        self.identity: str = player_config.identity
        self.player: Optional["BasePlayer"] = None
        self.node: Optional["BaseNode"] = None
        self.node_spec: Optional["NodeSpec"] = node_spec
        self.storage: Any = None
        self.monitoring: Any = None
        self.message_proxy: Any = None
        self.is_initialized: bool = False

    @abstractmethod
    async def initialize(self) -> None:
        """Build proxies, Node and Player inside this actor."""
        raise NotImplementedError

    @abstractmethod
    async def shutdown(self) -> None:
        """Shut down the Node/Player and flush actor services."""
        raise NotImplementedError

    @abstractmethod
    async def operate(
        self,
        round_num: int,
        **kwargs: Any,
    ) -> Tuple["TurnResult", List[Dict[str, Any]]]:
        """Run one node turn through the Node."""
        raise NotImplementedError

    @abstractmethod
    def receive_message(self, message: "Message") -> None:
        """Receive one routed message."""
        raise NotImplementedError

    def receive_batch(self, messages: List["Message"]) -> None:
        """Receive a batch in dispatch order through the same path."""
        for message in messages:
            self.receive_message(message)

    @abstractmethod
    def set_topology(self, local_slice: Optional[Dict[str, Any]]) -> None:
        """Bind the node's local topology slice."""
        raise NotImplementedError

    @abstractmethod
    def set_peer_handles(self, handles: Dict[str, Any]) -> None:
        """Bind handles for the local topology targets."""
        raise NotImplementedError

    @abstractmethod
    def set_active_senders(self, senders: List[str]) -> None:
        """Set expected senders for the current round's active edges."""
        raise NotImplementedError

    @abstractmethod
    def receive_round_envelopes(self, envelopes: List[Any]) -> None:
        """Accept cross-round envelopes delivered at round start."""
        raise NotImplementedError

    @abstractmethod
    def get_state_snapshot(self) -> Dict[str, Any]:
        """Return a state snapshot for observability."""
        raise NotImplementedError

    @abstractmethod
    def save_state(self) -> Dict[str, Any]:
        """Return persistable state."""
        raise NotImplementedError

    @abstractmethod
    def load_state(self, state: Dict[str, Any]) -> None:
        """Restore persistable state."""
        raise NotImplementedError

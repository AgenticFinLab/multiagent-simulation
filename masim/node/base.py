"""Node contracts: static-spec binding, port state, and capability context."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, TYPE_CHECKING

from masim.topology.base import NodeSpec

if TYPE_CHECKING:
    from masim.communication.base import Message
    from masim.player.base import BasePlayer, Info, TurnResult
    from masim.proxy.monitoring_proxy import MonitoringProxy
    from masim.proxy.storage_proxy import StorageProxy


@dataclass
class NodeState:
    """Mutable node-local runtime state.

    The mailbox reference is the Transport side of the node: it owns received
    sender bookkeeping and the current inbound queue. Topology-derived sender
    expectations also live here, not on the Player.
    """

    node_id: str
    mailbox: Any
    topology_targets: List[str] = field(default_factory=list)
    expected_senders: Set[str] = field(default_factory=set)
    topology_initialized: bool = False
    current_round: int = 0
    peer_handles: Dict[str, Any] = field(default_factory=dict)


@dataclass
class NodeContext:
    """Narrow capability interface exposed by NodeActor to a Node.

    The context deliberately hides raw topology, peer handles, Simulator state
    and mailbox ownership from the Node. Its methods record data through the
    actor-owned infrastructure proxies.
    """

    node_id: str
    storage: "StorageProxy"
    monitoring: "MonitoringProxy"
    seed: Optional[int] = None

    def record_message(
        self,
        round_num: int,
        message: "Message",
        direction: str = "received",
    ) -> None:
        """Record one incoming (or explicit outgoing) message."""
        self.storage.record_message(
            player_id=self.node_id,
            round_num=round_num,
            message=message,
            direction=direction,
        )

    def record_turn_result(
        self,
        round_num: int,
        turn_result: "TurnResult",
    ) -> None:
        """Record the result of one node turn."""
        self.storage.record_turn_result(
            player_id=self.node_id,
            round_num=round_num,
            turn_result=turn_result,
        )

    async def start_timer(self, name: str) -> None:
        """Start one monitoring timer."""
        await self.monitoring.start_timer(name)

    async def stop_timer(self, name: str) -> float:
        """Stop one monitoring timer and return elapsed milliseconds."""
        return await self.monitoring.stop_timer(name)

    async def record_metric(
        self,
        name: str,
        value: Any,
        tags: Optional[Dict[str, str]] = None,
    ) -> None:
        """Record one monitoring metric."""
        await self.monitoring.record_metric(name, value, tags=tags)

    async def log_event(
        self,
        event_type: str,
        data: Dict[str, Any],
        level: str = "info",
    ) -> None:
        """Log one structured monitoring event."""
        await self.monitoring.log_event(event_type, data, level=level)


class BaseNode(ABC):
    """Abstract runtime node hosted inside one NodeActor."""

    @abstractmethod
    async def initialize(self) -> None:
        """Initialize the node and its Player."""
        raise NotImplementedError

    @abstractmethod
    async def shutdown(self) -> None:
        """Shut down the node and its Player."""
        raise NotImplementedError

    @abstractmethod
    async def operate(self, round_num: int, **kwargs: Any) -> tuple:
        """Execute one node turn and return ``(TurnResult, pending_infos)``."""
        raise NotImplementedError

    @abstractmethod
    def receive_message(self, message: "Message") -> None:
        """Accept one routed message from the actor boundary."""
        raise NotImplementedError

    def receive_batch(self, messages: List["Message"]) -> None:
        """Accept messages from one batched delivery in order."""
        for message in messages:
            self.receive_message(message)

    @abstractmethod
    def receive_round_envelopes(self, envelopes: List[Any]) -> None:
        """Accept cross-round envelopes delivered at round start."""
        raise NotImplementedError

    @abstractmethod
    def set_topology(self, local_slice: Optional[Dict[str, Any]]) -> None:
        """Bind the node's local topology slice."""
        raise NotImplementedError

    @abstractmethod
    def set_peer_handles(self, handles: Dict[str, Any]) -> None:
        """Bind the local peer handles."""
        raise NotImplementedError

    @abstractmethod
    def set_active_senders(self, senders: List[str]) -> None:
        """Set the expected sender set for the current round."""
        raise NotImplementedError

    @abstractmethod
    def get_state_snapshot(self) -> Dict[str, Any]:
        """Return a readable state snapshot."""
        raise NotImplementedError

    @abstractmethod
    def save_state(self) -> Dict[str, Any]:
        """Return persistable Player state."""
        raise NotImplementedError

    @abstractmethod
    def load_state(self, state: Dict[str, Any]) -> None:
        """Restore Player state."""
        raise NotImplementedError

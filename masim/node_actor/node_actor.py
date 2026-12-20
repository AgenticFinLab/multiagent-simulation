"""Default NodeActor: Ray boundary plus Proxy ownership; delegates Node work."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Type, TYPE_CHECKING

from masim.node.base import NodeContext
from masim.node.node import Node
from masim.node_actor.base import BaseNodeActor
from masim.player.base import PlayerConfig
from masim.proxy.base import MonitoringConfig, SendReceiveConfig, StorageConfig
from masim.proxy.monitoring_proxy import MonitoringProxy
from masim.proxy.send_receive_proxy import SendReceiveProxy
from masim.proxy.storage_proxy import StorageProxy
from masim.topology.base import (
    DEFAULT_INPUT_PORT,
    DEFAULT_OUTPUT_PORT,
    NodeSpec,
    PortSpec,
)

if TYPE_CHECKING:
    from masim.player.base import BasePlayer, TurnResult


class NodeActor(BaseNodeActor):
    """Ray actor boundary for one topology node.

    NodeActor owns the actor-scoped proxies and the :class:`Node` runtime. It
    does not make readiness, mailbox, routing or decision choices itself.
    """

    def __init__(
        self,
        player_class: Type["BasePlayer"],
        player_config: PlayerConfig,
        node_actor_config: Optional[Dict[str, Any]] = None,
        node_spec: Optional[NodeSpec] = None,
    ) -> None:
        """Initialize the actor boundary from Player configuration and an optional NodeSpec."""
        super().__init__(player_class, player_config, node_actor_config, node_spec)
        self._legacy_node_spec = node_spec
        self.node_spec = node_spec or self._make_legacy_spec(player_class, player_config)
        self.operate_start_time: Optional[float] = None

    @staticmethod
    def _make_legacy_spec(
        player_class: Type["BasePlayer"],
        player_config: PlayerConfig,
    ) -> NodeSpec:
        """Build a default-port NodeSpec for callers that bypass compilation."""
        return NodeSpec(
            id=player_config.identity,
            name=player_config.name,
            player_ref=player_config.identity,
            player_class=getattr(player_class, "__module__", "") + "." + player_class.__name__,
            player_config={},
            node_actor_config={},
            input_ports=(PortSpec(id=DEFAULT_INPUT_PORT),),
            output_ports=(PortSpec(id=DEFAULT_OUTPUT_PORT),),
        )

    async def initialize(self) -> None:
        """Initialize proxies, Node and its Player."""
        if self.is_initialized:
            return

        proxy_config = self.config["proxy"]
        storage_record_path = proxy_config["storage"]["record_path"]
        if "extras" not in self.player_config.__dict__:
            self.player_config.extras = {}
        self.player_config.extras["record_path"] = storage_record_path

        self.storage = StorageProxy(
            StorageConfig(**proxy_config["storage"]), owner=self
        )
        self.monitoring = MonitoringProxy(
            MonitoringConfig(**proxy_config["monitoring"]), owner=self
        )
        self.message_proxy = SendReceiveProxy(
            SendReceiveConfig(**proxy_config["communication"]), owner=self
        )
        for proxy in (self.storage, self.monitoring, self.message_proxy):
            await proxy.initialize()

        self.player = self.player_class(self.player_config)
        context = NodeContext(
            node_id=self.node_spec.id,
            storage=self.storage,
            monitoring=self.monitoring,
            seed=self.player_config.extras.get("seed"),
        )
        self.node = Node(
            spec=self.node_spec,
            player=self.player,
            context=context,
            mailbox=self.message_proxy,
        )
        await self.node.initialize()
        self.is_initialized = True

    async def shutdown(self) -> None:
        """Shut down the Node/Player, then flush actor-scoped proxies."""
        if self.node is None:
            return
        await self.node.shutdown()

        step_count = self.player.state.step_count if self.player else 0
        if self.monitoring is not None:
            await self.monitoring.log_event(
                "player_shutdown",
                {"player_id": self.identity, "steps_completed": step_count},
            )
        for proxy in (self.monitoring, self.storage, self.message_proxy):
            if proxy is not None:
                await proxy.shutdown()

    async def operate(self, round_num: int, **kwargs: Any) -> "tuple[TurnResult, List[Dict[str, Any]]]":
        """Delegate one turn to the Node runtime."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        return await self.node.operate(round_num, **kwargs)

    def receive_message(self, message: Any) -> None:
        """Delegate message receipt to the Node runtime."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        self.node.receive_message(message)

    def set_topology(self, local_slice: Optional[Dict[str, Any]]) -> None:
        """Bind the local topology slice on the Node runtime."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        self.node.set_topology(local_slice)

    def set_peer_handles(self, handles: Dict[str, Any]) -> None:
        """Bind peer handles on the Node runtime."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        self.node.set_peer_handles(handles)

    def set_active_senders(self, senders: List[str]) -> None:
        """Set the expected sender set for the current active-edge state."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        self.node.set_active_senders(senders)

    def receive_round_envelopes(self, envelopes: List[Any]) -> None:
        """Accept cross-round envelopes and hand them to the Node mailbox."""
        if self.node is None:
            raise RuntimeError("NodeActor is not initialized")
        self.node.receive_round_envelopes(envelopes)

    def get_state_snapshot(self) -> Dict[str, Any]:
        """Delegate state snapshot to the Node runtime."""
        if self.node is None:
            return {"player_id": self.identity, "initialized": False}
        return self.node.get_state_snapshot()

    def save_state(self) -> Dict[str, Any]:
        """Delegate state persistence to the Node runtime."""
        if self.node is None:
            return {}
        return self.node.save_state()

    def load_state(self, state: Dict[str, Any]) -> None:
        """Delegate state restoration to the Node runtime."""
        if self.node is not None:
            self.node.load_state(state)

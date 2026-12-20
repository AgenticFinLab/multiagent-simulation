"""Default Node runtime: ports, readiness and Player call orchestration."""

from __future__ import annotations

import time
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from masim.communication.json_channel import build_message_from_info
from masim.node.base import BaseNode, NodeContext, NodeState
from masim.player.base import Info
from masim.topology.base import NodeSpec, RoundEnvelope

if TYPE_CHECKING:
    from masim.communication.base import Message
    from masim.player.base import BasePlayer, TurnResult


class Node(BaseNode):
    """Runtime node that owns a Player and its port-facing responsibility.

    The Node is the only object that checks readiness, moves inbound Info to
    the Player, collects outbound Info and invokes monitoring/recording through
    its NodeContext. The Player remains the decision core.
    """

    def __init__(
        self,
        spec: NodeSpec,
        player: "BasePlayer",
        context: NodeContext,
        mailbox: Any,
    ) -> None:
        """Bind the Node runtime to its Player, context and mailbox state."""
        self.spec: NodeSpec = spec
        self.player: "BasePlayer" = player
        self.context: NodeContext = context
        self.state: NodeState = NodeState(node_id=spec.id, mailbox=mailbox)

    async def initialize(self) -> None:
        """Initialize the Player once the actor has built proxies."""
        await self.player.initialize()

    async def shutdown(self) -> None:
        """Shut down the Player."""
        await self.player.shutdown()

    def set_topology(self, local_slice: Optional[Dict[str, Any]]) -> None:
        """Bind the node's local topology slice and expected senders."""
        if not local_slice:
            self.state.topology_targets = []
            self.state.expected_senders = set()
        else:
            self.state.topology_targets = list(local_slice["targets"])
            self.state.expected_senders = set(local_slice["senders"])
        self.state.topology_initialized = True

        # Keep the legacy Player fields in sync for adapter compatibility.
        self.player.topology_targets = list(self.state.topology_targets)
        self.player.expected_senders = set(self.state.expected_senders)

    def set_peer_handles(self, handles: Dict[str, Any]) -> None:
        """Bind only handles that belong to the local topology slice."""
        if not self.state.topology_initialized:
            self.state.peer_handles = {}
            return
        self.state.peer_handles = {
            target_id: handles[target_id]
            for target_id in self.state.topology_targets
            if target_id in handles
        }

    def set_active_senders(self, senders: List[str]) -> None:
        """Set the expected sender set for the current round.

        The Simulator calls this when TopologyController's active-edge decision
        differs from the static topology slice.
        """
        self.state.expected_senders = set(senders)
        self.player.expected_senders = set(senders)

    def receive_message(self, message: "Message") -> None:
        """Record an inbound message and queue it in the node mailbox."""
        message_round = (message.extras or {}).get("round_num")
        if message_round is None:
            message_round = self.state.current_round
        self.context.record_message(message_round, message, direction="received")
        self.state.mailbox.handle_incoming(message)

    def receive_round_envelopes(self, envelopes: List[RoundEnvelope]) -> None:
        """Record and queue cross-round envelopes for this node."""
        for envelope in envelopes:
            if envelope.target.node_id != self.state.node_id:
                raise ValueError(
                    f"RoundEnvelope {envelope.envelope_id!r} targets "
                    f"{envelope.target.node_id!r}, not {self.state.node_id!r}"
                )
            info = Info(
                payload=envelope.payload,
                content_type="round_envelope",
                extras={
                    "round_num": envelope.round_num,
                    "envelope_id": envelope.envelope_id,
                    "source_node": envelope.source.node_id,
                    "source_port": envelope.source.port_id,
                    "target_port": envelope.target.port_id,
                    "cross_round": True,
                },
                sender_id=envelope.source.node_id,
            )
            message = build_message_from_info(
                info=info,
                sender_id=envelope.source.node_id,
                target_id=envelope.target.node_id,
                round_num=envelope.round_num,
            )
            self.context.record_message(
                envelope.round_num, message, direction="round_envelope"
            )
            self.state.mailbox.handle_incoming(message)

    def _is_ready(self, round_num: int, **kwargs: Any) -> bool:
        """Check required-sender readiness using NodeState, not Player state."""
        level = kwargs.get("level", 0)
        bootstrap = bool(kwargs.get("bootstrap", False))
        if level == 0 and (bootstrap or round_num == 1):
            return True
        if not self.state.expected_senders:
            return True
        received_senders = self.state.mailbox.get_received_senders(
            include_cross_round=False
        )
        return self.state.expected_senders.issubset(received_senders)

    async def operate(self, round_num: int, **kwargs: Any) -> tuple["TurnResult", List[Dict[str, Any]]]:
        """Execute one turn: readiness, input delivery, Player call, recording."""
        self.state.current_round = round_num
        await self.context.start_timer("operate_duration")

        if not self._is_ready(round_num, **kwargs):
            raise RuntimeError(
                f"Node {self.state.node_id!r} is not ready at round {round_num}: "
                f"expected={sorted(self.state.expected_senders)}, "
                f"received={sorted(self.state.mailbox.get_received_senders())}"
            )

        received_infos = self.state.mailbox.get_received_infos()
        for info in received_infos:
            self.player.receive_info(info)

        turn_result = await self.player.turn(round_num, **kwargs)

        pending = self.player.pending_info.copy()
        self.player.pending_info.clear()
        for info in pending:
            self.state.mailbox.enqueue_info(info)

        self.context.record_turn_result(round_num, turn_result)
        duration = await self.context.stop_timer("operate_duration")
        await self.context.record_metric(
            "operate_completed",
            {
                "player_id": self.state.node_id,
                "round_num": round_num,
                "duration_ms": duration,
            },
        )

        return turn_result, self._collect_pending_infos_local()

    def _collect_pending_infos_local(self) -> List[Dict[str, Any]]:
        """Collect outbound Info units for the Simulator dispatch phase."""
        if not self.state.topology_initialized:
            return []
        infos = self.state.mailbox.dequeue_infos()
        targets = list(self.state.topology_targets)
        result: List[Dict[str, Any]] = []
        for info in infos:
            result.append(
                {
                    "info": info,
                    "sender_id": self.state.node_id,
                    "target_ids": targets,
                    "round_num": self.state.current_round,
                }
            )
        return result

    def get_state_snapshot(self) -> Dict[str, Any]:
        """Return a snapshot of the Player state."""
        if not self.player:
            return {"player_id": self.state.node_id, "initialized": False}
        state = self.player.state
        return {
            "player_id": self.state.node_id,
            "initialized": True,
            "turn_count": state.turn_count,
            "step_count": state.step_count,
            "turn_metrics": state.get_turn_metrics(),
            "step_metrics": state.get_step_metrics(),
            "custom_state": state.custom_state,
        }

    def save_state(self) -> Dict[str, Any]:
        """Return persistable Player state."""
        if not self.player:
            return {}
        return self.player.save_state()

    def load_state(self, state: Dict[str, Any]) -> None:
        """Restore Player state."""
        if self.player:
            self.player.load_state(state)

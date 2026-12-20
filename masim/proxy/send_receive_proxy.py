"""Send/receive mailbox proxy for NodeState."""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional

from masim.communication.base import Message
from masim.player.base import Info
from masim.proxy.base import BaseProxy, OwnerType, SendReceiveConfig


class SendReceiveProxy(BaseProxy):
    """Mailbox proxy for ``NodeState``.

    The NodeActor owns the instance; Node calls it through
    ``NodeState.mailbox``. It never talks to the CommunicationChannel or to
    the Simulator.

    Core methods:
        - enqueue_info(info): Node queues outbound Info after Player.turn().
        - dequeue_infos(): Node collects outbound Info for Simulator dispatch.
        - handle_incoming(message): Node receives a decoded Message and queues Info.
        - get_received_senders(): Node readiness reads current sender ids.
        - get_received_infos(): Node delivers queued Info to Player.receive_info().

    Cross-round RoundEnvelope Info units also enter this queue; their extras
    carry ``cross_round=True`` so Node readiness does not count them as current
    round senders.
    """

    def __init__(
        self,
        config: Optional[SendReceiveConfig] = None,
        owner: Optional[OwnerType] = None,
    ) -> None:
        """Initialize empty send and receive queues from SendReceiveConfig."""
        super().__init__(config or SendReceiveConfig(), owner)
        self.config: SendReceiveConfig = config or SendReceiveConfig()
        # Send queue: Info units waiting to be dispatched by Simulator
        self.send_queue: List[Info] = []
        # Receive queue: Info units waiting to be delivered to Player
        self.receive_queue: List[Info] = []

    async def initialize(self) -> None:
        """Mark the message proxy as initialized."""
        self.is_initialized = True

    async def shutdown(self) -> None:
        """Clear both queues and mark the proxy uninitialized."""
        self.send_queue.clear()
        self.receive_queue.clear()
        self.is_initialized = False

    # =========================================================================
    #                    SEND METHODS (NodeActor → Simulator)
    # =========================================================================

    def enqueue_info(self, info: "Info") -> None:
        """
        Queue an Info unit for later dispatch by Simulator.

        Called by NodeActor after extracting Info units from Player.

        Args:
            info: The Info unit (player-layer content) to queue for sending
        """
        self.send_queue.append(info)

    def dequeue_infos(self) -> List["Info"]:
        """
        Dequeue all Info units queued for dispatch.

        Called by Node._collect_pending_infos_local() through NodeState.mailbox.
        Returns all queued Info units and clears the send queue.

        Returns:
            List of all queued Info units ready for channel encoding
        """
        result = self.send_queue.copy()
        self.send_queue.clear()
        return result

    # =========================================================================
    #                    RECEIVE METHODS (Simulator → Player)
    # =========================================================================

    def handle_incoming(self, message: Message) -> None:
        """
        Handle an incoming Message from Simulator.

        Called by Node.receive_message() for ordinary dispatch and by
        Node.receive_round_envelopes() for cross-round Info. It converts the
        Message to Info (sender_id, time_received) and queues it.

        Args:
            message: The proxy-layer Message received from another player
        """
        # Carry the routing metadata the sender stamped onto the Message into
        # the Info unit. ``build_message_from_info`` stores the logical round in
        # ``Message.extras["round_num"]``; without this merge the documented
        # feedback / same-level hook — "read info.extras['round_num'] to detect a
        # lagged message" — could never work, because only the *content*
        # envelope's extras used to be copied across.
        extras = dict(message.payload.get("extras") or {})
        message_round = (message.extras or {}).get("round_num")
        if message_round is not None:
            extras.setdefault("round_num", message_round)

        info = Info(
            payload=message.payload["content"],
            content_type=message.payload["content_type"],
            extras=extras,
            sender_id=message.sender_id,
            time_received=datetime.now().isoformat(),
        )
        self.receive_queue.append(info)

    def get_received_infos(self) -> List["Info"]:
        """
        Get all received Info units for Player.

        Called by NodeActor to retrieve Info units and deliver to Player.
        Returns all queued Info units and clears the receive queue.

        Returns:
            List of all received Info units (sender_id populated)
        """
        result = self.receive_queue.copy()
        self.receive_queue.clear()
        return result

    def has_received_infos(self) -> bool:
        """
        Check if there are Info units waiting to be delivered to Player.

        Returns:
            True if receive_queue is not empty
        """
        return len(self.receive_queue) > 0

    def get_received_senders(self, include_cross_round: bool = True) -> set:
        """Return the sender ids currently in the inbound queue.

        Args:
            include_cross_round: When false, exclude Info units that came from
                a RoundEnvelope. Cross-round data is additional input and must
                not satisfy a current-round expected sender by itself.

        Returns:
            Set of sender_id strings for queued inbound messages.
        """
        if include_cross_round:
            return {info.sender_id for info in self.receive_queue}
        return {
            info.sender_id
            for info in self.receive_queue
            if not (info.extras or {}).get("cross_round")
        }

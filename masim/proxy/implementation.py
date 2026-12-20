"""General Proxy Implementations for MASim Framework.

This module provides concrete proxy implementations:
    - SendReceiveProxy: Info send/receive queue management for NodeActor
    - StorageProxy: State checkpoint/restore using BlockBasedStoreManager
    - MonitoringProxy: Metrics and logging

Base classes and configs are in base.py; implementations are here.

Architecture (SendReceiveProxy):
    ┌─────────────────────────────────────────────────────────────────────────┐
    │  Proxy strictly owned by NodeActor - manages Info send/receive queues   │
    │  Proxy CANNOT access Channel (owned by Simulator)                      │
    ├─────────────────────────────────────────────────────────────────────────┤
    │                                                                         │
    │  SEND FLOW (Player → Simulator):                                        │
    │    Player.decide() → outbound_messages                                 │
    │    NodeActor extracts → proxy.enqueue_info(info)                         │
    │    Simulator → persona.message_proxy.dequeue_infos()                   │
    │    Simulator → channel.encode() → dispatch via ray.remote              │
    │                                                                         │
    │  RECEIVE FLOW (Simulator → Player):                                     │
    │    Simulator → persona.message_proxy.handle_incoming(message)          │
    │    Proxy converts Message → Info and queues in receive_queue           │
    │    NodeActor → proxy.get_received_senders() → player.is_received_ready() │
    │    NodeActor → proxy.get_received_infos() → player.receive_info()        │
    │                                                                         │
    └─────────────────────────────────────────────────────────────────────────┘
"""

import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from masim.communication.base import Message
from masim.proxy.base import (
    OwnerType,
    BaseProxy,
    SendReceiveConfig,
    StorageConfig,
    MonitoringConfig,
)
from masim.player.base import Info
from masim.utils.history import HistoryBuffer
from masim.utils.store_backend import BlockBasedStoreManager

if TYPE_CHECKING:
    pass


# =============================================================================
#                       COMMUNICATION PROXY
# =============================================================================


class SendReceiveProxy(BaseProxy):
    """
    Proxy for Info send/receive queue management - strictly owned by NodeActor.

    Architecture:
        Proxy owns Info queues but CANNOT access Channel (Simulator-owned).
        Simulator accesses proxy via persona.message_proxy.xxx().

    Core Methods:
        1. enqueue_info(info)        - Called by NodeActor to queue Info for dispatch
        2. dequeue_infos()           - Called by Simulator to collect all queued Info units
        3. handle_incoming(message)  - Called by Simulator to deliver incoming Message
        4. get_received_senders()    - Called by NodeActor to pass data to Player.is_received_ready()
        5. get_received_infos()      - Called by NodeActor to deliver Info units to Player

    Flow:
        SEND:    Player.decide() → NodeActor.enqueue_info() → Simulator.dequeue_infos()
        RECEIVE: Simulator.handle_incoming() → NodeActor checks player.is_received_ready()
                 → NodeActor.get_received_infos() → Player.receive_info()
    """

    def __init__(
        self,
        config: Optional[SendReceiveConfig] = None,
        owner: Optional[OwnerType] = None,
    ):
        super().__init__(config or SendReceiveConfig(), owner)
        self.config: SendReceiveConfig = config or SendReceiveConfig()
        # Send queue: Info units waiting to be dispatched by Simulator
        self.send_queue: List[Info] = []
        # Receive queue: Info units waiting to be delivered to Player
        self.receive_queue: List[Info] = []

    async def initialize(self) -> None:
        self.is_initialized = True

    async def shutdown(self) -> None:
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

        Called by Simulator via persona.message_proxy.dequeue_infos().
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

        Called by Simulator via persona.message_proxy.handle_incoming().
        Converts Message → Info (populates sender_id + time_received) and queues.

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


# =============================================================================
#                          STORAGE PROXY
# =============================================================================


class StorageProxy(BaseProxy):
    """Proxy for state persistence using BlockBasedStoreManager."""

    def __init__(
        self,
        config: StorageConfig,
        owner: Optional[OwnerType] = None,
    ):
        super().__init__(config, owner)
        self.config: StorageConfig = config
        self._message_stores: Dict[str, BlockBasedStoreManager] = {}
        self._turn_stores: Dict[str, BlockBasedStoreManager] = {}
        # Monotonic per-(kind, player) record sequence.
        #
        # ``BlockBasedStoreManager`` keys block JSON by the record's
        # ``savename``, and its documented contract is that key uniqueness
        # decides "add" versus "update".  The previous key embedded a
        # second-resolution wall-clock stamp, so every message a busy player
        # received within the same second of the same round collapsed onto one
        # key and silently overwrote the earlier records (a coordinator with
        # 10 inbound orders/round persisted 1).
        #
        # A per-round ordinal makes every key unique by construction and - as a
        # bonus - makes the persisted ordering identical to the dispatch order
        # instead of depending on wall-clock resolution.
        self._record_seq: Dict[str, int] = {}

    def _next_record_seq(self, kind: str, player_id: str, round_num: int) -> int:
        """Return the next 1-based record ordinal for one player's round.

        Keyed by ``(kind, player, round)`` so the persisted key mirrors the
        channel store's ``msg_rRRRRRR_SSSSSS`` shape: the round prefix plus an
        ordinal that restarts each round.
        """
        key = f"{kind}:{player_id}:{round_num}"
        self._record_seq[key] = self._record_seq.get(key, 0) + 1
        return self._record_seq[key]

    def _get_base_path(self, player_id: str) -> str:
        """Get base path for player storage: {record_path}/{player_id}"""
        return os.path.join(self.config.record_path, player_id)

    def _get_message_store(self, player_id: str) -> BlockBasedStoreManager:
        """Get or create message store for player."""
        if player_id not in self._message_stores:
            msg_dir = os.path.join(self._get_base_path(player_id), "messages")
            os.makedirs(msg_dir, exist_ok=True)
            self._message_stores[player_id] = BlockBasedStoreManager(
                folder=msg_dir,
                file_format="json",
                block_size=self.config.turn_block_size,
            )
        return self._message_stores[player_id]

    def _get_turn_store(self, player_id: str) -> BlockBasedStoreManager:
        """Get or create turn store for player."""
        if player_id not in self._turn_stores:
            turn_dir = os.path.join(self._get_base_path(player_id), "turns")
            os.makedirs(turn_dir, exist_ok=True)
            self._turn_stores[player_id] = BlockBasedStoreManager(
                folder=turn_dir,
                file_format="json",
                block_size=self.config.turn_block_size,
            )
        return self._turn_stores[player_id]

    def record_message(
        self, player_id: str, round_num: int, message: Any, direction: str
    ) -> None:
        """Record a message using BlockBasedStoreManager."""
        if not self.config.record_rounds:
            return

        serialized_message = (
            message.to_dict() if hasattr(message, "to_dict") else message
        )

        timestamp = datetime.now()
        record = {
            "round_num": round_num,
            "direction": direction,
            "timestamp": timestamp.isoformat(),
            "message": serialized_message,
        }
        # Format: msg_r{round:06d}_{seq:06d}
        # e.g. msg_r000001_000007 — round prefix plus a per-round ordinal, so
        # the key is collision-free within a run and across a resumed run in
        # the same directory. The wall-clock time is preserved inside
        # ``record["timestamp"]``.
        seq = self._next_record_seq("message", player_id, round_num)
        savename = f"msg_r{round_num:06d}_{seq:06d}"
        self._get_message_store(player_id).save(savename=savename, data=record)

    def record_turn_result(
        self, player_id: str, round_num: int, turn_result: Any
    ) -> None:
        """Record turn result using BlockBasedStoreManager."""
        if not self.config.record_rounds:
            return
        serialized_result = (
            turn_result.to_dict() if hasattr(turn_result, "to_dict") else turn_result
        )
        timestamp = datetime.now()
        record = {
            "round_num": round_num,
            "timestamp": timestamp.isoformat(),
            "turn_result": serialized_result,
        }
        # Format: turn_r{round:06d}_{seq:06d} — see ``record_message`` for why
        # the ordinal replaced the wall-clock stamp (key collisions silently
        # overwrote records).
        seq = self._next_record_seq("turn", player_id, round_num)
        savename = f"turn_r{round_num:06d}_{seq:06d}"
        self._get_turn_store(player_id).save(savename=savename, data=record)

    async def initialize(self) -> None:
        self.is_initialized = True

    async def shutdown(self) -> None:
        """Release the per-player record stores.

        ``BlockBasedStoreManager.save()`` is write-through — it rewrites the
        active block file and its index on every call — so there is nothing to
        flush here.  (The previous implementation called ``store.flush()``,
        which does not exist on that class; the resulting ``AttributeError``
        was never observed only because no caller invoked this method.)
        Buffered *player-side* time series are flushed by
        ``GeneralPlayer.shutdown()``, which owns the ``HistoryBuffer`` objects.
        """
        self._message_stores.clear()
        self._turn_stores.clear()
        self.is_initialized = False


# =============================================================================
#                          RESOURCE PROXY  (removed)
# =============================================================================
#
# The former ``ResourceProxy`` class (MCP connection stub) lived here but was
# never wired: it was instantiated on every NodeActor but nothing ever
# read ``persona.resource``.  The class body only returned placeholder dicts,
# so removing it eliminates dead code without changing any observable
# behaviour.  The matching ``ResourceConfig`` dataclass was likewise removed
# from ``proxy/base.py`` (and the ``ProxyType.RESOURCE`` enum entry retained
# as a reserved slot for future MCP integration).
#
# Config-side impact: existing ``persona.yml`` files may still contain a
# ``resource:`` block; it is now ignored by ``NodeActor._setup_proxies``.


# =============================================================================
#                        MONITORING PROXY
# =============================================================================


class MonitoringProxy(BaseProxy):
    """
    Proxy for metrics collection and structured logging.

    Uses HistoryBuffer for memory-efficient hot/cold storage:
    - Hot: Recent entries in memory (deque, fast access)
    - Cold: Historical entries on disk (BlockBasedStoreManager)

    ┌─────────────────────────────────────────────────────────────────────┐
    │  ┌─────────────────┐           ┌─────────────────────────────────┐  │
    │  │  Hot (deque)    │  overflow │   Cold (BlockBasedStoreManager) │  │
    │  │  maxlen=N       │ ───────►  │   (JSON blocks on disk)         │  │
    │  └─────────────────┘           └─────────────────────────────────┘  │
    │                                                                      │
    │  API:                                                                │
    │  - get_metrics()     → recent (hot only, fast)                      │
    │  - get_all_metrics() → complete history (hot + cold)                │
    └─────────────────────────────────────────────────────────────────────┘
    """

    def __init__(
        self,
        config: Optional[MonitoringConfig] = None,
        owner: Optional[OwnerType] = None,
    ):
        super().__init__(config or MonitoringConfig(), owner)
        self.config: MonitoringConfig = config or MonitoringConfig()

        # Initialize HistoryBuffer storage (record_path must be set in config)
        entry_limit = self.config.monitor_hot_limit
        record_path = self.config.record_path

        metrics_dir = os.path.join(record_path, "metrics")
        events_dir = os.path.join(record_path, "events")
        self._metrics: HistoryBuffer = HistoryBuffer(
            folder=metrics_dir, entry_limit=entry_limit
        )
        self._events: HistoryBuffer = HistoryBuffer(
            folder=events_dir, entry_limit=entry_limit
        )

        self._timers: Dict[str, float] = {}

    async def initialize(self) -> None:
        self.is_initialized = True

    async def shutdown(self) -> None:
        self._metrics.flush()
        self._events.flush()
        self.is_initialized = False

    async def record_metric(
        self, name: str, value: Any, tags: Optional[Dict[str, str]] = None
    ) -> None:
        """Record a metric (fire-and-forget, never fails)."""
        self._metrics.append(
            {
                "name": name,
                "value": value,
                "tags": tags or {},
                "entity_id": self.owner_id,
                "timestamp": datetime.now().isoformat(),
            }
        )

    async def log_event(
        self, event_type: str, data: Dict[str, Any], level: str = "INFO"
    ) -> None:
        """Log a structured event (fire-and-forget, never fails)."""
        self._events.append(
            {
                "event_type": event_type,
                "data": data,
                "level": level,
                "entity_id": self.owner_id,
                "timestamp": datetime.now().isoformat(),
            }
        )

    async def start_timer(self, name: str) -> None:
        """Start a named timer for measuring operation duration."""
        self._timers[name] = time.time()

    async def stop_timer(self, name: str) -> float:
        """Stop a timer and return duration in milliseconds."""
        if name not in self._timers:
            return 0.0

        duration_ms = (time.time() - self._timers.pop(name)) * 1000
        await self.record_metric(f"timer_{name}", duration_ms, {"unit": "ms"})
        return duration_ms

    async def get_metrics(
        self, name_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get recorded metrics (recent, from hot storage)."""
        result = list(self._metrics.hot)
        if name_filter:
            result = [m for m in result if m["name"].startswith(name_filter)]
        return result

    async def get_events(
        self, event_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get recorded events (recent, from hot storage)."""
        result = list(self._events.hot)
        if event_type:
            result = [e for e in result if e["event_type"] == event_type]
        return result

    async def get_all_metrics(self) -> List[Dict[str, Any]]:
        """Get ALL recorded metrics (hot + cold). Use sparingly."""
        return self._metrics.get_all()

    async def get_all_events(self) -> List[Dict[str, Any]]:
        """Get ALL recorded events (hot + cold). Use sparingly."""
        return self._events.get_all()


# =============================================================================
#                       PUBLIC API
# =============================================================================

__all__ = [
    "SendReceiveProxy",
    "StorageProxy",
    "MonitoringProxy",
]

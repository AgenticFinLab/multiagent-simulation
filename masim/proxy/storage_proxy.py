"""Storage proxy: message and turn records via BlockBasedStoreManager."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Any, Dict, Optional

from masim.proxy.base import BaseProxy, OwnerType, StorageConfig
from masim.utils.store_backend import BlockBasedStoreManager


class StorageProxy(BaseProxy):
    """StorageProxy: records messages and turn results through BlockBasedStoreManager."""

    def __init__(
        self,
        config: StorageConfig,
        owner: Optional[OwnerType] = None,
    ) -> None:
        """Initialize store caches and record counters from StorageConfig."""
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
        """Mark the storage proxy as initialized."""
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

"""Monitoring proxy: metrics and structured events via HistoryBuffer."""

from __future__ import annotations

import os
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

from masim.proxy.base import BaseProxy, MonitoringConfig, OwnerType
from masim.utils.history import HistoryBuffer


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
    ) -> None:
        """Initialize HistoryBuffers and timer state from MonitoringConfig."""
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
        """Mark the monitoring proxy as initialized."""
        self.is_initialized = True

    async def shutdown(self) -> None:
        """Flush both HistoryBuffers and mark the proxy uninitialized."""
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

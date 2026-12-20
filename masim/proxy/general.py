"""Backward-compatible re-export from the implementation module."""

from masim.proxy.implementation import (
    SendReceiveProxy,
    StorageProxy,
    MonitoringProxy,
)

__all__ = [
    "SendReceiveProxy",
    "StorageProxy",
    "MonitoringProxy",
]

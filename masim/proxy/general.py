"""Backward-compatible re-export from the descriptive proxy modules."""

from masim.proxy.send_receive_proxy import SendReceiveProxy
from masim.proxy.storage_proxy import StorageProxy
from masim.proxy.monitoring_proxy import MonitoringProxy

__all__ = [
    "SendReceiveProxy",
    "StorageProxy",
    "MonitoringProxy",
]

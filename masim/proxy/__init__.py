"""Public proxy API for actor-scoped infrastructure.

Exports BaseProxy and config contracts, plus SendReceiveProxy,
StorageProxy and MonitoringProxy from their concrete modules.
"""

from masim.proxy.base import (
    # Observable Entity Protocol
    ObservableEntity,
    # Error types
    ProxyError,
    ProxyNotInitializedError,
    ProxyOperationError,
    ProxyResult,
    # Base proxy types
    ProxyType,
    ProxyConfig,
    BaseProxy,
    OwnerType,
    # Config dataclasses
    SendReceiveConfig,
    StorageConfig,
    MonitoringConfig,
)

from masim.proxy.send_receive_proxy import SendReceiveProxy
from masim.proxy.storage_proxy import StorageProxy
from masim.proxy.monitoring_proxy import MonitoringProxy

__all__ = [
    # Observable Entity Protocol
    "ObservableEntity",
    # Error types
    "ProxyError",
    "ProxyNotInitializedError",
    "ProxyOperationError",
    "ProxyResult",
    # Base proxy types
    "ProxyType",
    "ProxyConfig",
    "BaseProxy",
    "OwnerType",
    # Communication proxy
    "SendReceiveConfig",
    "SendReceiveProxy",
    # Storage proxy
    "StorageConfig",
    "StorageProxy",
    # Monitoring proxy
    "MonitoringConfig",
    "MonitoringProxy",
]

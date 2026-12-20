"""Proxy contracts and configuration for actor-scoped infrastructure.

Defines ProxyType, the ProxyConfig dataclasses, ProxyResult, BaseProxy and
ObservableEntity. Concrete implementations live in send_receive_proxy.py,
storage_proxy.py and monitoring_proxy.py. NodeActor owns proxy instances;
Node uses NodeState.mailbox and NodeContext.
"""

import weakref
from abc import ABC, abstractmethod
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import (
    Any,
    Dict,
    Optional,
    Union,
    Protocol,
    runtime_checkable,
    TYPE_CHECKING,
)

# ---------------------------------------------------------------------------
# Message-layer types are OWNED by the communication layer. We only import
# `Message` here because BaseProxy.on_message() uses it as a type annotation;
# external consumers must import Message / MessageType / MessagePriority /
# PayloadType directly from masim.communication.base (this module no longer
# re-exports them).
# ---------------------------------------------------------------------------
from masim.communication.base import Message

# ---------------------------------------------------------------------------
# TYPE_CHECKING Block
# ---------------------------------------------------------------------------
# These imports are only for static type checking (mypy, IDE hints).
# At runtime, they are NOT imported to avoid circular dependencies.
#
# Why this pattern?
# - proxy/base.py needs to reference Player types for type hints
# - But player/base.py imports from proxy/base.py
# - Circular import at runtime would crash Python
# - TYPE_CHECKING is False at runtime, True during type checking
# ---------------------------------------------------------------------------
if TYPE_CHECKING:
    from masim.player.base import BasePlayer


# =============================================================================
#            OBSERVABLE ENTITY PROTOCOL (ACCESS CONTROL INTERFACE)
# =============================================================================
#
# This protocol defines the MINIMAL INTERFACE that proxy owners must implement.
# It serves as an ACCESS CONTROL mechanism - proxies can ONLY access these
# methods, not arbitrary owner internals.
#
# Key Design Decisions:
# 1. @runtime_checkable enables isinstance() checks at runtime
# 2. Protocol (not ABC) allows structural subtyping (duck typing)
# 3. Minimal interface - only methods proxies actually need
# =============================================================================


@runtime_checkable
class ObservableEntity(Protocol):
    """Structural protocol for objects that can own an infrastructure proxy.

        NodeActor is the current owner. BaseProxy only uses identity; the other
        members are legacy compatibility hooks and are not used by the Node
        mailbox path."""

    @property
    def identity(self) -> str:
        """
        Unique identifier for the entity.

        Used by:
            - All proxies for logging and tracking
            - Message routing (sender_id, recipient_id)
            - Checkpoint storage keys
            - Metrics tagging

        Returns:
            Unique string identifier (typically UUID or semantic ID)
        """
        ...

    def on_message(self, message: Message) -> None:
        """
        Callback invoked when a message arrives (SendReceiveProxy).

        This method is called by SendReceiveProxy when a message
        is delivered to this entity. The owner decides how to handle it.

        Args:
            message: The received Message object

        Note:
            This should NOT raise exceptions - failures should be
            handled internally to maintain fault isolation.
        """
        ...

    def save_state(self) -> Dict[str, Any]:
        """
        Return state that should be persisted (StorageProxy).

        Called by StorageProxy.checkpoint() to get the current state
        for persistence. The returned dict must be serializable.

        Returns:
            Dictionary of serializable state data

        Guidelines:
            - Include all state needed to restore entity behavior
            - Exclude transient caches that can be rebuilt
            - Exclude proxy references (not serializable)
            - Keep size reasonable for frequent checkpointing
        """
        ...

    def load_state(self, state: Dict[str, Any]) -> None:
        """
        Restore state from persisted data (StorageProxy).

        Called by StorageProxy.restore() to apply a previously
        checkpointed state. Must validate all required keys are present.

        Args:
            state: Dictionary of state data (from save_state())

        Note:
            State dict may be from older version - must validate keys explicitly
        """
        ...



# =============================================================================
#               PROXY ERROR TYPES (FAULT ISOLATION)
# =============================================================================
#
# These exception types are used internally within proxies. However, the
# preferred pattern is to return ProxyResult instead of raising exceptions,
# to maintain fault isolation.
#
# When to use exceptions vs ProxyResult:
# - ProxyResult: Normal operations that may fail (network, storage)
# - Exception: Programming errors that indicate bugs (should crash)
# =============================================================================


class ProxyError(Exception):
    """
    Base exception for proxy-related errors.

    This is the parent class for all proxy exceptions. Use specific
    subclasses for different error conditions.

    Note:
        Prefer returning ProxyResult over raising exceptions for
        operations that may legitimately fail (network, storage, etc.)
    """

    ...


class ProxyNotInitializedError(ProxyError):
    """
    Raised when proxy operation is attempted before initialization.

    This indicates a programming error - the caller should have
    called initialize() before using the proxy.

    Example:
        proxy = StorageProxy(config)
        # BUG: Should call await proxy.initialize() first!
        await proxy.checkpoint()  # Raises ProxyNotInitializedError
    """

    ...


class ProxyOperationError(ProxyError):
    """
    Raised when a proxy operation fails (non-fatal).

    This indicates an operation failure that should be handled by
    the caller. Includes an error_code for programmatic handling.

    Attributes:
        error_code: Machine-readable error code (e.g., "NOT_FOUND")
        message: Human-readable error description
    """

    def __init__(self, message: str, error_code: str = "UNKNOWN") -> None:
        """Initialize the error with a message and an error code."""
        super().__init__(message)
        self.error_code = error_code


@dataclass
class ProxyResult:
    """Optional result wrapper for proxy operations.

        Current concrete proxies return values directly; this dataclass remains
        for callers that want a success/error envelope."""

    success: bool
    data: Any = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None

    @classmethod
    def ok(cls, data: Any = None) -> "ProxyResult":
        """
        Create a successful result.

        Args:
            data: The result data to return

        Returns:
            ProxyResult with success=True and data set

        Example:
            return ProxyResult.ok(checkpoint_id)
        """
        return cls(success=True, data=data)

    @classmethod
    def fail(cls, error_code: str, message: str) -> "ProxyResult":
        """
        Create a failure result.

        Args:
            error_code: Machine-readable code (e.g., "NOT_FOUND", "TIMEOUT")
            message: Human-readable description

        Returns:
            ProxyResult with success=False and error info

        Example:
            return ProxyResult.fail("NOT_FOUND", f"Checkpoint {id} not found")
        """
        return cls(success=False, error_code=error_code, error_message=message)


# =============================================================================
#                          BASE PROXY TYPES
# =============================================================================


class ProxyType(Enum):
    """Infrastructure categories for proxies.

        COMMUNICATION, STORAGE and OBSERVABILITY have concrete proxies. RESOURCE
        is a reserved enum value only."""

    # Message routing and delivery
    COMMUNICATION = auto()
    # Record persistence
    STORAGE = auto()
    # Reserved only; no proxy implementation
    RESOURCE = auto()
    # Metrics and structured logging
    OBSERVABILITY = auto()


@dataclass
class ProxyConfig:
    """
    Base configuration for all proxy types.

    This dataclass holds common configuration that applies to all proxies.
    Specific proxy types extend this with additional settings.

    Attributes:
        proxy_type: The type of proxy (COMMUNICATION, STORAGE, etc.)
        backend: Implementation backend ("ray", "grpc", "memory", etc.)
        retry_policy: Configuration for retry behavior on failures
        extras: Additional backend-specific configuration

    Retry Policy Keys:
        - max_retries: Maximum number of retry attempts (default: 3)
        - retry_delay_ms: Initial delay between retries (default: 100ms)
        - exponential_backoff: Whether to double delay each retry (default: True)

    Example:
        config = ProxyConfig(
            proxy_type=ProxyType.STORAGE,
            backend="redis",
            retry_policy={"max_retries": 5, "retry_delay_ms": 200},
            extras={"redis_url": "redis://localhost:6379"}
        )
    """

    proxy_type: ProxyType
    # Default to Ray-native implementation
    backend: str = "ray"
    retry_policy: Dict[str, Any] = field(
        default_factory=lambda: {
            "max_retries": 3,
            "retry_delay_ms": 100,
            "exponential_backoff": True,
        }
    )
    extras: Dict[str, Any] = field(default_factory=dict)


# Type alias for owner entities
# All owners are Players (regular or coordinator role)
OwnerType = Union["BasePlayer", ObservableEntity]


class BaseProxy(ABC):
    """Abstract base for actor-scoped infrastructure proxies.

        Subclasses implement initialize() and shutdown(). A proxy holds a weak
        reference to its owner (NodeActor) and its config. Concrete proxy methods
        return values directly; ProxyResult remains available for optional use."""

    def __init__(
        self,
        config: ProxyConfig,
        owner: Optional[OwnerType] = None,
    ) -> None:
        """
        Initialize the base proxy.

        Args:
            config: Configuration for this proxy type
            owner: Optional owner entity (can be set later via set_owner())

        Note:
            Owner can be None initially. Use set_owner() to attach later.
            This enables factory-created proxies to be attached after creation.
        """
        # Store configuration
        self.config = config
        self.proxy_type = config.proxy_type

        # Lifecycle flag - set to True by initialize()
        self.is_initialized: bool = False

        # =====================================================================
        # WEAK REFERENCE to owner
        # =====================================================================
        # We use weakref.ref() to avoid circular reference between owner and
        # proxy. This allows the owner to be garbage collected normally.
        #
        # If owner is GC'd, self.owner_ref() will return None instead of
        # raising an error. Proxy operations should handle this gracefully.
        # =====================================================================
        self.owner_ref: Optional[weakref.ref] = None
        if owner is not None:
            self.owner_ref = weakref.ref(owner)

    def get_owner(self) -> Optional[OwnerType]:
        """
        Get the owner entity via weak reference.

        Returns None if:
            - No owner was ever set (owner_ref is None)
            - Owner has been garbage collected (weak ref returns None)
        """
        if self.owner_ref is None:
            return None
        # Returns None if the owner has been garbage collected.
        return self.owner_ref()

    def set_owner(self, owner: OwnerType) -> None:
        """
        Set or update the owner reference.

        This is called by the owner's attach_*_proxy() method to establish
        the bidirectional relationship. The proxy stores a WEAK reference
        to prevent circular dependency.

        Args:
            owner: The entity that owns this proxy

        Example:
            # In Player.attach_storage_proxy():
            def attach_storage_proxy(self, proxy: StorageProxy) -> None:
                self._storage_proxy = proxy  # Player holds strong ref
                proxy.set_owner(self)        # Proxy holds weak ref
        """
        self.owner_ref = weakref.ref(owner)

    @property
    def owner_id(self) -> Optional[str]:
        """
        Get the owner's identity if available.

        Convenience property that safely retrieves the owner's identity
        for logging, metrics tagging, and storage keys.

        Returns:
            Owner's identity string, or None if owner unavailable
        """
        owner = self.get_owner()
        return owner.identity if owner else None

    @abstractmethod
    async def initialize(self) -> None:
        """
        Initialize proxy resources.

        Called once before the proxy is used. Subclasses should:
            - Establish connections (network, database)
            - Initialize caches
            - Set is_initialized = True

        Raises:
            ProxyNotInitializedError: If initialization fails
        """
        raise NotImplementedError

    @abstractmethod
    async def shutdown(self) -> None:
        """
        Shutdown proxy and release resources.

        Called when the owner is shutting down. Subclasses should:
            - Close connections
            - Flush pending data (metrics, logs)
            - Release memory
            - Set is_initialized = False

        Note:
            Should NOT raise exceptions - log errors instead
        """
        raise NotImplementedError


# =============================================================================
#                         COMMUNICATION PROXY
# =============================================================================
#
# SendReceiveProxy handles Info send/receive queue management for NodeActor.
# It provides a unified interface for point-to-point and broadcast messaging.
#
# Key Design:
# - Decouples message production from consumption
# - Supports async callbacks for real-time message handling
# - Fault isolation via ProxyResult returns
# =============================================================================


@dataclass
class SendReceiveConfig(ProxyConfig):
    """
    Configuration for SendReceiveProxy.

    Extends ProxyConfig with communication-specific settings.

    Attributes:
        proxy_type: Fixed to COMMUNICATION (auto-set, not user-configurable)
        message_timeout_ms: Timeout for message delivery (default: 5000ms)
        enable_compression: Whether to compress large messages (default: True)
        max_message_size_bytes: Maximum message size (default: 10MB)
        record_path: Directory for message recording (default: None)
        is_record_messages: Whether to record sent messages (default: True)

    Example:
        config = SendReceiveConfig(
            message_timeout_ms=10000,  # 10 second timeout
            enable_compression=True,
            max_message_size_bytes=50 * 1024 * 1024,  # 50MB
            record_path="/path/to/records",
            is_record_messages=True
        )
    """

    # proxy_type is auto-set, not provided by user
    proxy_type: ProxyType = field(default=ProxyType.COMMUNICATION, init=False)
    message_timeout_ms: int = 5000
    enable_compression: bool = True
    max_message_size_bytes: int = 10 * 1024 * 1024
    record_path: Optional[str] = None
    is_record_messages: bool = True


# =============================================================================
#                            STORAGE PROXY
# =============================================================================
#
# StorageProxy writes message and turn records through BlockBasedStoreManager.
# checkpoint_dir is reserved; no checkpoint/restore call chain exists.
# =============================================================================


@dataclass
class StorageConfig(ProxyConfig):
    """Configuration for StorageProxy record persistence.

        Attributes:
            checkpoint_dir: Reserved path; no checkpoint/restore caller exists.
            record_path: Root directory for message and turn record blocks.
            record_rounds: Whether turn records are written.
            turn_block_size: Entries per block file.
        """

    proxy_type: ProxyType = field(default=ProxyType.STORAGE, init=False)
    checkpoint_dir: Optional[str] = None
    record_path: Optional[str] = None
    record_rounds: bool = True
    # Entries per block file written to disk (turns/ and messages/)
    turn_block_size: int = 3


# =============================================================================
#                           RESOURCE PROXY  (removed)
# =============================================================================
#
# ResourceConfig and ResourceProxy were removed. ProxyType.RESOURCE remains
# only as a reserved enum slot.



# =============================================================================
#                        OBSERVABILITY PROXY
# =============================================================================
#
# MonitoringProxy records metrics, events and timers through HistoryBuffer.
# It does not affect decision or routing logic.
# =============================================================================


@dataclass
class MonitoringConfig(ProxyConfig):
    """
    Configuration for MonitoringProxy.

    Attributes:
        proxy_type: Fixed to OBSERVABILITY
        record_path: Directory for HistoryBuffer persistence (REQUIRED)
        monitor_hot_limit: Max entries kept in hot memory before spilling to disk

    Example:
        config = MonitoringConfig(
            record_path="EXPERIMENT/Demo/monitoring",
            monitor_hot_limit=50
        )
    """

    proxy_type: ProxyType = field(default=ProxyType.OBSERVABILITY, init=False)
    record_path: str = ""
    # Max entries kept in hot memory before spilling to disk
    monitor_hot_limit: int = 3


# MonitoringProxy implementation is in monitoring_proxy.py
# This section contains only the MonitoringConfig dataclass above

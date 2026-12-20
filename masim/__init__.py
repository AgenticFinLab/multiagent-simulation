"""MASim: Multi-Agent Simulation Framework.

The vNext architecture has five layers:

1. Topology: compiled static nodes, ports, edges and execution levels.
2. Simulator: round/level loop plus runtime topology controllers.
3. NodeActor: Ray actor boundary owning a Node and actor-scoped proxies.
4. Node: node-facing runtime (readiness, mailbox, Player invocation).
5. Player: decision core inside a Node.

Infrastructure proxies remain actor-scoped services. Player does not touch
messages, proxied infrastructure, or topology. NodeActor is the only
Ray-addressable object in the runtime.

Usage:
    from masim import Topology, Node, NodeActor, Player, Proxy
"""



__version__ = "0.0.1"


def _install_lmbase_output_compatibility() -> None:
    """Let legacy scenarios read a modern InferOutput as ``outputs[0]``.

    Current lmbase releases return one InferOutput directly from ``run()``.
    Older MASim scenarios expect the former batch-shaped result.  Providing a
    read-only compatibility property here keeps both calling conventions
    working without duplicating version checks across every scenario.
    """
    try:
        from lmbase.inference.base import InferOutput
    except ImportError:
        return

    fields = getattr(InferOutput, "__dataclass_fields__", {})
    if "outputs" not in fields and not hasattr(InferOutput, "outputs"):
        setattr(InferOutput, "outputs", property(lambda output: [output]))


_install_lmbase_output_compatibility()

# Player module
from masim.player import (
    PayloadType,
    ActionStatus,
    Action,
    LocalObservation,
    Observation,
    Info,
    StepResult,
    TurnResult,
    PlayerConfig,
    PlayerState,
    BasePlayer,
    GeneralPlayer,
)

# Communication module (message + channel wire layer)
from masim.communication import (
    Message,
    MessageType,
    MessagePriority,
    SimPacket,
    CommunicationChannel,
    GeneralCommunicationChannel,
    build_message_from_info,
)

# Proxy module (infrastructure proxy layer)
from masim.proxy import (
    ProxyType,
    ProxyConfig,
    BaseProxy,
    SendReceiveConfig,
    SendReceiveProxy,
    StorageConfig,
    StorageProxy,
    MonitoringConfig,
    MonitoringProxy,
)

# Simulator module
from masim.simulator import (
    SimulatorStatus,
    RoundPhase,
    ExecutionClock,
    SimulationConfig,
    BaseSimulator,
)

# Node / NodeActor layer
from masim.node import BaseNode, Node, NodeContext, NodeState
from masim.node_actor import BaseNodeActor, NodeActor

# Compatibility aliases for the former NodeActor naming
from masim.persona import BaseNodeActor, NodeActor

# Topology module
from masim.topology import (
    ControllerSpec,
    EdgeSpec,
    NodePortRef,
    NodeSpec,
    PortSpec,
    RoundEnvelope,
    RoundEnvelopeRoute,
    RoundSpec,
    RoundTransition,
    RoundTransitionController,
    Topology,
    TopologyControlState,
    TopologyController,
    TopologyDecision,
    TopologyError,
    compile_topology,
)

# Utils module
from masim.utils import (
    load_config,
    validate_config,
    build_connection_matrix,
)

__all__ = [
    "__version__",
    # Player types
    "PayloadType",
    "ActionStatus",
    "Action",
    "LocalObservation",
    "Observation",
    "Info",
    "StepResult",
    "TurnResult",
    "PlayerConfig",
    "PlayerState",
    "BasePlayer",
    "GeneralPlayer",
    # Communication types (message + channel wire layer)
    "Message",
    "MessageType",
    "MessagePriority",
    "SimPacket",
    "CommunicationChannel",
    "GeneralCommunicationChannel",
    "build_message_from_info",
    # Proxy types (infrastructure proxy layer)
    "ProxyType",
    "ProxyConfig",
    "BaseProxy",
    "SendReceiveConfig",
    "SendReceiveProxy",
    "StorageConfig",
    "StorageProxy",
    "MonitoringConfig",
    "MonitoringProxy",
    # Simulator types
    "SimulatorStatus",
    "RoundPhase",
    "ExecutionClock",
    "SimulationConfig",
    "BaseSimulator",
    # Node / NodeActor types
    "BaseNode",
    "Node",
    "NodeContext",
    "NodeState",
    "BaseNodeActor",
    "NodeActor",
    # Topology types
    "ControllerSpec",
    "EdgeSpec",
    "NodePortRef",
    "NodeSpec",
    "PortSpec",
    "RoundEnvelope",
    "RoundEnvelopeRoute",
    "RoundSpec",
    "RoundTransition",
    "RoundTransitionController",
    "Topology",
    "TopologyControlState",
    "TopologyController",
    "TopologyDecision",
    "TopologyError",
    "compile_topology",
    # Compatibility aliases
    "BaseNodeActor",
    "NodeActor",
    # Utils
    "load_config",
    "validate_config",
    "build_connection_matrix",
]

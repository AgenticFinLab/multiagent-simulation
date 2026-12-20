"""Topology contracts and compiled data structures.

The topology layer is the single static description of a simulation graph.
It answers which nodes exist, how their ports are connected, which execution
levels the graph has, and which controllers govern runtime decisions.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from masim.utils.topology_graph import TopologyGraph

DEFAULT_INPUT_PORT = "inbox"
DEFAULT_OUTPUT_PORT = "outbox"


class TopologyError(ValueError):
    """Raised when a topology specification cannot be compiled or validated."""


@dataclass(frozen=True)
class ControllerSpec:
    """Declarative description of a runtime controller configured from YAML."""

    class_path: str
    config: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PortSpec:
    """Static description of one node-local input or output port."""

    id: str
    required: bool = True
    policy_class: Optional[str] = None
    policy_config: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class NodePortRef:
    """Address of one node-local port."""

    node_id: str
    port_id: str

    def __str__(self) -> str:
        """Return the canonical ``node.port`` address."""
        return f"{self.node_id}.{self.port_id}"


@dataclass(frozen=True)
class EdgeSpec:
    """One directed current-round connection between two node ports."""

    id: str
    source_node: str
    source_port: str
    target_node: str
    target_port: str
    transform: Optional[ControllerSpec] = None

    @property
    def source(self) -> NodePortRef:
        """Return the source port reference."""
        return NodePortRef(self.source_node, self.source_port)

    @property
    def target(self) -> NodePortRef:
        """Return the target port reference."""
        return NodePortRef(self.target_node, self.target_port)


@dataclass(frozen=True)
class NodeSpec:
    """Static definition of one topology node.

    A node owns its ports and references the Player implementation that runs
    inside it. The runtime Node object is created from this specification by
    NodeActor. Structural fields are frozen; nested config mappings are
    read-only by convention.
    """

    id: str
    name: str
    player_ref: str
    player_class: str
    player_config: Mapping[str, Any]
    node_actor_config: Mapping[str, Any]
    input_ports: Tuple[PortSpec, ...]
    output_ports: Tuple[PortSpec, ...]

    def has_input_port(self, port_id: str) -> bool:
        """Return whether this node declares the given input port."""
        return any(port.id == port_id for port in self.input_ports)

    def has_output_port(self, port_id: str) -> bool:
        """Return whether this node declares the given output port."""
        return any(port.id == port_id for port in self.output_ports)


@dataclass(frozen=True)
class RoundEnvelopeRoute:
    """Static route of a cross-round value between two existing ports."""

    id: str
    source: NodePortRef
    targets: Tuple[NodePortRef, ...]


@dataclass(frozen=True)
class RoundSpec:
    """Round-level static policy of a topology."""

    num_rounds: int
    transition_controller: Optional[ControllerSpec] = None
    round_envelope_routes: Tuple[RoundEnvelopeRoute, ...] = ()


class TopologyController(ABC):
    """Base contract for in-round active/skip edge decisions.

    Implementations are plain runtime objects created by the Simulator from a
    ControllerSpec. They must not mutate Topology or deliver messages directly.
    """

    @abstractmethod
    def initial_decision(
        self,
        topology: "Topology",
        round_num: int,
    ) -> "TopologyDecision":
        """Return the edge decision used when a round begins."""
        raise NotImplementedError

    @abstractmethod
    def decide(
        self,
        topology: "Topology",
        state: "TopologyControlState",
        completed_nodes: Sequence[str],
        node_outputs: Mapping[str, Any],
        round_num: int,
    ) -> "TopologyDecision":
        """Return an updated edge decision after a group of nodes completes."""
        raise NotImplementedError


@dataclass(frozen=True)
class TopologyDecision:
    """Result of a TopologyController decision."""

    active_edge_ids: frozenset[str]
    skipped_edge_ids: frozenset[str]
    stop: bool = False
    reason: Optional[str] = None


@dataclass(frozen=True)
class TopologyControlState:
    """Per-round snapshot maintained by the Simulator between decisions."""

    round_num: int
    active_edge_ids: frozenset[str]
    skipped_edge_ids: frozenset[str]


@dataclass(frozen=True)
class RoundEnvelope:
    """One cross-round payload delivered to an existing input port."""

    envelope_id: str
    source: NodePortRef
    target: NodePortRef
    payload: Any
    round_num: int


@dataclass(frozen=True)
class RoundTransition:
    """RoundTransitionController output for the next round boundary."""

    round_idx: int
    envelopes: Tuple[RoundEnvelope, ...] = ()
    stop_after_this_round: bool = False
    reason: Optional[str] = None


class RoundTransitionController(ABC):
    """Base contract for round-boundary policies."""

    @abstractmethod
    def initial_round_transition(
        self,
        topology: "Topology",
        round_num: int,
        num_rounds: int,
    ) -> RoundTransition:
        """Return the boundary decision for the first round."""
        raise NotImplementedError

    @abstractmethod
    def next_round_transition(
        self,
        topology: "Topology",
        round_num: int,
        num_rounds: int,
        outputs: Mapping[str, Any],
        previous: RoundTransition,
    ) -> RoundTransition:
        """Return the boundary decision after ``round_num`` completes."""
        raise NotImplementedError


@dataclass(frozen=True)
class Topology:
    """Compiled, immutable topology used by the Simulator.

    ``execution_levels`` is derived at compile time from the DAG. Runtime
    controllers may activate or skip declared edges without changing this
    object; structural changes require compiling a new Topology. Frozen fields
    prevent reassignment, but nested config dicts remain read-only by convention.
    """

    id: str
    name: str
    nodes: Mapping[str, NodeSpec]
    edges: Tuple[EdgeSpec, ...]
    sources: Tuple[str, ...]
    execution_levels: Tuple[Tuple[str, ...], ...]
    round: RoundSpec
    controller: Optional[ControllerSpec] = None
    output_ports: Tuple[NodePortRef, ...] = ()
    _outgoing: Mapping[str, Tuple[str, ...]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _incoming: Mapping[str, Tuple[str, ...]] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _edge_by_id: Mapping[str, EdgeSpec] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _edge_by_pair: Mapping[Tuple[str, str], EdgeSpec] = field(
        default_factory=dict, init=False, repr=False, compare=False
    )
    _diagram_graph: Any = field(default=None, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Build cached adjacency and edge indexes from the immutable edge tuple."""
        outgoing: Dict[str, List[str]] = {node_id: [] for node_id in self.nodes}
        incoming: Dict[str, List[str]] = {node_id: [] for node_id in self.nodes}
        edge_by_id: Dict[str, EdgeSpec] = {}
        edge_by_pair: Dict[Tuple[str, str], EdgeSpec] = {}
        for edge in self.edges:
            if edge.target_node not in outgoing[edge.source_node]:
                outgoing[edge.source_node].append(edge.target_node)
            if edge.source_node not in incoming[edge.target_node]:
                incoming[edge.target_node].append(edge.source_node)
            edge_by_id[edge.id] = edge
            edge_by_pair[(edge.source_node, edge.target_node)] = edge
        object.__setattr__(
            self,
            "_outgoing",
            {node_id: tuple(targets) for node_id, targets in outgoing.items()},
        )
        object.__setattr__(
            self,
            "_incoming",
            {node_id: tuple(senders) for node_id, senders in incoming.items()},
        )
        object.__setattr__(self, "_edge_by_id", edge_by_id)
        object.__setattr__(self, "_edge_by_pair", edge_by_pair)

    def get_execution_levels(self) -> List[List[str]]:
        """Return a mutable copy of the compiled execution levels."""
        return [list(level) for level in self.execution_levels]

    def get_targets(self, node_id: str) -> List[str]:
        """Return unique successor node ids in declared edge order."""
        return list(self._outgoing.get(node_id, ()))

    def get_senders(self, node_id: str) -> List[str]:
        """Return unique predecessor node ids in declared edge order."""
        return list(self._incoming.get(node_id, ()))

    def can_send(self, sender_id: str, target_id: str) -> bool:
        """Return whether a declared edge connects two nodes in this direction."""
        return (sender_id, target_id) in self._edge_by_pair

    def get_all_players(self) -> List[str]:
        """Return all topology node ids."""
        return list(self.nodes)

    def get_inbound_senders(self) -> Mapping[str, set[str]]:
        """Return the static sender set expected by every node."""
        return {node_id: set(self.get_senders(node_id)) for node_id in self.nodes}

    def get_edge_id(self, sender_id: str, target_id: str) -> Optional[str]:
        """Return the first edge id joining two nodes, if present."""
        edge = self._edge_by_pair.get((sender_id, target_id))
        return edge.id if edge is not None else None

    def get_edge(self, edge_id: str) -> Optional[EdgeSpec]:
        """Return an edge by id, or ``None`` when it does not exist."""
        return self._edge_by_id.get(edge_id)

    def save_round_diagram(
        self, output_dir: str, round_num: int, format: str = "png"
    ) -> Optional[str]:
        """Save a visualization through the legacy TopologyGraph helper."""
        if self._diagram_graph is None:
            connections = {
                node_id: list(self._outgoing.get(node_id, ()))
                for node_id in self.nodes
            }
            object.__setattr__(
                self,
                "_diagram_graph",
                TopologyGraph(
                    {"sources": list(self.sources), "connections": connections}
                ),
            )
        return self._diagram_graph.save_round_diagram(output_dir, round_num, format)

"""Compilation and validation of static MASim topologies."""

from __future__ import annotations

from collections import deque
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from masim.topology.base import (
    DEFAULT_INPUT_PORT,
    DEFAULT_OUTPUT_PORT,
    ControllerSpec,
    EdgeSpec,
    NodePortRef,
    NodeSpec,
    PortSpec,
    RoundEnvelopeRoute,
    RoundSpec,
    Topology,
    TopologyControlState,
    TopologyController,
    TopologyDecision,
    TopologyError,
)


def _parse_controller_spec(raw: Optional[Mapping[str, Any]], path: str) -> Optional[ControllerSpec]:
    """Convert one YAML controller block into a ControllerSpec."""
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise TopologyError(f"{path} must be a mapping")
    class_path = raw.get("class", raw.get("controller_class"))
    if class_path is None:
        # Accept the explicit MASBS-style controller_class key only.
        raise TopologyError(f"{path} must define 'class'")
    if not isinstance(class_path, str) or not class_path:
        raise TopologyError(f"{path}.class must be a non-empty string")
    config = raw.get("controller_config", raw.get("config", {}))
    if not isinstance(config, Mapping):
        raise TopologyError(f"{path}.controller_config must be a mapping")
    return ControllerSpec(class_path=class_path, config=dict(config))


def _parse_port_address(value: Any, path: str) -> NodePortRef:
    """Parse a ``node.port`` port reference."""
    if not isinstance(value, str) or "." not in value:
        raise TopologyError(f"{path} must use 'node.port' syntax")
    node_id, port_id = value.split(".", 1)
    if not node_id or not port_id:
        raise TopologyError(f"{path} must use 'node.port' syntax")
    return NodePortRef(node_id=node_id, port_id=port_id)


def _parse_ports(raw: Any, path: str, default_id: str) -> Tuple[PortSpec, ...]:
    """Build port specs; missing declarations use one explicit default port."""
    if raw is None:
        return (PortSpec(id=default_id),)
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        raise TopologyError(f"{path} must be a list")
    ports: List[PortSpec] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        item_path = f"{path}[{index}]"
        if isinstance(item, str):
            port_id = item
            required = True
            policy_class = None
            policy_config: Mapping[str, Any] = {}
        elif isinstance(item, Mapping):
            if "id" not in item:
                raise TopologyError(f"{item_path}.id is required")
            port_id = item["id"]
            required = item.get("required", True)
            policy_class = item.get("policy_class")
            policy_config = item.get("policy_config", {})
        else:
            raise TopologyError(f"{item_path} must be a string or mapping")
        if not isinstance(port_id, str) or not port_id:
            raise TopologyError(f"{item_path}.id must be a non-empty string")
        if port_id in seen:
            raise TopologyError(f"{path} contains duplicate port id {port_id!r}")
        seen.add(port_id)
        ports.append(
            PortSpec(
                id=port_id,
                required=bool(required),
                policy_class=policy_class,
                policy_config=dict(policy_config),
            )
        )
    if not ports:
        raise TopologyError(f"{path} must not be empty")
    return tuple(ports)


def _compile_round_spec(
    topology_config: Mapping[str, Any],
    total_rounds: int,
    nodes: Mapping[str, NodeSpec],
) -> RoundSpec:
    """Compile the round block and validate any declared cross-round routes."""
    round_config = topology_config.get("round", {})
    if not isinstance(round_config, Mapping):
        raise TopologyError("topology.round must be a mapping")
    raw_num_rounds = round_config.get("num_rounds", total_rounds)
    if not isinstance(raw_num_rounds, int) or raw_num_rounds < 1:
        raise TopologyError("topology.round.num_rounds must be a positive integer")
    if raw_num_rounds != total_rounds:
        raise TopologyError(
            "topology.round.num_rounds must match setting.total_rounds "
            f"({raw_num_rounds} != {total_rounds})"
        )

    raw_controller = round_config.get("transition_controller")
    transition_controller = _parse_controller_spec(
        raw_controller, "topology.round.transition_controller"
    )

    raw_routes = round_config.get("round_envelope_routes", [])
    if not isinstance(raw_routes, Sequence) or isinstance(raw_routes, (str, bytes)):
        raise TopologyError("topology.round.round_envelope_routes must be a list")
    routes: List[RoundEnvelopeRoute] = []
    route_ids: set[str] = set()
    for index, raw_route in enumerate(raw_routes):
        path = f"topology.round.round_envelope_routes[{index}]"
        if not isinstance(raw_route, Mapping):
            raise TopologyError(f"{path} must be a mapping")
        if "id" not in raw_route:
            raise TopologyError(f"{path}.id is required")
        if "from" not in raw_route:
            raise TopologyError(f"{path}.from is required")
        route_id = raw_route["id"]
        if not isinstance(route_id, str) or not route_id:
            raise TopologyError(f"{path}.id must be a non-empty string")
        if route_id in route_ids:
            raise TopologyError(f"duplicate round envelope route id {route_id!r}")
        route_ids.add(route_id)
        source = _parse_port_address(raw_route["from"], f"{path}.from")
        raw_targets = raw_route.get("to", [])
        if isinstance(raw_targets, str):
            raw_targets = [raw_targets]
        if not raw_targets:
            raise TopologyError(f"{path}.to must not be empty")
        targets = tuple(
            _parse_port_address(value, f"{path}.to[{target_index}]")
            for target_index, value in enumerate(raw_targets)
        )
        _validate_port_ref(source, nodes, f"{path}.from", require_output=True)
        for target_index, target in enumerate(targets):
            _validate_port_ref(
                target, nodes, f"{path}.to[{target_index}]", require_output=False
            )
        routes.append(RoundEnvelopeRoute(id=route_id, source=source, targets=targets))
    return RoundSpec(
        num_rounds=raw_num_rounds,
        transition_controller=transition_controller,
        round_envelope_routes=tuple(routes),
    )


def _validate_port_ref(
    ref: NodePortRef,
    nodes: Mapping[str, NodeSpec],
    path: str,
    *,
    require_output: bool,
) -> None:
    """Validate that a node port reference exists in the required direction."""
    node = nodes.get(ref.node_id)
    if node is None:
        raise TopologyError(f"{path} references unknown node {ref.node_id!r}")
    exists = (
        node.has_output_port(ref.port_id)
        if require_output
        else node.has_input_port(ref.port_id)
    )
    if not exists:
        direction = "output" if require_output else "input"
        raise TopologyError(
            f"{path} references unknown {direction} port {ref.node_id}.{ref.port_id}"
        )


def _derive_levels(
    nodes: Mapping[str, NodeSpec],
    edges: Sequence[EdgeSpec],
    sources: Sequence[str],
) -> Tuple[Tuple[str, ...], ...]:
    """Compute the DAG's longest-path execution levels from sources."""
    node_ids = list(nodes)
    indegree = {node_id: 0 for node_id in node_ids}
    successors: Dict[str, List[str]] = {node_id: [] for node_id in node_ids}
    for edge in edges:
        indegree[edge.target_node] += 1
        successors[edge.source_node].append(edge.target_node)

    zero_indegree = [node_id for node_id in node_ids if indegree[node_id] == 0]
    if not sources:
        if not zero_indegree:
            raise TopologyError("topology graph contains a cycle")
        # Without explicit sources the whole graph is one parallel level.
        return (tuple(node_ids),) if node_ids else ()
    if set(zero_indegree) != set(sources):
        raise TopologyError(
            "topology.sources must exactly match nodes with no incoming edges"
        )

    depth = {node_id: 0 for node_id in sources}
    queue = deque(sources)
    remaining = dict(indegree)
    visited = 0
    while queue:
        node_id = queue.popleft()
        visited += 1
        for successor in successors[node_id]:
            candidate = depth[node_id] + 1
            previous = depth.get(successor, 0)
            if candidate > previous:
                depth[successor] = candidate
            remaining[successor] -= 1
            if remaining[successor] == 0:
                queue.append(successor)
    if visited != len(node_ids):
        raise TopologyError("topology graph contains a cycle or unreachable nodes")

    levels: Dict[int, List[str]] = {}
    for node_id in node_ids:
        levels.setdefault(depth[node_id], []).append(node_id)
    return tuple(tuple(levels[index]) for index in sorted(levels))


def compile_topology(
    topology_config: Mapping[str, Any],
    player_configs: Mapping[str, Mapping[str, Any]],
    total_rounds: int,
) -> Topology:
    """Compile the raw simulation topology block into a validated Topology.

    The adjacency map (``sources`` / ``connections``) is expanded into explicit
    default input/output ports. Optional ``nodes`` port declarations override
    those defaults; the new topology model keeps stable node, port, edge and
    level identities.

    Args:
        topology_config: The raw ``topology:`` block from simulation config.
        player_configs: Reusable Player templates keyed by template name.
        total_rounds: The authoritative run length from ``setting.total_rounds``.

    Returns:
        A compiled :class:`Topology`.

    Raises:
        TopologyError: On malformed or inconsistent topology configuration.
    """
    if not player_configs:
        raise TopologyError("players must be non-empty before topology compilation")
    raw_type = topology_config["type"]
    if not isinstance(raw_type, str) or not raw_type:
        raise TopologyError("topology.type must be a non-empty string")
    raw_sources = topology_config["sources"]
    raw_connections = topology_config["connections"]
    if not isinstance(raw_sources, Sequence) or isinstance(raw_sources, (str, bytes)):
        raise TopologyError("topology.sources must be a list")
    sources = tuple(raw_sources)
    if not sources:
        raise TopologyError("topology.sources must not be empty")
    if len(set(sources)) != len(sources):
        raise TopologyError("topology.sources contains duplicate node ids")
    if not isinstance(raw_connections, Mapping):
        raise TopologyError("topology.connections must be a mapping")

    raw_nodes = topology_config.get("nodes")
    if not isinstance(raw_nodes, Mapping) or not raw_nodes:
        raise TopologyError("topology.nodes must be a non-empty mapping")
    if any(not isinstance(node_id, str) or not node_id for node_id in raw_nodes):
        raise TopologyError("topology.nodes keys must be non-empty node ids")

    missing = [node_id for node_id in sources if node_id not in raw_nodes]
    if missing:
        raise TopologyError(
            "topology.sources references unknown nodes: " + ", ".join(missing)
        )

    nodes: Dict[str, NodeSpec] = {}
    for node_id, node_cfg in raw_nodes.items():
        if not isinstance(node_cfg, Mapping):
            raise TopologyError(f"topology.nodes[{node_id!r}] must be a mapping")
        if "player" not in node_cfg:
            raise TopologyError(f"topology.nodes[{node_id!r}].player is required")
        player_key = node_cfg["player"]
        if not isinstance(player_key, str) or not player_key:
            raise TopologyError(
                f"topology.nodes[{node_id!r}].player must be a non-empty player key"
            )
        if player_key not in player_configs:
            raise TopologyError(
                f"topology.nodes[{node_id!r}].player references unknown player "
                f"{player_key!r}"
            )
        player_cfg = player_configs[player_key]
        if not isinstance(player_cfg, Mapping):
            raise TopologyError(f"players[{player_key!r}] must be a mapping")
        input_ports = _parse_ports(
            node_cfg.get("input_ports"),
            f"topology.nodes[{node_id!r}].input_ports",
            DEFAULT_INPUT_PORT,
        )
        output_ports = _parse_ports(
            node_cfg.get("output_ports"),
            f"topology.nodes[{node_id!r}].output_ports",
            DEFAULT_OUTPUT_PORT,
        )
        node_actor_config = node_cfg.get("node_actor", {})
        if not isinstance(node_actor_config, Mapping):
            raise TopologyError(f"topology.nodes[{node_id!r}].node_actor must be a mapping")
        player_config = dict(player_cfg.get("config", {}))
        player_config["identity"] = node_id
        name = node_cfg.get("name") or node_id
        nodes[node_id] = NodeSpec(
            id=node_id,
            name=str(name),
            player_ref=player_key,
            player_class=player_cfg["class"],
            player_config=player_config,
            node_actor_config=dict(node_actor_config),
            input_ports=input_ports,
            output_ports=output_ports,
        )

    def _connection_port(
        node: NodeSpec,
        port_id: str,
        ports_attr: str,
        node_id: str,
    ) -> str:
        """Pick the explicit default port, or the sole declared port."""
        declared = [port.id for port in getattr(node, ports_attr)]
        if port_id in declared:
            return port_id
        if len(declared) == 1:
            return declared[0]
        raise TopologyError(
            f"topology.connections is ambiguous for {node_id!r}: "
            f"define a port named {port_id!r} or exactly one port"
        )

    edges: List[EdgeSpec] = []
    seen_edge_ids: set[str] = set()
    seen_pairs: set[Tuple[str, str]] = set()
    for sender_id, raw_targets in raw_connections.items():
        if sender_id not in nodes:
            raise TopologyError(
                f"topology.connections references unknown sender {sender_id!r}"
            )
        if not isinstance(raw_targets, Sequence) or isinstance(raw_targets, (str, bytes)):
            raise TopologyError(
                f"topology.connections[{sender_id!r}] must be a list"
            )
        for target_id in raw_targets:
            if target_id not in nodes:
                raise TopologyError(
                    "topology.connections references unknown target "
                    f"{target_id!r} from {sender_id!r}"
                )
            source_port = _connection_port(
                nodes[sender_id], DEFAULT_OUTPUT_PORT, "output_ports", sender_id
            )
            target_port = _connection_port(
                nodes[target_id], DEFAULT_INPUT_PORT, "input_ports", target_id
            )
            edge_id = f"{sender_id}.{source_port}->{target_id}.{target_port}"
            if edge_id in seen_edge_ids:
                raise TopologyError(f"duplicate topology edge {edge_id!r}")
            if (sender_id, target_id) in seen_pairs:
                raise TopologyError(
                    f"duplicate topology connection {sender_id!r} -> {target_id!r}"
                )
            seen_edge_ids.add(edge_id)
            seen_pairs.add((sender_id, target_id))
            edges.append(
                EdgeSpec(
                    id=edge_id,
                    source_node=sender_id,
                    source_port=source_port,
                    target_node=target_id,
                    target_port=target_port,
                )
            )

    levels = _derive_levels(nodes, edges, sources)
    missing_nodes = set(nodes) - {node for level in levels for node in level}
    if missing_nodes:
        raise TopologyError(
            "topology nodes are not reachable from sources: "
            + ", ".join(sorted(missing_nodes))
        )

    round_spec = _compile_round_spec(topology_config, total_rounds, nodes)
    controller = _parse_controller_spec(
        topology_config.get("controller"), "topology.controller"
    )

    raw_output_ports = topology_config.get("output_ports", [])
    if isinstance(raw_output_ports, str):
        raw_output_ports = [raw_output_ports]
    output_ports: List[NodePortRef] = []
    for index, value in enumerate(raw_output_ports):
        ref = _parse_port_address(value, f"topology.output_ports[{index}]")
        _validate_port_ref(
            ref, nodes, f"topology.output_ports[{index}]", require_output=True
        )
        output_ports.append(ref)

    return Topology(
        id=str(topology_config.get("id", topology_config.get("name", "topology"))),
        name=str(topology_config.get("name", topology_config.get("id", "Topology"))),
        nodes=nodes,
        edges=tuple(edges),
        sources=sources,
        execution_levels=levels,
        round=round_spec,
        controller=controller,
        output_ports=tuple(output_ports),
    )

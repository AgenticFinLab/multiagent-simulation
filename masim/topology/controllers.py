"""Built-in TopologyController implementations."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from masim.topology.base import (
    Topology,
    TopologyControlState,
    TopologyController,
    TopologyDecision,
)


class AllEdgesActiveController(TopologyController):
    """Static controller that keeps every declared edge active."""

    def initial_decision(self, topology: Topology, round_num: int) -> TopologyDecision:
        """Activate every edge of the topology."""
        edge_ids = frozenset(edge.id for edge in topology.edges)
        return TopologyDecision(active_edge_ids=edge_ids, skipped_edge_ids=frozenset())

    def decide(
        self,
        topology: Topology,
        state: TopologyControlState,
        completed_nodes: Sequence[str],
        node_outputs: Mapping[str, Any],
        round_num: int,
    ) -> TopologyDecision:
        """Keep the current active set unchanged."""
        return TopologyDecision(
            active_edge_ids=state.active_edge_ids,
            skipped_edge_ids=state.skipped_edge_ids,
        )

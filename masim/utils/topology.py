"""Backward-compatible re-export for the legacy TopologyGraph helper.

The canonical module is masim.utils.topology_graph. New code should import
Topology from masim.topology for scheduling and use this only for the legacy
visualization helper.
"""

from masim.utils.topology_graph import TopologyGraph

__all__ = ["TopologyGraph"]

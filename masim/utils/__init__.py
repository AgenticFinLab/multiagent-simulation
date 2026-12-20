"""Public utility API.

Exports configuration loading, Ray helpers and HistoryBuffer. The legacy
TopologyGraph visualization helper lives in topology_graph.py.
"""

from masim.utils.config import (
    load_config,
    expand_player_instances,
    validate_config,
    build_connection_matrix,
    IncludeLoader,
    load_class,
)
from masim.utils.ray_utils import (
    ensure_ray,
    get_actor_name,
)
from masim.utils.history import (
    HistoryBuffer,
    create_history_buffer,
)

__all__ = [
    # Config utilities
    "load_config",
    "expand_player_instances",
    "validate_config",
    "build_connection_matrix",
    "IncludeLoader",
    "load_class",
    # Ray utilities
    "ensure_ray",
    "get_actor_name",
    # History utilities
    "HistoryBuffer",
    "create_history_buffer",
]

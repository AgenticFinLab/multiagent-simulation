"""Public simulator API.

Exports lifecycle types and SimulationConfig from base.py, plus
GeneralSimulator, GeneralSimulationRunner and run() from
general_simulator.py.
"""

# Abstract base classes and type definitions (base.py)
from masim.simulator.base import (
    # Status enums
    SimulatorStatus,
    RoundPhase,
    # Execution clock
    ExecutionClock,
    # Configuration
    SimulationConfig,
    # Abstract simulator + runner + shared helpers
    BaseSimulator,
    BaseSimulationRunner,
    detect_variant,
)

# Concrete implementations (general_simulator.py) — engine, runner, and CLI entry
from masim.simulator.general_simulator import (
    # Ray utilities
    ensure_ray,
    get_actor_name,
    load_class,
    # Concrete simulator + runner + CLI convenience
    GeneralSimulator,
    GeneralSimulationRunner,
    run,
)

__all__ = [
    # From base.py
    "SimulatorStatus",
    "RoundPhase",
    "ExecutionClock",
    "SimulationConfig",
    "BaseSimulator",
    "BaseSimulationRunner",
    "detect_variant",
    # From general_simulator.py
    "ensure_ray",
    "get_actor_name",
    "load_class",
    "GeneralSimulator",
    "GeneralSimulationRunner",
    "run",
]

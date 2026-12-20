"""Backward-compatible re-export from the descriptive implementation module."""

from masim.simulator.general_simulator import (
    GeneralSimulator,
    GeneralSimulationRunner,
    run,
)

__all__ = [
    "GeneralSimulator",
    "GeneralSimulationRunner",
    "run",
]

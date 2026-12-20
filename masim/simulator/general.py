"""Backward-compatible re-export from the implementation module."""

from masim.simulator.implementation import (
    GeneralSimulator,
    GeneralSimulationRunner,
    run,
)

__all__ = [
    "GeneralSimulator",
    "GeneralSimulationRunner",
    "run",
]

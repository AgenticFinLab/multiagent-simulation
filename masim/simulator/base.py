"""Simulator and runner contracts for the MASim framework.

Defines lifecycle enums, ExecutionClock, SimulationConfig, BaseSimulator and
BaseSimulationRunner. Topology is a compiled object; NodeActor is the only
Ray-visible runtime object. Concrete orchestration lives in
general_simulator.py.
"""

import os
import time
import uuid
from enum import Enum, auto
from datetime import datetime
from dataclasses import dataclass, field
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, TYPE_CHECKING

from masim.utils.history import HistoryBuffer

if TYPE_CHECKING:
    from ray.actor import ActorHandle
    from masim.topology import Topology
    from masim.communication.json_channel import CommunicationChannel


# =============================================================================
# Status Enums
# =============================================================================


class SimulatorStatus(Enum):
    """Status of the simulator lifecycle."""

    INITIALIZING = auto()
    READY = auto()
    RUNNING = auto()
    PAUSED = auto()
    TERMINATED = auto()
    ERROR = auto()


class RoundPhase(Enum):
    """
    High-level phases within a simulation round.

    Simplified for level-based execution model:
    - PENDING: Round not yet started
    - EXECUTING: Levels being executed (one or more)
    - COMPLETE: All levels finished, results recorded
    """

    PENDING = auto()
    EXECUTING = auto()
    COMPLETE = auto()


# =============================================================================
# Execution Clock (Hierarchical Time Tracking)
# =============================================================================


@dataclass
class ExecutionClock:
    """
    Unified time tracking for hierarchical execution model.

    Used at all levels of the execution hierarchy:
    - Simulator: RoundClock tracks round execution
    - NodeActor: StepClock tracks step execution (all players including coordinators)

    Attributes:
        count: Number of completed executions
        start_time: Performance counter timestamp when current execution started
        last_duration_ms: Duration of the most recent completed execution (ms)
        total_duration_ms: Cumulative execution time across all executions (ms)
    """

    # Number of completed executions.
    count_executions: int = 0

    # Performance counter timestamp when current execution started.
    start_time: Optional[float] = None

    # Duration of the most recent completed execution in milliseconds.
    last_duration_ms: float = 0.0

    # Cumulative execution time across all executions in milliseconds.
    total_duration_ms: float = 0.0

    def tick_start(self) -> None:
        """Mark the start of an execution."""
        self.start_time = time.perf_counter()

    def tick_end(self) -> None:
        """Mark the end of an execution and update metrics."""
        if self.start_time is not None:
            elapsed = time.perf_counter() - self.start_time
            self.last_duration_ms = elapsed * 1000.0
            self.total_duration_ms += self.last_duration_ms
            self.count_executions += 1
            self.start_time = None

    def to_dict(self) -> Dict[str, Any]:
        """Serialize clock state for reporting/logging."""
        return {
            "count_executions": self.count_executions,
            "last_duration_ms": round(self.last_duration_ms, 3),
            "total_duration_ms": round(self.total_duration_ms, 3),
            "avg_duration_ms": (
                round(self.total_duration_ms / self.count_executions, 3)
                if self.count_executions > 0
                else 0.0
            ),
        }


# =============================================================================
# Configuration
# =============================================================================


@dataclass
class SimulationConfig:
    """
    Configuration for simulation initialization.

    Field names match exactly with simulation.yml top-level keys.
    """

    setting: Dict[str, Any] = field(default_factory=dict)
    ray: Dict[str, Any] = field(default_factory=dict)
    players: Dict[str, Any] = field(default_factory=dict)
    topology: Dict[str, Any] = field(default_factory=dict)
    environment: Dict[str, Any] = field(default_factory=dict)
    communication: Dict[str, Any] = field(default_factory=dict)

    simulation_id: Optional[str] = None

    def __post_init__(self) -> None:
        """Assign a simulation id when one was not supplied."""
        if self.simulation_id is None:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            unique_id = str(uuid.uuid4())[:8]
            self.simulation_id = f"sim_{timestamp}_{unique_id}"


# =============================================================================
# Base Simulator (Abstract)
# =============================================================================


class BaseSimulator(ABC):
    """
    Abstract base class for simulation orchestration.

    The Simulator is the top-level controller. It interacts ONLY with NodeActors.
    For concrete implementation, see GeneralSimulator in general_simulator.py.
    """

    def __init__(self, config: SimulationConfig) -> None:
        """Initialize the simulator."""
        self.config = config
        self.simulation_id = config.simulation_id

        # Status tracking
        # Round numbering convention:
        #   - Round 0: Setup phase (before simulation starts)
        #   - Round 1+: Actual simulation rounds
        self.status = SimulatorStatus.INITIALIZING
        # Round 0 is setup; executed rounds are numbered from 1.
        self.current_round: int = 0
        self.current_phase: RoundPhase = RoundPhase.PENDING

        # Hierarchical execution clock for round-level timing
        self.round_clock: ExecutionClock = ExecutionClock()

        # Ray actor handles for NodeActors
        self.node_actor_handles: Dict[str, "ActorHandle"] = {}

        # History management for round results (hot memory + cold disk)
        history_folder = os.path.join(config.setting["record_path"], "history")
        self.history: HistoryBuffer = HistoryBuffer(
            folder=history_folder,
            entry_limit=config.setting["round_history_limit"],
        )

        # Communication topology (initialized by subclass setup)
        self.topology: Optional["Topology"] = None

        # Communication channel for message dispatch and recording
        self.communication: Optional["CommunicationChannel"] = None

    # =========================================================================
    #                    RAY ACTOR MANAGEMENT
    # =========================================================================

    @abstractmethod
    def _launch_node_actors(self) -> Dict[str, "ActorHandle"]:
        """Create and launch NodeActors as Ray actors from config."""
        ...

    # =========================================================================
    #                    LIFECYCLE
    # =========================================================================

    @abstractmethod
    async def setup(self) -> None:
        """Set up simulation: create NodeActor actors and initialize."""
        ...

    @abstractmethod
    async def run(
        self,
        *,
        resume: bool = False,
        fresh: bool = False,
    ) -> List[Dict[str, Any]]:
        """Run the complete simulation. Returns list of round results.

        Implementations MUST NOT silently mix a new run into an existing
        ``record_path``: see :meth:`GeneralSimulator.run` for the contract.
        """
        ...

    @abstractmethod
    async def run_round(self, round_num: int) -> Dict[str, Any]:
        """Execute one simulation round."""
        ...

    @abstractmethod
    async def shutdown(self) -> None:
        """Shutdown simulation and release resources."""
        ...

    # =========================================================================
    #                    TOPOLOGY UPDATE HOOK
    # =========================================================================

    def update_topology(self, round_num: int) -> None:
        """Deprecated compatibility hook called before each round.

        Topology is immutable after compilation. Use a TopologyController for
        in-round active/skip edges and a RoundTransitionController for
        cross-round data. This hook remains only so legacy subclasses can run
        before they are migrated; it must not mutate ``self.topology``.
        """
        # Default: static topology — no mutation, no actor updates needed.
        pass

    # =========================================================================
    #                    ROUND PHASES
    # =========================================================================

    @abstractmethod
    def phase_execute(
        self,
        round_num: int,
        level_handles: Dict[str, "ActorHandle"],
    ) -> Dict[str, Any]:
        """Execute player operate() in parallel for a level."""
        ...

    @abstractmethod
    def phase_collect(self, execute_result: Dict[str, Any]) -> Dict[str, Any]:
        """Collect results from execute phase."""
        ...

    @abstractmethod
    def phase_dispatch(self, all_info_lists: List[List[Dict[str, Any]]]) -> None:
        """Encode pending Info units → Message → SimPacket and deliver to targets.

        Args:
            all_info_lists: List of per-actor Info lists from phase_collect().
                            Each inner list contains dicts with keys:
                            info, sender_id, target_ids, round_num.
        """
        ...

    # =========================================================================
    #                    UTILITIES
    # =========================================================================

    @abstractmethod
    def get_status(self) -> Dict[str, Any]:
        """Get current simulation status."""
        ...

    @abstractmethod
    def get_round_history(self, round_num: int) -> Optional[Dict[str, Any]]:
        """Get results from a specific round."""
        ...

    @abstractmethod
    def get_player_handle(self, player_id: str) -> Optional["ActorHandle"]:
        """Get Ray actor handle for a specific player."""
        ...


# =============================================================================
# Base Simulation Runner (Abstract)
# =============================================================================


def detect_variant(config_path: str) -> str:
    """Derive the simulation variant label (Rule/LLM/RuleLLM/Rag) from a config path."""
    for variant in ("RuleLLM", "Rule", "LLM", "Rag"):
        if f"/{variant}/" in config_path or config_path.endswith(f"/{variant}"):
            return variant
    return "LLM"


class BaseSimulationRunner(ABC):
    """
    Abstract scenario runner — pairs 1:1 with a :class:`BaseSimulator` subclass.

    A Runner is the outer orchestration layer that turns a YAML config into a
    fully-executed simulation. It handles:

    * config loading (``from_config``)
    * simulator lifecycle (setup → run → shutdown, with exception safety)

    Every concrete ``{Variant}Simulator`` lives in the same module as its
    matching ``{Variant}SimulationRunner`` (see e.g.
    ``masim/simulator/general_simulator.py`` for the ``General`` pair).

    Subclass contract
    -----------------
    Concrete subclasses MUST implement :meth:`_build_simulator` to bind the
    runner to a specific ``BaseSimulator`` implementation.
    """

    def __init__(self, config: SimulationConfig) -> None:
        """Store the configuration and build the paired simulator."""
        self.config: SimulationConfig = config
        self.simulator: BaseSimulator = self._build_simulator(config)

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------

    @abstractmethod
    def _build_simulator(self, config: SimulationConfig) -> BaseSimulator:
        """Instantiate the concrete simulator this runner drives.

        Subclasses bind here — e.g. ``GeneralSimulationRunner`` returns a
        ``GeneralSimulator(config)``.
        """
        ...

    @classmethod
    def from_config(cls, path: str) -> "BaseSimulationRunner":
        """Load YAML from ``path`` and construct the runner (with its simulator)."""
        # Imported lazily to keep base.py free of utils dependency at import time.
        from masim.simulator.config_schema import load_and_validate_config

        return cls(load_and_validate_config(path))

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def execute(
        self,
        *,
        resume: bool = False,
        fresh: bool = False,
    ) -> List[Dict[str, Any]]:
        """Run the full scenario lifecycle: preflight → setup → run → shutdown.

        Returns the round-result list produced by the underlying simulator's
        ``run()``. Any exception during setup/run is re-raised after
        ``shutdown()`` completes, so Ray actors are always released.

        Parameters
        ----------
        resume : bool
            Continue an interrupted run from the last completed round found
            under ``setting.record_path``. Agent state is NOT restored, so
            this only makes sense when the remaining rounds do not depend on
            the exact agent state at the interruption point.
        fresh : bool
            Delete the previous run's output directories (records /
            communication / monitoring / checkpoints) before starting from
            round 1.
        """
        await self.simulator.setup()
        try:
            results = await self.simulator.run(resume=resume, fresh=fresh)
            return results
        finally:
            await self.simulator.shutdown()

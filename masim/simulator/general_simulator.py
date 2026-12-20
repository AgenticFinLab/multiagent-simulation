"""General Simulator implementation for the MASim framework.

This module provides the concrete GeneralSimulator with full Ray integration.

Utility functions are in utils/:
    masim.utils.ray_utils  → ensure_ray(), get_actor_name()
    masim.utils.config     → load_class()

For abstract base classes, see `simulator/base.py`.

Runtime topology control:
    TopologyController.decide() is called after each level's collect phase.
    Its active/skipped edge decision filters dispatch and updates NodeState
    expected senders. RoundTransitionController produces cross-round
    RoundEnvelope objects at the round boundary.
    The old update_topology hook is retained only as a compatibility seam;
    Topology is immutable during a run.

Round execution (for each topology level):
    Phase 1 EXECUTE: Submit NodeActor.operate(round_num, level=N) in parallel
                     → returns (TurnResult, pending_infos) tuple
    Phase 2 COLLECT: ray.get all operate futures → gather TurnResults + pending_infos
    Phase 3 DISPATCH: build_message_from_info → channel.encode_and_deliver
                      → target.receive_message [Ray remote, blocks until complete]
    Phase 4 RECORD:  save_round_diagram (rate-limited by save_diagram_interval)

Usage:
    from masim.simulator.general_simulator import GeneralSimulator
    from masim.simulator.base import SimulationConfig
    from masim.utils.config import load_config

    yaml_config = load_config("path/to/simulation.yml")
    sim_config = SimulationConfig(**yaml_config)

    simulator = GeneralSimulator(sim_config)
    await simulator.setup()
    results = await simulator.run()
    await simulator.shutdown()
"""

import copy
import json
import logging
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import ray

from masim.simulator.base import (
    BaseSimulator,
    BaseSimulationRunner,
    SimulationConfig,
    SimulatorStatus,
    RoundPhase,
)
from masim.simulator.metrics import RoundMetrics, RunMetrics
from masim.simulator.resume_scanner import (
    detect_resume_round,
    write_resume_checkpoint,
)
from masim.player.base import PlayerConfig
from masim.node_actor.node_actor import NodeActor
from masim.communication.json_channel import (
    GeneralCommunicationChannel,
    build_message_from_info,
)
from masim.topology import (
    RoundTransition,
    Topology,
    TopologyControlState,
    TopologyDecision,
    compile_topology,
)
from masim.utils.ray_utils import ensure_ray, get_actor_name
from masim.utils.config import load_class

# Module logger
logger = logging.getLogger("masim.simulator")


def derive_persona_output_paths(
    record_root: str,
    player_id: Optional[str] = None,
) -> Dict[str, Dict[str, str]]:
    """Derive persona storage / checkpoint / monitoring paths from the run root.

    ``setting.record_path`` is the single source of truth; sibling directories
    (``checkpoints``, ``monitoring``) are computed here so ``players.yml`` and
    ``persona.yml`` no longer repeat paths that inevitably drift apart.

    ``player_id`` namespaces the *per-actor* stores. This is not cosmetic:
    ``BlockBasedStoreManager`` keys each block by a savename that is derived
    from the record index, so N actors writing into one shared directory
    produce N identical keys and all but the last writer are silently dropped
    (a 4-round, 11-agent run persisted 8 metrics from 1 entity instead of 44
    across 11). ``records/`` is already namespaced per player for the same
    reason; monitoring and checkpoints now follow it.
    """
    parent = os.path.dirname(record_root.rstrip("/")) or "."
    monitoring_root = os.path.join(parent, "monitoring")
    checkpoint_root = os.path.join(parent, "checkpoints")
    if player_id:
        monitoring_root = os.path.join(monitoring_root, player_id)
        checkpoint_root = os.path.join(checkpoint_root, player_id)
    return {
        "storage": {
            "record_path": record_root,
            "checkpoint_dir": checkpoint_root,
        },
        "monitoring": {"record_path": monitoring_root},
    }


def _clear_run_outputs(record_path: str) -> List[str]:
    """Delete the output directories of a previous run under the run root.

    The run root is the parent directory of ``setting.record_path``; the
    sibling directories are those derived by
    :func:`derive_persona_output_paths` plus the record directory itself.

    Safety: every deletion target is resolved to an absolute path and must
    live *directly under* the resolved run root (``commonpath`` check), so a
    malformed or relative ``record_path`` can never remove anything outside
    the experiment directory. Missing directories are skipped.

    Returns:
        Names (not paths) of the directories that were removed.
    """
    import shutil

    run_root = os.path.abspath(os.path.dirname(record_path.rstrip("/\\")) or ".")
    candidates: List[str] = []
    for name in (
        os.path.basename(record_path.rstrip("/\\")),
        "records",
        "communication",
        "monitoring",
        "checkpoints",
    ):
        if name and name not in candidates:
            candidates.append(name)

    removed: List[str] = []
    for name in candidates:
        target = os.path.abspath(os.path.join(run_root, name))
        # Refuse anything that is not an immediate child of the run root.
        if os.path.commonpath([run_root, target]) != run_root:
            logger.warning("    Skipping unsafe cleanup target: %s", target)
            continue
        if target == run_root:
            continue
        if os.path.isdir(target):
            shutil.rmtree(target)
            removed.append(name)
    return removed


def _write_run_manifest(
    config: "SimulationConfig", simulation_id: str, record_path: str
) -> None:
    """Persist a per-run provenance manifest next to the recorded data.

    Captures the seed, config fingerprint inputs, git revision and start
    time so that any ``EXPERIMENT/.../records`` directory is self-describing
    and reproducible.  Never records secrets (only class paths, roles and
    instance counts are serialised from ``players``).
    """
    commit = None
    try:
        root = Path(__file__).resolve().parents[2]
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root, capture_output=True, text=True, check=False,
        ).stdout.strip() or None
    except Exception:
        commit = None

    manifest = {
        "schema_version": 1,
        "simulation_id": simulation_id,
        "name": config.setting.get("name"),
        "seed": config.setting.get("seed"),
        "total_rounds": config.setting.get("total_rounds"),
        "started_at": datetime.now().isoformat(),
        "git_commit": commit,
        "players": [
            {
                "player_id": pid,
                "class": cfg.get("class"),
                "num_instances": cfg.get("num_instances"),
                "role": (cfg.get("config") or {}).get("role"),
            }
            for pid, cfg in config.players.items()
        ],
    }
    os.makedirs(record_path, exist_ok=True)
    with open(os.path.join(record_path, "run_manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2, default=str, ensure_ascii=False)
    logger.info("Run manifest written to %s", record_path)


# =============================================================================
# General Simulator (Concrete Implementation)
# =============================================================================


class GeneralSimulator(BaseSimulator):
    """
    Concrete implementation of BaseSimulator with full Ray integration.

    Provides:
    - Ray cluster initialization and management via utils/ray_utils.py
    - NodeActor creation as Ray actors from YAML config (dynamic class loading via utils/config.py)
    - Level-ordered simulation execution (setup, run_round, run, shutdown)
    - History management (HistoryBuffer) and status tracking
    - Topology update hook: override update_topology() for dynamic rewiring

    All agents are Players (including coordinators). Topology levels determine
    execution order — Level 0 nodes run first; each level waits for the previous
    level's phase_dispatch to complete before starting phase_execute.

    Example:
        yaml_config = load_config("path/to/simulation.yml")
        sim_config = SimulationConfig(**yaml_config)
        simulator = GeneralSimulator(sim_config)
        await simulator.setup()
        results = await simulator.run()
    """

    def __init__(self, config: SimulationConfig):
        """
        Initialize the general simulator.

        Args:
            config: Simulation configuration
        """
        super().__init__(config)
        # Tracks whether this process has executed a round yet; the first one is
        # the bootstrap round (see run_round()).
        self._executed_any_round = False
        # Scaling observation (created in setup(); None when run_round() is
        # driven directly, e.g. by the Streamlit runner).
        self.metrics = None
        self._metrics_written = False
        # Delivery RPCs issued by the most recent phase_dispatch() call.
        self._last_dispatch_rpcs = 0
        # Optional runtime topology control (declared in Topology.controller).
        self.topology_controller = None
        self.round_transition_controller = None
        self._topology_control_state = None
        self._pending_round_envelopes = []
        self._last_round_transition = None
        self._stop_requested = False
        # Initialize communication channel from config
        comm_config = config.communication
        self.communication = GeneralCommunicationChannel(comm_config)
        logger.info("GeneralSimulator initialized: %s", self.simulation_id)

    # =========================================================================
    # Ray Actor Management
    # =========================================================================

    def _launch_player_personas(self) -> Dict[str, ray.actor.ActorHandle]:
        """
        Create and launch NodeActors as Ray actors directly from config.

        All players are equal - topology defines their communication targets.
        No role-based separation; each player sends to their topology targets.

        Returns:
            Dict mapping player_id -> Ray actor handle
        """
        ensure_ray(self.config.ray)
        handles = {}

        RemoteNodeActor = ray.remote(NodeActor)

        # simulation.yml exposes these settings, but they used to be ignored.
        # Ray therefore applied its defaults (no restart and no task retry), so
        # a single transient actor/RPC failure aborted the whole simulation.
        actor_options = copy.deepcopy(self.config.ray.get("actor_options") or {})
        supported_actor_options = {
            "max_restarts",
            "max_task_retries",
            "max_concurrency",
        }
        unknown_options = set(actor_options) - supported_actor_options
        if unknown_options:
            raise ValueError(
                "Unsupported ray.actor_options: %s"
                % ", ".join(sorted(unknown_options))
            )

        for player_id, player_cfg in self.config.players.items():
            player_class = load_class(player_cfg["class"])
            config_data = copy.deepcopy(player_cfg["config"])
            seed = self.config.setting.get("seed")
            if seed is not None:
                # setting.seed is the single source of truth for reproducibility;
                # it is injected into every player's extras so stochastic
                # players derive a deterministic per-agent RNG from it.
                config_data.setdefault("extras", {})["seed"] = seed

            player_config = PlayerConfig(
                name=player_cfg["name"], **config_data
            )

            # Single source of truth for output paths: setting.record_path.
            # NodeActor storage / checkpoint / monitoring paths are derived from
            # it here so configs no longer repeat the same path in players.yml
            # and persona.yml (which inevitably drift apart).
            persona_config = copy.deepcopy(player_cfg["persona"])
            record_root = self.config.setting["record_path"]
            proxy = persona_config.setdefault("proxy", {})
            for section, overrides in derive_persona_output_paths(
                record_root, player_id
            ).items():
                proxy.setdefault(section, {}).update(overrides)

            actor_name = get_actor_name(self.config.setting["name"], player_id)
            handle = RemoteNodeActor.options(
                **actor_options,
                num_cpus=0,  # I/O-bound actors: don't reserve CPU scheduling slots
                name=actor_name,
                lifetime="detached",
                namespace=self.config.ray["namespace"],
            ).remote(
                player_class=player_class,
                player_config=player_config,
                persona_config=persona_config,
                node_spec=self.topology.nodes[player_id],
            )

            handles[player_id] = handle
            logger.debug("    Launched: %s", actor_name)

        logger.info("    Launched %d actor(s)", len(handles))
        return handles

    # =========================================================================
    # Simulation Lifecycle
    # =========================================================================

    async def setup(self) -> None:
        """
        Set up the simulation: create and launch NodeActor Ray actors.

        All players are equal - topology defines their communication.
        """
        logger.info("Setting up simulation: %s", self.simulation_id)

        # Initialize Ray
        ensure_ray(self.config.ray)

        # Compile the raw topology block into the one static Topology object.
        self.topology = compile_topology(
            topology_config=self.config.topology,
            player_configs=self.config.players,
            total_rounds=self.config.setting["total_rounds"],
        )
        self.topology_controller = self._build_controller(self.topology.controller)
        self.round_transition_controller = self._build_controller(
            self.topology.round.transition_controller
        )

        # Launch all NodeActors (topology-driven, no role separation)
        self.player_persona_handles = self._launch_player_personas()

        # Initialize all NodeActor actors
        init_futures = [
            h.initialize.remote() for h in self.player_persona_handles.values()
        ]
        ray.get(init_futures)

        # Setup topology connections for message passing
        self._setup_topology()

        logger.info("    Total players: %d", len(self.player_persona_handles))
        self.status = SimulatorStatus.READY

        # Scaling observation: the run's shape is known here, so start the
        # collector and record how many actors / agent classes the run carries.
        self.metrics = RunMetrics(
            simulation_id=self.simulation_id,
            seed=self.config.setting.get("seed"),
            total_rounds=self.config.setting["total_rounds"],
        )
        self.metrics.note_topology_shape(
            n_actors=len(self.player_persona_handles),
            n_agent_classes=len(self.config.players),
        )
        self.metrics.start_run()
        # The three setup barriers are one ray.get each (initialize / set_topology
        # / set_peer_handles), each collecting one object per actor.
        for _ in range(3):
            self.metrics.note_ray_get(self.metrics.n_actors)
        logger.info("    Setup complete")

    @staticmethod
    def _build_controller(spec):
        """Instantiate a configured runtime controller, if present."""
        if spec is None:
            return None
        controller_class = load_class(spec.class_path)
        return controller_class(**dict(spec.config))

    def _validate_topology_decision(self, decision: TopologyDecision) -> None:
        """Require an active/skipped partition of all declared edges."""
        all_edge_ids = {edge.id for edge in self.topology.edges}
        active = set(decision.active_edge_ids)
        skipped = set(decision.skipped_edge_ids)
        unknown = (active | skipped) - all_edge_ids
        if unknown:
            raise ValueError(
                f"TopologyController returned unknown edge ids: {sorted(unknown)}"
            )
        overlap = active & skipped
        if overlap:
            raise ValueError(
                f"TopologyController returned both active and skipped: {sorted(overlap)}"
            )
        missing = all_edge_ids - active - skipped
        if missing:
            raise ValueError(
                "TopologyController must classify every edge; missing: "
                + f"{sorted(missing)}"
            )

    def _push_active_senders(self, active_edge_ids) -> None:
        """Send each target node the sender set implied by active edges."""
        active = set(active_edge_ids)
        expected = {node_id: set() for node_id in self.topology.nodes}
        for edge in self.topology.edges:
            if edge.id in active:
                expected[edge.target_node].add(edge.source_node)
        futures = [
            self.player_persona_handles[node_id].set_active_senders.remote(
                sorted(expected[node_id])
            )
            for node_id in self.topology.nodes
            if node_id in self.player_persona_handles
        ]
        if futures:
            ray.get(futures)

    def _initial_topology_decision(self, round_num: int) -> TopologyDecision:
        """Build and validate the start-of-round topology decision."""
        decision = self.topology_controller.initial_decision(self.topology, round_num)
        self._validate_topology_decision(decision)
        self._push_active_senders(decision.active_edge_ids)
        self._topology_control_state = TopologyControlState(
            round_num=round_num,
            active_edge_ids=frozenset(decision.active_edge_ids),
            skipped_edge_ids=frozenset(decision.skipped_edge_ids),
        )
        return decision

    def _validate_round_transition(self, transition: RoundTransition) -> None:
        """Validate that a round transition only addresses existing ports."""
        for envelope in transition.envelopes:
            source = envelope.source
            target = envelope.target
            source_node = self.topology.nodes.get(source.node_id)
            target_node = self.topology.nodes.get(target.node_id)
            if source_node is None or not source_node.has_output_port(source.port_id):
                raise ValueError(
                    f"RoundEnvelope {envelope.envelope_id!r} has invalid source "
                    f"{source.node_id}.{source.port_id}"
                )
            if target_node is None or not target_node.has_input_port(target.port_id):
                raise ValueError(
                    f"RoundEnvelope {envelope.envelope_id!r} has invalid target "
                    f"{target.node_id}.{target.port_id}"
                )

    def _inject_pending_round_envelopes(self, round_num: int) -> None:
        """Deliver pending cross-round envelopes to target NodeActors."""
        if not self._pending_round_envelopes:
            return
        grouped: Dict[str, List[Any]] = {}
        for envelope in self._pending_round_envelopes:
            if envelope.round_num != round_num:
                raise ValueError(
                    f"RoundEnvelope {envelope.envelope_id!r} targets round "
                    f"{envelope.round_num}, current round is {round_num}"
                )
            grouped.setdefault(envelope.target.node_id, []).append(envelope)
        futures = []
        for node_id, envelopes in grouped.items():
            handle = self.player_persona_handles.get(node_id)
            if handle is None:
                raise ValueError(f"No NodeActor exists for round envelope target {node_id!r}")
            futures.append(handle.receive_round_envelopes.remote(envelopes))
        if futures:
            ray.get(futures)
        self._pending_round_envelopes = []

    def _apply_initial_round_transition(self, round_num: int) -> None:
        """Apply the controller's first-round transition when applicable."""
        if self.round_transition_controller is None:
            return
        if round_num != 1 or self._last_round_transition is not None:
            return
        transition = self.round_transition_controller.initial_round_transition(
            self.topology, round_num, self.topology.round.num_rounds
        )
        self._validate_round_transition(transition)
        self._pending_round_envelopes = list(transition.envelopes)
        self._last_round_transition = transition

    def _apply_next_round_transition(
        self,
        round_num: int,
        round_outputs: Dict[str, Any],
    ) -> None:
        """Call the round transition controller after one round completes."""
        if self.round_transition_controller is None:
            return
        previous = self._last_round_transition or RoundTransition(round_idx=round_num)
        transition = self.round_transition_controller.next_round_transition(
            self.topology,
            round_num,
            self.topology.round.num_rounds,
            round_outputs,
            previous,
        )
        self._validate_round_transition(transition)
        self._pending_round_envelopes = list(transition.envelopes)
        self._last_round_transition = transition
        self._stop_requested = bool(transition.stop_after_this_round)

    def _setup_topology(self) -> None:
        """
        Configure topology for all players.

        Step 1: set_topology — sends each actor only its LOCAL topology slice
                {targets: [...], senders: [...]} instead of the full connections
                dict. Reduces IPC payload from O(N) per actor to O(targets+senders)
                per actor, eliminating O(N²) total transfer at large N.

        Step 2: set_peer_handles — sends each actor only the Ray handles for its
                topology targets (pre-filtered subset, not the full player dict).

        Both steps submit all remote calls concurrently and wait with a single ray.get().
        Step 1 must complete on all actors before Step 2 is submitted,
        because set_peer_handles may reference topology-derived state inside the actor.

        Also saves the initial topology diagram as round 0 (before simulation starts).
        """
        logger.info("    Setting up topology...")

        # Step 1: send each actor only its own local topology slice
        # (targets = who it sends to, senders = who sends to it)
        topology_futures = []
        for player_id, h in self.player_persona_handles.items():
            local_slice = {
                "targets": self.topology.get_targets(player_id),
                "senders": self.topology.get_senders(player_id),
            }
            topology_futures.append(h.set_topology.remote(local_slice))
        ray.get(topology_futures)

        # Step 2: send each actor only its target handles (pre-filtered subset)
        peer_futures = []
        for player_id, h in self.player_persona_handles.items():
            targets = self.topology.get_targets(player_id)
            target_handles = {
                t: self.player_persona_handles[t]
                for t in targets
                if t in self.player_persona_handles
            }
            peer_futures.append(h.set_peer_handles.remote(target_handles))
        ray.get(peer_futures)

        # Save initial topology diagram as round 0 (before simulation starts)
        diagrams_dir = os.path.join(self.config.setting["record_path"], "diagrams")
        self.topology.save_round_diagram(diagrams_dir, round_num=0)

    def _update_actor_topology_slices(
        self,
        player_ids: Optional[List[str]] = None,
    ) -> None:
        """Push local topology slices and handles after a structural change.

        Legacy helper retained for callers that compile and install a new
        Topology between rounds. Runtime edge activation should use
        TopologyController instead of calling this method.
        """
        if player_ids is None:
            player_ids = list(self.player_persona_handles.keys())

        # Step 1: push new {targets, senders} slices to all affected actors
        topology_futures = []
        for pid in player_ids:
            if pid not in self.player_persona_handles:
                continue
            h = self.player_persona_handles[pid]
            local_slice = {
                "targets": self.topology.get_targets(pid),
                "senders": self.topology.get_senders(pid),
            }
            topology_futures.append(h.set_topology.remote(local_slice))

        if topology_futures:
            ray.get(topology_futures)

        # Step 2: push updated peer handle subsets (needed for new target edges)
        # Only actors whose targets changed need new handles, but we update all
        # affected actors for safety (set_peer_handles is idempotent).
        peer_futures = []
        for pid in player_ids:
            if pid not in self.player_persona_handles:
                continue
            h = self.player_persona_handles[pid]
            targets = self.topology.get_targets(pid)
            target_handles = {
                t: self.player_persona_handles[t]
                for t in targets
                if t in self.player_persona_handles
            }
            peer_futures.append(h.set_peer_handles.remote(target_handles))

        if peer_futures:
            ray.get(peer_futures)

    def phase_execute(
        self,
        round_num: int,
        level_handles: Dict[str, ray.actor.ActorHandle],
        **kwargs,
    ) -> Dict[str, Any]:
        """
        PHASE 1: EXECUTE - Players run operate() in parallel.

        Submits operate() calls to all players via Ray .remote().
        Returns immediately - actual execution is parallel.

        Args:
            round_num: Current round number
            level_handles: Dict of player_id -> actor handle to execute
            **kwargs: Additional parameters (e.g., level) passed to operate()

        Returns:
            Dict with futures and ref_to_player for phase_collect()
        """
        self.current_phase = RoundPhase.EXECUTING

        operate_futures = {}
        ref_to_player = {}
        for player_id, handle in level_handles.items():
            future = handle.operate.remote(round_num, **kwargs)
            operate_futures[player_id] = future
            ref_to_player[future] = player_id

        return {
            "futures": operate_futures,
            "ref_to_player": ref_to_player,
        }

    def phase_collect(self, execute_result: Dict[str, Any]) -> Dict[str, Any]:
        """
        PHASE 2: COLLECT - Wait for all operate() to complete.

        Gathers TurnResults AND pending Info lists from all players in this level.

        operate() returns a (TurnResult, pending_infos) tuple, so a single ray.get()
        retrieves both the result and the pending Info units — eliminating the
        separate collect_pending_infos() IPC wave that previously followed.

        Args:
            execute_result: Output from phase_execute() containing futures

        Returns:
            Dict with:
              turn_results: player_id -> TurnResult
              all_info_lists: flat list-of-lists, one inner list per actor,
                              each element is a dict {info, sender_id, target_ids, round_num}
        """
        futures = execute_result["futures"]
        ref_to_player = execute_result["ref_to_player"]

        # Single ray.get(): each result is (TurnResult, List[Dict])
        refs = list(futures.values())
        collect_t0 = time.perf_counter()
        all_results = ray.get(refs)
        collect_ms = (time.perf_counter() - collect_t0) * 1000.0
        if self.metrics is not None:
            self.metrics.note_ray_get(len(refs))

        turn_results = {}
        all_info_lists = []
        for ref, (turn_result, info_list) in zip(refs, all_results):
            player_id = ref_to_player[ref]
            turn_results[player_id] = turn_result
            all_info_lists.append(info_list)

        return {
            "turn_results": turn_results,
            "all_info_lists": all_info_lists,
            "pending_count": 0,
            # Wall time actually spent blocked in ray.get — the barrier cost.
            "collect_ms": collect_ms,
        }

    def phase_dispatch(
        self,
        all_info_lists: List[List[Dict[str, Any]]],
        active_edge_ids=None,
    ) -> None:
        """
        PHASE 3: DISPATCH - Encode Info→Message→SimPacket via CommunicationChannel.

        Architecture (Proxy-Centric Design):

        SEND (from bundled operate() return value — no separate IPC wave):
            phase_collect() unpacks (TurnResult, pending_infos) from each operate() call.
            pending_infos is passed here directly as all_info_lists.

        RECEIVE (dispatch via channel → proxy):
            Simulator → channel.encode_and_deliver(messages, handles)
                       → target_persona.receive_message(decoded_message)
                       → persona.message_proxy.handle_incoming(message)  [proxy→Info]

        When target persona.operate() is called:
            proxy.get_received_senders()                   [proxy provides data]
            player.is_received_ready(received_senders)     [player decides]
            proxy.get_received_infos()                     [proxy dequeues]
            player.receive_info(info)                      [single delivery]

        Ownership boundaries:
            Simulator owns Channel (encoding, routing, logging)
            NodeActor owns Proxy (queuing, readiness tracking)

        This ensures Level N messages arrive before Level N+1 starts.

        Args:
            all_info_lists: Output from phase_collect()["all_info_lists"].
                            Each element is a list of Info dicts from one actor:
                            [{info, sender_id, target_ids, round_num}, ...]
        """
        # Build Messages from Info units via build_message_from_info()
        # (proxy-layer helper — NOT a Channel method)
        all_messages = []
        for info_list in all_info_lists:
            for info_data in info_list:
                info = info_data["info"]
                sender_id = info_data["sender_id"]
                target_ids = info_data["target_ids"]
                round_num = info_data["round_num"]

                for target_id in target_ids:
                    if active_edge_ids is not None:
                        edge_id = self.topology.get_edge_id(sender_id, target_id)
                        if edge_id not in active_edge_ids:
                            continue
                    message = build_message_from_info(
                        info=info,
                        sender_id=sender_id,
                        target_id=target_id,
                        round_num=round_num,
                    )
                    all_messages.append(message)

        # Dispatch via CommunicationChannel
        if all_messages:
            dispatch_refs = self.communication.encode_and_deliver(
                messages=all_messages,
                handles=self.player_persona_handles,
            )
            # One ref per delivery RPC (messages to the same recipient in this
            # wave share a single batched call). Recorded so the scaling
            # metrics show the actual RPC count, not the message count.
            self._last_dispatch_rpcs = len(dispatch_refs)
            if self.metrics is not None:
                self.metrics.note_ray_get(len(dispatch_refs))
            # Wait for all deliveries before the next level starts
            if dispatch_refs:
                ray.get(dispatch_refs)
        else:
            self._last_dispatch_rpcs = 0

    async def run_round(self, round_num: int) -> Dict[str, Any]:
        """
        Execute one simulation round with level-based execution ordering.

        ┌─────────────────────────────────────────────────────────────────────┐
        │                    ROUND EXECUTION FLOW                             │
        ├─────────────────────────────────────────────────────────────────────┤
        │  For each level (Level 0 → Level 1 → ... → Level N):               │
        │                                                                     │
        │  1. EXECUTE: NodeActors run operate() in parallel                  │
        │              └─► NodeState readiness check + mailbox delivery      │
        │              └─► Node → Player.perceive() → decide() → act()       │
        │              └─► Info units collected from Player.pending_info     │
        │                                                                     │
        │  2. COLLECT: Wait for all operate() to complete                    │
        │              └─► Gather TurnResults from all players               │
        │                                                                     │
        │  3. DISPATCH: Encode Info→Message→SimPacket, deliver to targets│
        │              └─► build_message_from_info(info) → Message               │
        │              └─► channel.encode(Message) → SimPacket → ray.remote    │
        │              └─► handle_incoming(Message) queues Info in receive_queue│
        │                                                                     │
        │  Then proceed to next level...                                     │
        └─────────────────────────────────────────────────────────────────────┘

        Args:
            round_num: Current round number (1-indexed)

        Returns:
            Round results containing round, round_clock, execution_levels
        """
        self.round_clock.tick_start()
        self.current_round = round_num

        # Bootstrap round = the first round THIS process executes. Level-0
        # initiators have no inbound queue yet in that round (their
        # predecessors only emit later in the round, or never), so they must
        # not be required to satisfy the readiness invariant. Hardcoding this
        # to ``round_num == 1`` broke resumed runs, whose first executed round
        # is N > 1.
        is_bootstrap_round = not self._executed_any_round
        self._executed_any_round = True

        # Compatibility seam: dynamic active/skip edges now belong to the
        # TopologyController; structural changes require a new compiled Topology.
        self.update_topology(round_num)

        execution_levels = self.topology.get_execution_levels()
        self._apply_initial_round_transition(round_num)
        self._inject_pending_round_envelopes(round_num)
        if self.topology_controller is not None:
            self._initial_topology_decision(round_num)

        # Scaling observation for this round (pure timing/counters, no behaviour
        # change). Phase costs and RPC/message volume are the first questions
        # when a study asks "what breaks as the agent count grows".
        round_t0 = time.perf_counter()
        execute_ms = collect_ms = dispatch_ms = 0.0
        operate_calls = 0
        messages = 0
        deliveries = 0
        max_fanout = 0
        executed_levels = 0
        agents_active = 0
        stop_after_level = False
        round_turn_results: Dict[str, Any] = {}

        for level, level_players in enumerate(execution_levels):
            level_handles = {
                pid: self.player_persona_handles[pid]
                for pid in level_players
                if pid in self.player_persona_handles
            }
            operate_calls += len(level_handles)
            executed_levels += 1
            agents_active += len(level_handles)

            # ─────────────────────────────────────────────────────────────────
            # PHASE 1: EXECUTE - Players run operate() in parallel
            # ─────────────────────────────────────────────────────────────────
            phase_t0 = time.perf_counter()
            execute_result = self.phase_execute(
                round_num,
                level_handles,
                level=level,
                bootstrap=is_bootstrap_round,
            )

            # ─────────────────────────────────────────────────────────────────
            # PHASE 2: COLLECT - Wait for all operate() to complete
            # operate() returns (TurnResult, pending_infos) — both collected here
            # ─────────────────────────────────────────────────────────────────
            collect_result = self.phase_collect(execute_result)
            round_turn_results.update(collect_result["turn_results"])
            phase_t1 = time.perf_counter()

            # ─────────────────────────────────────────────────────────────────
            # PHASE 3: DISPATCH - Encode Info→Message→SimPacket, deliver to targets
            # Uses pending_infos bundled into phase_collect result (no extra IPC wave)
            # ─────────────────────────────────────────────────────────────────
            active_edge_ids = None
            if self.topology_controller is not None:
                decision = self.topology_controller.decide(
                    self.topology,
                    self._topology_control_state,
                    list(level_players),
                    collect_result["turn_results"],
                    round_num,
                )
                self._validate_topology_decision(decision)
                self._topology_control_state = TopologyControlState(
                    round_num=round_num,
                    active_edge_ids=frozenset(decision.active_edge_ids),
                    skipped_edge_ids=frozenset(decision.skipped_edge_ids),
                )
                self._push_active_senders(decision.active_edge_ids)
                active_edge_ids = set(decision.active_edge_ids)
                stop_after_level = decision.stop

            self.phase_dispatch(
                collect_result["all_info_lists"],
                active_edge_ids=active_edge_ids,
            )
            phase_t2 = time.perf_counter()
            deliveries += self._last_dispatch_rpcs

            execute_ms += (phase_t1 - phase_t0) * 1000.0 - (
                collect_result.get("collect_ms", 0.0)
            )
            collect_ms += collect_result.get("collect_ms", 0.0)
            dispatch_ms += (phase_t2 - phase_t1) * 1000.0

            for info_list in collect_result["all_info_lists"]:
                for info_data in info_list:
                    targets = info_data.get("target_ids") or []
                    if active_edge_ids is not None:
                        sender_id = info_data["sender_id"]
                        targets = [
                            target_id
                            for target_id in targets
                            if self.topology.get_edge_id(sender_id, target_id)
                            in active_edge_ids
                        ]
                    messages += len(targets)
                    max_fanout = max(max_fanout, len(targets))
            if stop_after_level:
                break

        if self.metrics is not None:
            self.metrics.record_round(
                RoundMetrics(
                    round=round_num,
                    wall_ms=(time.perf_counter() - round_t0) * 1000.0,
                    execute_ms=execute_ms,
                    collect_ms=collect_ms,
                    dispatch_ms=dispatch_ms,
                    levels=executed_levels,
                    agents_active=agents_active,
                    operate_calls=operate_calls,
                    messages=messages,
                    # Delivery RPCs actually issued: messages bound for the same
                    # recipient in one wave share a single batched call.
                    deliveries=deliveries,
                    max_fanout=max_fanout,
                    driver_rss_mb=RunMetrics.driver_rss_mb(),
                    object_store_used_mb=RunMetrics.object_store_used_mb(),
                )
            )

        self._apply_next_round_transition(round_num, round_turn_results)

        # ─────────────────────────────────────────────────────────────────────
        # PHASE 4: RECORD - Save topology diagram (rate-limited to reduce I/O)
        # ─────────────────────────────────────────────────────────────────────────
        save_interval = self.config.setting["save_diagram_interval"]
        if save_interval > 0 and round_num % save_interval == 0:
            diagrams_dir = os.path.join(self.config.setting["record_path"], "diagrams")
            self.topology.save_round_diagram(diagrams_dir, round_num=round_num)

        # Finalize round
        self.round_clock.tick_end()
        self.current_phase = RoundPhase.COMPLETE

        round_results = {
            "round": round_num,
            "round_clock": self.round_clock,
            "execution_levels": execution_levels,
        }
        self.history.append(round_results)

        # This marker is written only after every execution level and message
        # dispatch completed.  It is intentionally simulator-owned instead of
        # inferred from scenario-specific folders such as ``records/market``.
        write_resume_checkpoint(
            self.config.setting["record_path"], round_num
        )

        return round_results

    async def run(
        self,
        *,
        resume: bool = False,
        fresh: bool = False,
    ) -> List[Dict[str, Any]]:
        """Run the complete simulation.

        Resume policy (explicit and fail-loud)
        --------------------------------------
        A run writes into ``setting.record_path`` and its sibling directories
        (``communication`` / ``monitoring`` / ``checkpoints``).  Previously the
        round loop auto-detected completed rounds and silently continued at
        round N+1, which mixes two datasets in one directory *and* re-creates
        every actor from config defaults — ``save_state``/``load_state`` exist
        but no caller restores them, so player state restarts from its
        initial values.  The policy is now:

        * default: completed rounds already on disk → raise, so the caller
          chooses deliberately;
        * ``fresh=True``: delete the previous run's output directories first,
          then start at round 1;
        * ``resume=True``: continue from the last completed round + 1, with the
          state-reset caveat above.

        Args:
            resume: continue an interrupted run (see caveat above).
            fresh: discard previous output and start from round 1.

        Returns:
            List of recent round results (from bounded history deque)
        """
        logger.info("Starting simulation: %s", self.simulation_id)
        self.status = SimulatorStatus.RUNNING

        total_rounds = self.config.setting["total_rounds"]
        record_path = self.config.setting["record_path"]

        if fresh:
            removed = _clear_run_outputs(record_path)
            logger.info(
                "    --fresh: cleared %d previous output dir(s): %s",
                len(removed),
                ", ".join(removed) if removed else "(nothing to clear)",
            )

        # Detect already-completed rounds from on-disk data
        completed_rounds = detect_resume_round(record_path)
        if completed_rounds > 0 and not resume and not fresh:
            raise RuntimeError(
                f"record_path {record_path!r} already holds {completed_rounds} "
                "completed round(s) from a previous run. Refusing to mix two "
                "runs in one directory. Choose one explicitly:\n"
                "  * continue it   : pass resume=True / `--resume` "
                "(actor state restarts from config defaults)\n"
                "  * restart clean : pass fresh=True / `--fresh` "
                "(deletes records/ communication/ monitoring/ checkpoints/)\n"
                "  * or set setting.record_path to a new directory."
            )

        start_round = completed_rounds + 1 if resume else 1
        if resume and completed_rounds > 0:
            logger.warning(
                "    Resume: %d completed round(s) on disk → starting at round %d. "
                "Agent state is re-initialised from config, not restored from disk.",
                completed_rounds,
                start_round,
            )
        if start_round > total_rounds:
            logger.info(
                "    All %d rounds already completed. Nothing to run.", total_rounds
            )
            self.status = SimulatorStatus.TERMINATED
            return self.history.recent

        _write_run_manifest(self.config, self.simulation_id, record_path)

        # NOTE: Don't accumulate all_results in memory - use self.history (HistoryBuffer)
        # Full history is already persisted via HistoryBuffer cold storage
        for round_num in range(start_round, total_rounds + 1):
            logger.info("    Round %d/%d", round_num, total_rounds)

            await self.run_round(round_num)

            logger.debug("        Round %d complete", round_num)
            if self._stop_requested:
                logger.info("    RoundTransitionController requested stop after round %d", round_num)
                break

        # Flush remaining items (hot deque + pending_cold) to disk so that
        # load_rounds() and count_experiment_rounds() see the complete dataset.
        self.history.flush()
        self._publish_metrics()

        self.status = SimulatorStatus.TERMINATED
        logger.info("Simulation completed successfully")

        # Return recent history (from hot storage)
        return self.history.recent

    # NOTE: resume-scanning helpers (_detect_resume_round,
    # _max_persisted_message_round, _write_resume_checkpoint) moved to
    # ``masim.simulator.resume_scanner`` — they are pure stdlib disk
    # helpers with no simulator state, and lived here only for historical
    # reasons.  Call sites now use ``resume_scanner.detect_resume_round``
    # and ``resume_scanner.write_resume_checkpoint`` directly.

    def _publish_metrics(self) -> None:
        """Finish the scaling-metrics collector and write it next to the run.

        Idempotent: both ``run()`` and ``shutdown()`` call it (the Streamlit
        runner drives ``run_round()`` directly and never calls ``run()``), and
        it must never raise — observation must not be able to break a run.
        """
        if self.metrics is None or self._metrics_written:
            return
        self.metrics.finish_run()
        self.metrics.log_summary()
        try:
            monitoring_root = derive_persona_output_paths(
                self.config.setting["record_path"]
            )["monitoring"]["record_path"]
            self.metrics.write(os.path.join(monitoring_root, "run_metrics.json"))
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("Scaling metrics not persisted: %s", exc)
        self._metrics_written = True

    async def shutdown(self) -> None:
        """Shutdown simulation and release resources."""
        logger.info("Shutting down simulation: %s", self.simulation_id)

        # Flush remaining round-result history to disk.  SimulationRunner calls
        # run_round() individually (bypassing GeneralSimulator.run()), so the
        # in-run() flush may never execute.  Calling flush() here guarantees
        # data integrity regardless of the execution path.  The method is
        # idempotent — a double call (from run() + shutdown()) is harmless.
        self.history.flush()
        self._publish_metrics()

        # NodeActors use detached lifetime, so invoking their shutdown method does
        # not terminate the actor process.  Always kill them afterwards; leaving
        # detached actors around leaks workers and IPC resources across runs and
        # is especially damaging to Ray's Plasma store on Windows.
        handles = list(self.player_persona_handles.values())
        ray_healthy = self._local_ray_control_plane_alive()
        try:
            if ray_healthy:
                shutdown_futures = []
                for handle in handles:
                    try:
                        shutdown_futures.append(handle.shutdown.remote())
                    except Exception as exc:
                        logger.warning("Could not request actor shutdown: %s", exc)

                # Resolve independently so one unavailable actor cannot prevent
                # healthy actors from completing their own cleanup.
                for future in shutdown_futures:
                    try:
                        ray.get(future)
                    except Exception as exc:
                        logger.warning("Actor cleanup did not complete: %s", exc)
        finally:
            if ray_healthy:
                for handle in handles:
                    try:
                        ray.kill(handle, no_restart=True)
                    except Exception as exc:
                        logger.debug("Actor was already unavailable during kill: %s", exc)
                ray.shutdown()
            elif ray.is_initialized():
                # Submitting actor RPCs after the local GCS has died blocks for
                # Ray's 60-second reconnect timeout and can end in a Windows
                # native access violation.  At this point there is no control
                # plane left with which to perform graceful actor cleanup.
                logger.warning(
                    "Ray GCS is unavailable; skipping remote cleanup to avoid "
                    "the reconnect/access-violation failure path"
                )
            self.player_persona_handles.clear()
            self.status = SimulatorStatus.TERMINATED

        logger.info("    Shutdown complete")

    @staticmethod
    def _local_ray_control_plane_alive() -> bool:
        """Best-effort, non-RPC health check for a locally started Ray GCS."""
        if not ray.is_initialized():
            return False
        try:
            from ray._private import worker
            from ray._private.ray_constants import PROCESS_TYPE_GCS_SERVER

            node = worker._global_node
            if node is None:
                # A remote Ray cluster has no local GCS process to inspect.
                return True
            return any(
                process_type == PROCESS_TYPE_GCS_SERVER
                for process_type, _process in node.live_processes()
            )
        except Exception:
            # Keep compatibility with Ray releases whose private process
            # bookkeeping differs; normal graceful cleanup remains preferable.
            return True

    # =========================================================================
    # Utility Methods
    # =========================================================================

    def get_round_history(self, round_num: int) -> Optional[Dict[str, Any]]:
        """Get historical data for a specific round."""
        for record in self.history:
            if "round" in record and record["round"] == round_num:
                return record
        return None

    def get_status(self) -> Dict[str, Any]:
        """
        Get current simulation status including round clock metrics.
        """
        return {
            "simulation_id": self.simulation_id,
            "status": self.status.name,
            "current_round": self.current_round,
            "current_phase": self.current_phase.name,
            "total_rounds": self.config.setting["total_rounds"],
            "player_count": len(self.player_persona_handles),
            "round_clock": self.round_clock.to_dict(),
        }

    def get_player_handle(self, player_id: str) -> Optional[ray.actor.ActorHandle]:
        """Get Ray actor handle for a specific player."""
        if player_id not in self.player_persona_handles:
            return None
        return self.player_persona_handles[player_id]


# =============================================================================
# General Simulation Runner + CLI Entry
# =============================================================================


class GeneralSimulationRunner(BaseSimulationRunner):
    """Scenario runner paired with :class:`GeneralSimulator`.

    Handles the full lifecycle of a Ray-backed simulation run driven from
    a YAML config: simulator setup, round execution, and shutdown. Used by
    the module-level :func:`run` convenience function and programmatic
    callers.

    Programmatic usage::

        from masim.simulator.general_simulator import GeneralSimulationRunner

        runner = GeneralSimulationRunner.from_config(
            "path/to/simulation.yml"
        )
        await runner.execute()
    """

    def _build_simulator(self, config: SimulationConfig) -> "GeneralSimulator":
        return GeneralSimulator(config)


# ---------------------------------------------------------------------------
# CLI shell — optional entry point for applications
# ---------------------------------------------------------------------------

_BANNER_WIDTH = 70


def _print_banner(
    scenario: str,
    variant: str,
    total_rounds: int,
    phenomenon: Optional[str] = None,
) -> None:
    """Print the standard simulation startup banner."""
    sep = "=" * _BANNER_WIDTH
    print(f"\n{sep}")
    print(f"{scenario} Simulation - {variant} Agents")
    print(sep)
    if phenomenon:
        print(f"Phenomenon: {phenomenon}")
    print(f"Rounds:     {total_rounds}")
    print(f"{sep}\n")


def run(
    *,
    scenario: str,
    default_config: str,
    variant: Optional[str] = None,
    phenomenon: Optional[str] = None,
    load_env: bool = True,
) -> None:
    """Universal CLI entry point for :class:`GeneralSimulator` scenarios.

    Application entry points may call this function. Knowledge preprocessing
    has been removed from the core; the YAML config is loaded, validated and
    driven through the same runner for any scenario.

    Parameters
    ----------
    scenario : str
        Human-readable scenario name printed in the banner
        (e.g. ``"my-simulation"``).
    default_config : str
        Config path used when caller omits ``-c``. Always relative to the
        project root (e.g. ``"path/to/simulation.yml"``).
    variant : str, optional
        Variant label for the banner. Auto-detected from the config path
        when omitted (e.g. ``.../LLM/simulation.yml`` → ``"LLM"``).
    phenomenon : str, optional
        One-line phenomenon description shown in the banner.
    load_env : bool
        When ``True`` (default), call :func:`dotenv.load_dotenv` before
        any preprocessing. Pass ``False`` only for pure-Rule scenarios
        that require no API keys.

    CLI flags
    ---------
    ``-c/--config``   config path (defaults to ``default_config``)
    ``-r/--rounds``   override ``setting.total_rounds``
    ``--resume``      continue an interrupted run (agent state is reset)
    ``--fresh``       delete the previous run's output, start at round 1
                      (mutually exclusive with ``--resume``)

    With neither ``--resume`` nor ``--fresh``, a ``record_path`` that already
    holds completed rounds makes the run fail with an actionable message
    instead of silently skipping rounds and mixing two datasets.
    """
    # Delayed imports: keep base module import free of dotenv / argparse
    # side effects so ``from masim.simulator.general_simulator import GeneralSimulator``
    # stays cheap for tests and notebooks.
    import argparse
    import asyncio
    import traceback

    from masim.simulator.base import detect_variant
    from masim.simulator.config_schema import validate_simulation_config
    from masim.utils.config import load_config, setup_logging

    if load_env:
        from dotenv import load_dotenv
        load_dotenv()

    setup_logging()

    # ── CLI parsing ──────────────────────────────────────────────────────
    parser = argparse.ArgumentParser(description=f"Run {scenario} Simulation")
    parser.add_argument(
        "-c", "--config", type=str, default=default_config,
        help="Path to the simulation YAML config",
    )
    parser.add_argument(
        "-r", "--rounds", type=int, default=None,
        help="Override total_rounds in the config",
    )
    resume_group = parser.add_mutually_exclusive_group()
    resume_group.add_argument(
        "--resume", action="store_true",
        help=(
            "Continue an interrupted run from the last completed round found "
            "under setting.record_path. Agent state is re-initialised from "
            "config (player state is NOT restored from disk)."
        ),
    )
    resume_group.add_argument(
        "--fresh", action="store_true",
        help=(
            "Delete the previous run's output directories "
            "(records/ communication/ monitoring/ checkpoints/) and start "
            "from round 1."
        ),
    )
    args = parser.parse_args()

    # ── Config load + optional round override ────────────────────────────
    yaml_config = load_config(args.config)
    # Boundary-validate against pydantic v2 schema so shape/type errors
    # surface here (with a full field-path trace) rather than as opaque
    # KeyErrors mid-way through Ray actor construction.
    validate_simulation_config(yaml_config)
    config = SimulationConfig(**yaml_config)
    if args.rounds:
        config.setting["total_rounds"] = args.rounds

    resolved_variant = variant or detect_variant(args.config)

    _print_banner(
        scenario, resolved_variant, config.setting["total_rounds"],
        phenomenon,
    )

    # ── Runner lifecycle ─────────────────────────────────────────────────
    runner = GeneralSimulationRunner(config)
    try:
        asyncio.run(runner.execute(resume=args.resume, fresh=args.fresh))
        sep = "=" * _BANNER_WIDTH
        print(f"\n{sep}")
        print(f"Simulation Complete! Rounds: {config.setting['total_rounds']}")
        print(sep)
    except Exception:
        sep = "=" * _BANNER_WIDTH
        print(f"\n{sep}")
        print("SIMULATION FAILED WITH ERROR:")
        print(sep)
        traceback.print_exc()
        raise

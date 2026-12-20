"""Pydantic v2 boundary schema for simulation.yml validation.

Design rationale
----------------

The runtime :class:`~masim.simulator.base.SimulationConfig` is a plain
``@dataclass`` that wraps six top-level dicts (``setting``, ``ray``,
``players``, ``topology``, ``environment``, ``communication``).
Downstream code (Simulator/NodeActor/Player) reaches into
those dicts with untyped ``.get(...)`` / ``[key]`` accesses everywhere,
so tightening the dataclass fields into structured types would ripple
into hundreds of call sites.

This module keeps the runtime dataclass unchanged and instead validates
the raw YAML **at the boundary** — the moment we cross from the
external world (a YAML file, a Streamlit form submission, a customized
bundle writer) into the simulation core.  Validation catches
misconfigurations *before* Ray actors spin up (where errors are hard to
attribute) and provides one authoritative schema definition that
documents the config format for humans.

Usage
-----

>>> from masim.utils.config import load_config
>>> from masim.simulator.config_schema import validate_simulation_config
>>> cfg = load_config("path/to/simulation.yml")
>>> validate_simulation_config(cfg)   # raises pydantic.ValidationError on bad shape
>>> sim_config = SimulationConfig(**cfg)

Or use the convenience helper that combines load + validate:

>>> from masim.simulator.config_schema import load_and_validate_config
>>> sim_config = load_and_validate_config("path/to/simulation.yml")

Contract
--------

* **Non-invasive**: the validator only *inspects* the dict; it does not
  mutate or coerce fields.  The dict passed to :class:`SimulationConfig`
  is the same one the user wrote.
* **Extra keys allowed**: shipped scenarios sprinkle scenario-specific
  keys throughout ``setting`` / ``environment`` / player ``config``
  blocks.  We validate the *required* structure and permit unknown
  keys so scenario authors keep their extension freedom.
* **Fail-loud**: missing required fields, wrong types, and empty
  ``players`` / ``topology`` raise :class:`pydantic.ValidationError`
  with a full field-path traceback.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from masim.simulator.base import SimulationConfig
from masim.utils.config import load_config


# ---------------------------------------------------------------------------
# Sub-schemas
# ---------------------------------------------------------------------------


class SettingSchema(BaseModel):
    """``setting:`` block — top-level simulation metadata.

    Required fields are enforced by the ``BaseSimulator`` constructor
    (it dereferences ``config.setting['record_path']`` and
    ``['round_history_limit']`` at wire time) so pre-validating them
    here surfaces the KeyError as a structured ValidationError
    instead of a Ray-actor traceback.
    """

    model_config = ConfigDict(extra="allow")

    name: str = Field(..., description="Human-readable simulation name.")
    record_path: str = Field(
        ...,
        description="Filesystem path where round history + turn blocks are persisted.",
    )
    round_history_limit: int = Field(
        ...,
        ge=1,
        description="Hot-memory ring size for HistoryBuffer; overflow spills to disk.",
    )
    total_rounds: int = Field(
        ..., ge=1, description="Number of simulation rounds to execute."
    )
    seed: Optional[int] = Field(
        default=None,
        description=(
            "Run-level random seed. When set, the simulator derives a "
            "deterministic per-agent RNG so identical configs reproduce "
            "identical price paths."
        ),
    )
    description: Optional[str] = None
    save_diagram_interval: Optional[int] = Field(default=None, ge=0)


class PortSchema(BaseModel):
    """One declared node-local input or output port."""

    model_config = ConfigDict(extra="allow")

    id: str = Field(min_length=1, description="Node-local port identifier.")
    required: bool = True
    policy_class: Optional[str] = None
    policy_config: Dict[str, Any] = Field(default_factory=dict)


class TopologyNodeSchema(BaseModel):
    """Per-node port overrides under ``topology.nodes``."""

    model_config = ConfigDict(extra="allow")

    input_ports: Optional[List[Union[str, PortSchema]]] = None
    output_ports: Optional[List[Union[str, PortSchema]]] = None


class ControllerSpecSchema(BaseModel):
    """Declarative ``<class + config>`` spec for a runtime controller."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    class_: str = Field(alias="class", min_length=1)
    controller_config: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _accept_compatibility_aliases(cls, value: Any) -> Any:
        """Map the accepted alias spellings to the canonical fields."""
        if not isinstance(value, dict):
            return value
        data = dict(value)
        if "class" not in data and "controller_class" in data:
            data["class"] = data["controller_class"]
        if "controller_config" not in data and "config" in data:
            data["controller_config"] = data["config"]
        return data


class RoundEnvelopeRouteSchema(BaseModel):
    """One static cross-round route from an output to input port addresses."""

    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str = Field(min_length=1)
    from_: str = Field(alias="from", min_length=1)
    to: Union[str, List[str]]


class TopologyRoundSchema(BaseModel):
    """``topology.round`` — round count and transition policy."""

    model_config = ConfigDict(extra="allow")

    num_rounds: Optional[int] = Field(default=None, ge=1)
    transition_controller: Optional[ControllerSpecSchema] = None
    round_envelope_routes: List[RoundEnvelopeRouteSchema] = Field(default_factory=list)


class TopologySchema(BaseModel):
    """``topology:`` block — compiled nodes, ports, edges, controllers and rounds."""

    model_config = ConfigDict(extra="allow")

    type: str = Field(
        ...,
        description="Topology kind, e.g. 'directed', 'star', 'mesh'.",
    )
    sources: List[str] = Field(
        ...,
        description="Level-0 sources (executed first each round, e.g. coordinators).",
    )
    connections: Dict[str, List[str]] = Field(
        ...,
        description="Adjacency map: sender_key -> [target_key, ...].",
    )
    id: Optional[str] = None
    name: Optional[str] = None
    nodes: Dict[str, TopologyNodeSchema] = Field(default_factory=dict)
    controller: Optional[ControllerSpecSchema] = None
    round: TopologyRoundSchema = Field(default_factory=TopologyRoundSchema)
    output_ports: Union[str, List[str]] = Field(default_factory=list)

    @field_validator("sources")
    @classmethod
    def _sources_nonempty(cls, value: List[str]) -> List[str]:
        """Reject an empty topology source list."""
        if not value:
            raise ValueError(
                "topology.sources must be non-empty — at least one level-0 "
                "source (typically a coordinator) is required."
            )
        return value


class CommunicationSchema(BaseModel):
    """``communication:`` block — channel + message persistence config."""

    model_config = ConfigDict(extra="allow")

    storage_path: str = Field(
        ...,
        description="Filesystem path for message block persistence.",
    )
    record_messages: bool = Field(
        default=True,
        description="Whether to persist Message envelopes for post-hoc analysis.",
    )
    message_block_size: int = Field(
        default=500,
        ge=1,
        description="Number of messages per persisted block file.",
    )


class PlayerBlockSchema(BaseModel):
    """One player entry inside the ``players:`` dict.

    Enforces only the fields the framework itself reads
    (``expand_player_instances`` in :mod:`masim.utils.config`, the
    NodeActor/Player construction path, and the customized-bundle writer).
    Scenario-specific fields under ``config:`` and ``node_actor:`` are
    left free-form.
    """

    model_config = ConfigDict(extra="allow")

    name: str = Field(..., description="Human-readable player display name.")
    num_instances: int = Field(
        ...,
        ge=1,
        description="Number of instances to spawn from this template. "
        "1 keeps the key unchanged; >1 expands to name_1, name_2, ...",
    )
    # Python 'class' is a reserved keyword; pydantic v2 supports aliases.
    class_: str = Field(
        ...,
        alias="class",
        description="Dotted import path 'package.module:ClassName' for the player.",
    )
    config: Dict[str, Any] = Field(default_factory=dict)
    node_actor: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("config")
    @classmethod
    def _config_has_identity(cls, value: Dict[str, Any]) -> Dict[str, Any]:
        """Require the Player identity used for routing and storage."""
        if not isinstance(value.get("identity"), str) or not value["identity"]:
            raise ValueError("players[*].config.identity must be a non-empty string")
        return value


class RaySchema(BaseModel):
    """``ray:`` block — Ray cluster + actor options.

    Pass-through container — Ray itself validates these; we only ensure
    the block is a dict so ``ray.init(**config.ray)`` doesn't ``TypeError``.
    """

    model_config = ConfigDict(extra="allow")

    namespace: str = Field(
        ...,
        description="Ray namespace used for this simulation's actors.",
    )


class EnvironmentSchema(BaseModel):
    """``environment:`` block — dotenv path + workspace hints."""

    model_config = ConfigDict(extra="allow")

    dotenv_path: Optional[str] = None
    workspace: Optional[str] = None


# ---------------------------------------------------------------------------
# Root schema
# ---------------------------------------------------------------------------


class SimulationConfigSchema(BaseModel):
    """Root schema validating the six top-level simulation.yml blocks.

    Matches field-for-field with
    :class:`~masim.simulator.base.SimulationConfig`.  Extra top-level
    keys are forbidden so typos like ``knowlege:`` (missing d) surface
    as a validation error instead of silently disappearing into a
    dataclass field the framework never reads.
    """

    model_config = ConfigDict(extra="forbid")

    setting: SettingSchema
    topology: TopologySchema
    communication: CommunicationSchema
    players: Dict[str, PlayerBlockSchema] = Field(default_factory=dict)
    ray: RaySchema = Field(default_factory=RaySchema)
    environment: EnvironmentSchema = Field(default_factory=EnvironmentSchema)
    simulation_id: Optional[str] = None

    @field_validator("players")
    @classmethod
    def _players_nonempty(
        cls, value: Dict[str, PlayerBlockSchema]
    ) -> Dict[str, PlayerBlockSchema]:
        """Reject an empty player mapping."""
        if not value:
            raise ValueError(
                "players must be non-empty — at least one player template "
                "is required (coordinator + regular player at minimum)."
            )
        return value

    @model_validator(mode="after")
    def _cross_check_topology_players(self) -> "SimulationConfigSchema":
        """Every topology source/connection key must map to a real player.

        Runs after ``expand_player_instances`` has rewritten ``sources`` and
        ``connections`` to use fully-expanded instance keys, so keys must
        appear verbatim in ``players``.  Missing references are the single
        largest source of "actor not found" failures at runtime; catching
        them here saves a Ray actor spin-up cycle per bad config.
        """
        player_keys = set(self.players.keys())
        missing: List[str] = []

        for source in self.topology.sources:
            if source not in player_keys:
                missing.append(f"topology.sources[{source}]")

        for sender, targets in self.topology.connections.items():
            if sender not in player_keys:
                missing.append(f"topology.connections[{sender!r}] (sender)")
            for target in targets:
                if target not in player_keys:
                    missing.append(
                        f"topology.connections[{sender!r}] -> {target!r} (target)"
                    )

        for node_id in self.topology.nodes:
            if node_id not in player_keys:
                missing.append(f"topology.nodes[{node_id!r}]")

        configured_rounds = self.topology.round.num_rounds
        if configured_rounds is not None and configured_rounds != self.setting.total_rounds:
            missing.append(
                f"topology.round.num_rounds={configured_rounds} must equal "
                f"setting.total_rounds={self.setting.total_rounds}"
            )

        for player_id, block in self.players.items():
            if block.config.get("identity") != player_id:
                missing.append(
                    f"players[{player_id!r}].config.identity must equal the "
                    f"expanded player key {player_id!r}"
                )

        if missing:
            raise ValueError(
                "Simulation configuration contains inconsistent references:\n  - "
                + "\n  - ".join(missing)
            )
        return self


# ---------------------------------------------------------------------------
# Public entry points
# ---------------------------------------------------------------------------


def validate_simulation_config(config: Dict[str, Any]) -> Dict[str, Any]:
    """Validate a raw simulation.yml dict against the boundary schema.

    Parameters
    ----------
    config
        The dict produced by :func:`masim.utils.config.load_config`
        (after ``!include`` resolution and ``expand_player_instances``).

    Returns
    -------
    dict
        The same dict, unchanged.  Passed through for convenience so
        callers can chain ``SimulationConfig(**validate_simulation_config(cfg))``.

    Raises
    ------
    pydantic.ValidationError
        On any shape / type / cross-field violation with a full
        field-path traceback.
    """
    SimulationConfigSchema.model_validate(config)
    return config


def load_and_validate_config(
    config_path: Union[str, Path],
    env_interpolate: bool = True,
) -> "SimulationConfig":
    """Load + validate + wrap in the runtime :class:`SimulationConfig`.

    Convenience wrapper that combines :func:`load_config`,
    :func:`validate_simulation_config`, and the ``SimulationConfig(**cfg)``
    construction step used at every CLI / interface entry point.

    Parameters
    ----------
    config_path
        Path to the simulation.yml file.
    env_interpolate
        Forwarded to :func:`load_config`.

    Returns
    -------
    SimulationConfig
        Ready to hand to :class:`~masim.simulator.general_simulator.GeneralSimulator`.
    """
    raw = load_config(config_path, env_interpolate=env_interpolate)
    validate_simulation_config(raw)
    return SimulationConfig(**raw)


__all__ = [
    "CommunicationSchema",
    "ControllerSpecSchema",
    "EnvironmentSchema",
    "PlayerBlockSchema",
    "PortSchema",
    "RaySchema",
    "RoundEnvelopeRouteSchema",
    "SettingSchema",
    "SimulationConfigSchema",
    "TopologyNodeSchema",
    "TopologyRoundSchema",
    "TopologySchema",
    "load_and_validate_config",
    "validate_simulation_config",
]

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
* **Scoped extension**: ``setting`` / ``environment`` / ``communication`` /
  ``ray`` and most topology sub-blocks allow extra keys; the root object,
  Player templates, Player ``config`` and node definitions reject unknown
  keys. Scenario-specific Player settings belong under ``config.extras``.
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
    """One topology node: node identity, Player template ref and port contract."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = None
    player: str = Field(min_length=1, description="Key in the players mapping.")
    input_ports: Optional[List[Union[str, PortSchema]]] = None
    output_ports: Optional[List[Union[str, PortSchema]]] = None
    node_actor: Dict[str, Any] = Field(default_factory=dict)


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
    nodes: Dict[str, TopologyNodeSchema]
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
                "source is required."
            )
        return value

    @field_validator("nodes")
    @classmethod
    def _nodes_nonempty(
        cls, value: Dict[str, TopologyNodeSchema]
    ) -> Dict[str, TopologyNodeSchema]:
        """Reject an empty topology node mapping."""
        if not value:
            raise ValueError("topology.nodes must define at least one node")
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


class PlayerConfigSchema(BaseModel):
    """Player-level settings accepted by :class:`masim.player.base.PlayerConfig`.

    ``name`` and ``identity`` are derived from the topology node and must not
    be set in a reusable Player template.
    """

    model_config = ConfigDict(extra="forbid")

    role: str = "player"
    steps_per_turn: int = Field(default=1, ge=1)
    group_tags: List[str] = Field(default_factory=list)
    extras: Dict[str, Any] = Field(default_factory=dict)


class PlayerBlockSchema(BaseModel):
    """One reusable Player template inside the ``players:`` mapping.

    A template is referenced by one or more nodes' ``player`` field. It has no
    node identity or display name; those belong to the topology node.
    """

    model_config = ConfigDict(extra="forbid")

    # Python 'class' is a reserved keyword; pydantic v2 supports aliases.
    class_: str = Field(
        ...,
        alias="class",
        min_length=1,
        description="Dotted import path 'package.module:ClassName' for the player.",
    )
    config: PlayerConfigSchema = Field(default_factory=PlayerConfigSchema)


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
                "players must be non-empty — at least one reusable Player "
                "template is required."
            )
        return value

    @model_validator(mode="after")
    def _cross_check_topology_players(self) -> "SimulationConfigSchema":
        """Verify that topology data references existing nodes and players."""
        node_keys = set(self.topology.nodes)
        missing: List[str] = []

        for source in self.topology.sources:
            if source not in node_keys:
                missing.append(f"topology.sources[{source}]")

        for sender, targets in self.topology.connections.items():
            if sender not in node_keys:
                missing.append(f"topology.connections[{sender!r}] (sender)")
            for target in targets:
                if target not in node_keys:
                    missing.append(
                        f"topology.connections[{sender!r}] -> {target!r} (target)"
                    )

        for node_id, node in self.topology.nodes.items():
            if node.player not in self.players:
                missing.append(
                    f"topology.nodes[{node_id!r}].player references "
                    f"unknown player template {node.player!r}"
                )

        configured_rounds = self.topology.round.num_rounds
        if configured_rounds is not None and configured_rounds != self.setting.total_rounds:
            missing.append(
                f"topology.round.num_rounds={configured_rounds} must equal "
                f"setting.total_rounds={self.setting.total_rounds}"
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
        (after ``!include`` resolution and environment interpolation).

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
    "PlayerConfigSchema",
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

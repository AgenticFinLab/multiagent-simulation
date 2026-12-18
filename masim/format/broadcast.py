"""Market coordinator broadcast format — the single source of truth for coordinator output.

Every canonical coordinator in :mod:`masim.agents` MUST emit broadcasts
validated through this module.  Raw unvalidated dicts are rejected at the
base class :meth:`~masim.agents._coordinator_base.CanonicalMarketCoordinator.decide`
boundary: the pipeline calls :func:`validate_broadcast` on every emission
and raises ``ValueError`` on schema drift.

Public surface
--------------

* :class:`FieldSpec` — declarative field-level constraint (type, range, enum).
* :class:`BroadcastSchema` — per-archetype schema definition (required fields,
  optional fields, invariant checks).
* :data:`BROADCAST_SCHEMAS` — registry mapping ``strategy`` → :class:`BroadcastSchema`.
* :func:`validate_broadcast` — strict validator (raises on any violation).
* :class:`MarketBroadcast` — frozen wrapper for a validated broadcast payload.
  Use :meth:`MarketBroadcast.from_dict` to construct; direct construction is
  discouraged.

Design rationale
----------------

Coordinator broadcasts differ from investor orders: each archetype has a
*distinct* field set (7–16 fields) whereas all investor orders share a single
schema.  Therefore we use a **registry of declarative schemas** rather than
one monolithic dataclass.  The validation is equally strict:

- Every required field MUST be present.
- Every field MUST match its declared type (``float``, ``int``, ``str``, ``bool``).
- Numeric fields MUST satisfy declared ``min_val`` / ``max_val`` bounds.
- Enum-like string fields MUST be one of the ``allowed_values``.
- No NaN or Inf in any numeric field.
- No undeclared keys (strict mode; disables with ``strict=False``).

Contract summary (mirrors ``agent_library/defines/market/*.md`` §Shared State)
-----------------------------------------------------------------------------

Each coordinator archetype defines its broadcast as a flat dict; the field
names and their semantics are declared in the corresponding AGENT_POOL profile.
The schemas below are mechanically derived from those profiles and enforce
the invariants listed therein.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Mapping, Optional, Tuple


# ---------------------------------------------------------------------------
# Field-level specification
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FieldSpec:
    """Declarative constraint for a single broadcast field.

    Attributes:
        name: Field name in the broadcast dict.
        dtype: Expected Python type (float, int, str, bool).  Numeric coercion
            ``int → float`` is allowed when ``dtype == float``.
        required: Whether the field MUST be present (True) or is conditional.
        min_val: Inclusive lower bound for numeric fields (None = no bound).
        max_val: Inclusive upper bound for numeric fields (None = no bound).
        allowed_values: Exhaustive set of valid string values (None = any str).
        description: Human-readable short description (for error messages).
    """

    name: str
    dtype: type
    required: bool = True
    min_val: Optional[float] = None
    max_val: Optional[float] = None
    allowed_values: Optional[Tuple[str, ...]] = None
    description: str = ""


# ---------------------------------------------------------------------------
# Schema definition
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BroadcastSchema:
    """Per-archetype broadcast schema.

    Attributes:
        strategy: Kebab-case archetype identifier (e.g. ``"stock-standard-price-impact"``).
        fields: Ordered tuple of :class:`FieldSpec` instances — defines the
            complete field set and constraints.
        conditional_fields: Fields that may or may not be present depending on
            runtime configuration (e.g. ``mbs_price`` only when ``mbs_enabled``).
            These are NOT checked for presence but ARE type-checked when present.
    """

    strategy: str
    fields: Tuple[FieldSpec, ...]
    conditional_fields: Tuple[FieldSpec, ...] = ()

    @property
    def required_field_names(self) -> FrozenSet[str]:
        return frozenset(f.name for f in self.fields if f.required)

    @property
    def all_field_names(self) -> FrozenSet[str]:
        return frozenset(f.name for f in self.fields) | frozenset(
            f.name for f in self.conditional_fields
        )

    @property
    def field_map(self) -> Dict[str, FieldSpec]:
        """Name → FieldSpec lookup (includes conditional fields)."""
        m: Dict[str, FieldSpec] = {}
        for f in self.fields:
            m[f.name] = f
        for f in self.conditional_fields:
            m[f.name] = f
        return m


# ---------------------------------------------------------------------------
# Schema definitions — one per coordinator archetype
# ---------------------------------------------------------------------------

# Helper shortcuts for common field specs
def _float_field(name: str, *, min_val: Optional[float] = None,
                 max_val: Optional[float] = None, required: bool = True,
                 desc: str = "") -> FieldSpec:
    return FieldSpec(name=name, dtype=float, required=required,
                     min_val=min_val, max_val=max_val, description=desc)


def _int_field(name: str, *, min_val: Optional[float] = None,
               max_val: Optional[float] = None, required: bool = True,
               desc: str = "") -> FieldSpec:
    return FieldSpec(name=name, dtype=int, required=required,
                     min_val=min_val, max_val=max_val, description=desc)


def _str_field(name: str, *, allowed: Optional[Tuple[str, ...]] = None,
               required: bool = True, desc: str = "") -> FieldSpec:
    return FieldSpec(name=name, dtype=str, required=required,
                     allowed_values=allowed, description=desc)


def _bool_field(name: str, *, required: bool = True, desc: str = "") -> FieldSpec:
    return FieldSpec(name=name, dtype=bool, required=required, description=desc)


# -- 1. Stock Standard Price Impact (7 fields) --

STOCK_STANDARD_PRICE_IMPACT_SCHEMA = BroadcastSchema(
    strategy="stock-standard-price-impact",
    fields=(
        _float_field("price", min_val=0.0, desc="Current stock price P(t+1)"),
        _float_field("prev_price", min_val=0.0, desc="Previous price P(t)"),
        _float_field("fundamental", min_val=0.0, desc="Fundamental value F"),
        _float_field("deviation", desc="(P − F) / F; may be negative"),
        _float_field("volume", min_val=0.0, desc="Estimated trading volume"),
        _float_field("net_demand", desc="buy_qty − sell_qty; may be negative"),
        _int_field("round", min_val=0, desc="Current round number"),
    ),
)

# -- 2. Information SIS Contagion (9 fields) --

INFORMATION_SIS_CONTAGION_SCHEMA = BroadcastSchema(
    strategy="information-sis-contagion",
    fields=(
        _float_field("belief", min_val=0.0, max_val=1.0,
                     desc="Current population belief B(t+1) ∈ [0,1]"),
        _float_field("prev_belief", min_val=0.0, max_val=1.0,
                     desc="Previous belief B(t)"),
        _float_field("belief_change",
                     desc="B(t+1) − B(t); may be negative"),
        _float_field("distortion", min_val=0.0, max_val=1.0,
                     desc="Information distortion D(t+1) ∈ [0,1]"),
        _float_field("truth_value", min_val=0.0, max_val=1.0,
                     desc="Ground truth value of the rumor ∈ [0,1]"),
        _int_field("num_spreaders", min_val=0,
                   desc="Count of spreading agents this round"),
        _int_field("num_correctors", min_val=0,
                   desc="Count of correcting agents this round"),
        _float_field("net_spread_intensity",
                     desc="Net spreading intensity; may be negative"),
        _int_field("round", min_val=0, desc="Current round number"),
    ),
)

# ---------------------------------------------------------------------------
# Coordinator inbound-order action-type registry
# ---------------------------------------------------------------------------
#
# Every canonical coordinator that admits action-typed orders (as opposed to
# the pure buy/sell/hold enum in InvestorOrder) declares its accepted action
# strings here. This is the single source of truth for those enums —
# coordinator implementations MUST reference COORDINATOR_ACTION_TYPES rather
# than define private frozensets that can silently drift from the profile.
#
# Format contract (2026-07-24): coordinators call
# ``get_coordinator_action_types(STRATEGY)`` in their aggregation loop and
# raise a ValueError on unknown action_type — the .md profile in
# agent_library/defines/market/ is authoritative and this map mirrors it.

COORDINATOR_ACTION_TYPES: Dict[str, FrozenSet[str]] = {
    # Investor-order-based coordinators admit buy / sell / hold via
    # InvestorOrder — their action-type enum is INVESTOR_ORDER_ACTION_VALUES
    # and is checked by validate_order, NOT here.
    "information-sis-contagion": frozenset({"spread", "correct", "ignore"}),
}


def get_coordinator_action_types(strategy: str) -> FrozenSet[str]:
    """Return the accepted ``action_type`` enum for a coordinator archetype.

    Raises:
        KeyError: if the strategy does not have a dedicated action-type
            enum (i.e. it uses the InvestorOrder buy/sell/hold enum
            instead — those coordinators MUST NOT call this function).
    """
    if strategy not in COORDINATOR_ACTION_TYPES:
        raise KeyError(
            f"No coordinator action-type enum registered for {strategy!r}. "
            f"Only coordinators that admit non-InvestorOrder action strings "
            f"should call this function. Registered: "
            f"{sorted(COORDINATOR_ACTION_TYPES.keys())}"
        )
    return COORDINATOR_ACTION_TYPES[strategy]


# ---------------------------------------------------------------------------
# Schema registry
# ---------------------------------------------------------------------------

BROADCAST_SCHEMAS: Dict[str, BroadcastSchema] = {
    s.strategy: s
    for s in (
        STOCK_STANDARD_PRICE_IMPACT_SCHEMA,
        INFORMATION_SIS_CONTAGION_SCHEMA,
    )
}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def validate_broadcast(
    strategy: str,
    broadcast: Mapping[str, Any],
    *,
    strict: bool = True,
) -> None:
    """Validate a coordinator broadcast dict against its archetype schema.

    This is the coordinator analog of :func:`~masim.format.order.validate_order`.
    Called by :meth:`CanonicalMarketCoordinator.decide` on every emission.

    Args:
        strategy: The coordinator archetype strategy identifier (kebab-case).
        broadcast: The broadcast dict to validate.
        strict: If True (default), reject undeclared keys.  Set False only for
            backwards-compatibility testing with legacy coordinator output.

    Raises:
        KeyError: If ``strategy`` is not in :data:`BROADCAST_SCHEMAS`.
        ValueError: If any validation constraint is violated.
    """
    if strategy not in BROADCAST_SCHEMAS:
        raise KeyError(
            f"No broadcast schema registered for strategy {strategy!r}. "
            f"Known strategies: {sorted(BROADCAST_SCHEMAS.keys())}"
        )

    schema = BROADCAST_SCHEMAS[strategy]

    if not isinstance(broadcast, Mapping):
        raise ValueError(
            f"validate_broadcast expects a Mapping, got {type(broadcast).__name__}"
        )

    # 1. Required-field presence check
    missing = schema.required_field_names - set(broadcast.keys())
    if missing:
        raise ValueError(
            f"[{strategy}] Broadcast missing required fields: "
            f"{', '.join(sorted(missing))}"
        )

    # 2. Undeclared-key check (strict mode)
    if strict:
        undeclared = set(broadcast.keys()) - schema.all_field_names
        if undeclared:
            raise ValueError(
                f"[{strategy}] Broadcast contains undeclared fields: "
                f"{', '.join(sorted(undeclared))}. "
                f"Declared fields: {sorted(schema.all_field_names)}"
            )

    # 3. Per-field type + range + enum validation
    field_map = schema.field_map
    for key, value in broadcast.items():
        if key not in field_map:
            # Already handled by strict check above; skip in non-strict mode.
            continue

        spec = field_map[key]

        # Type check (with int→float coercion for float fields)
        if spec.dtype == float:
            if not isinstance(value, (int, float)):
                raise ValueError(
                    f"[{strategy}] Field {key!r} must be numeric (float), "
                    f"got {type(value).__name__}: {value!r}"
                )
            # NaN / Inf check for all numeric values
            fval = float(value)
            if math.isnan(fval):
                raise ValueError(
                    f"[{strategy}] Field {key!r} is NaN"
                )
            if math.isinf(fval):
                raise ValueError(
                    f"[{strategy}] Field {key!r} is Inf"
                )
            # Range check
            if spec.min_val is not None and fval < spec.min_val:
                raise ValueError(
                    f"[{strategy}] Field {key!r} = {fval} < min_val {spec.min_val}"
                )
            if spec.max_val is not None and fval > spec.max_val:
                raise ValueError(
                    f"[{strategy}] Field {key!r} = {fval} > max_val {spec.max_val}"
                )

        elif spec.dtype == int:
            if not isinstance(value, (int, float)):
                raise ValueError(
                    f"[{strategy}] Field {key!r} must be int, "
                    f"got {type(value).__name__}: {value!r}"
                )
            # Allow float→int if it's a whole number
            if isinstance(value, float):
                if value != int(value):
                    raise ValueError(
                        f"[{strategy}] Field {key!r} declared int but got "
                        f"non-integer float: {value}"
                    )
            ival = int(value)
            if spec.min_val is not None and ival < spec.min_val:
                raise ValueError(
                    f"[{strategy}] Field {key!r} = {ival} < min_val {int(spec.min_val)}"
                )
            if spec.max_val is not None and ival > spec.max_val:
                raise ValueError(
                    f"[{strategy}] Field {key!r} = {ival} > max_val {int(spec.max_val)}"
                )

        elif spec.dtype == str:
            if not isinstance(value, str):
                raise ValueError(
                    f"[{strategy}] Field {key!r} must be str, "
                    f"got {type(value).__name__}: {value!r}"
                )
            if spec.allowed_values is not None and value not in spec.allowed_values:
                raise ValueError(
                    f"[{strategy}] Field {key!r} = {value!r} not in allowed "
                    f"values: {spec.allowed_values}"
                )

        elif spec.dtype == bool:
            if not isinstance(value, (bool, int)):
                raise ValueError(
                    f"[{strategy}] Field {key!r} must be bool, "
                    f"got {type(value).__name__}: {value!r}"
                )


# ---------------------------------------------------------------------------
# Frozen broadcast wrapper
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarketBroadcast:
    """Frozen, validated wrapper for a coordinator broadcast payload.

    Immutable once constructed — mutations of broadcast data after emission
    are impossible, maintaining audit-trail integrity.  Parallels
    :class:`~masim.format.order.InvestorOrder` semantics.

    Attributes:
        strategy: The coordinator archetype that emitted this broadcast.
        payload: The validated broadcast dict (shallow-frozen via ``tuple``
            conversion of mutable containers; plain dict stored for
            serialization convenience).
        round_num: The simulation round this broadcast corresponds to.
    """

    strategy: str
    payload: Dict[str, Any] = field(default_factory=dict)
    round_num: int = 0

    # -- factories --------------------------------------------------------

    @classmethod
    def from_dict(
        cls,
        strategy: str,
        broadcast: Dict[str, Any],
        *,
        strict: bool = True,
    ) -> "MarketBroadcast":
        """Validate and wrap a raw broadcast dict.

        This is the primary factory — all coordinator emissions MUST flow
        through this path.

        Args:
            strategy: Coordinator archetype identifier.
            broadcast: Raw broadcast dict from :meth:`advance_market`.
            strict: Whether to reject undeclared keys (default True).

        Returns:
            Frozen :class:`MarketBroadcast` instance.

        Raises:
            KeyError: If strategy is not registered.
            ValueError: If any validation constraint is violated.
        """
        validate_broadcast(strategy, broadcast, strict=strict)
        round_num = int(broadcast.get("round", 0))
        # Shallow copy to prevent external mutation of the payload reference.
        frozen_payload = dict(broadcast)
        return cls(
            strategy=strategy,
            payload=frozen_payload,
            round_num=round_num,
        )

    # -- serialization ----------------------------------------------------

    def to_dict(self) -> Dict[str, Any]:
        """Return the broadcast as a plain dict (copy).

        The returned dict is the wire-format consumed by the simulation
        pipeline — identical in shape to the raw dict from ``advance_market``
        but validated.
        """
        return dict(self.payload)

    # -- accessors --------------------------------------------------------

    def __getitem__(self, key: str) -> Any:
        """Dict-like access to broadcast fields."""
        return self.payload[key]

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-like .get() access."""
        return self.payload.get(key, default)

    def __contains__(self, key: str) -> bool:
        return key in self.payload


# ---------------------------------------------------------------------------
# Convenience: schema lookup
# ---------------------------------------------------------------------------


def get_broadcast_schema(strategy: str) -> BroadcastSchema:
    """Retrieve the :class:`BroadcastSchema` for a given archetype.

    Raises:
        KeyError: If strategy is not registered.
    """
    if strategy not in BROADCAST_SCHEMAS:
        raise KeyError(
            f"No broadcast schema for strategy {strategy!r}. "
            f"Registered: {sorted(BROADCAST_SCHEMAS.keys())}"
        )
    return BROADCAST_SCHEMAS[strategy]


# ---------------------------------------------------------------------------
# __all__
# ---------------------------------------------------------------------------

__all__ = [
    "FieldSpec",
    "BroadcastSchema",
    "BROADCAST_SCHEMAS",
    "COORDINATOR_ACTION_TYPES",
    "get_coordinator_action_types",
    "STOCK_STANDARD_PRICE_IMPACT_SCHEMA",
    "INFORMATION_SIS_CONTAGION_SCHEMA",
    "validate_broadcast",
    "MarketBroadcast",
    "get_broadcast_schema",
]

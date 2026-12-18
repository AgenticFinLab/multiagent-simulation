"""Concrete archetype library (trimmed to the retained examples).

Not part of the platform.  Every module here is built on the templates in
``masim.agents`` and is scenario-agnostic, so several scenarios can reuse one
archetype:

  * ``finance/``  — investor archetypes (``Rule<Stem>`` + ``LLM<Stem>`` pairs
    sharing one kebab-case ``STRATEGY``);
  * ``market/``   — market coordinator mechanisms (``Market<Stem>``), always
    rule-executed even when the participants are LLM driven;
  * ``defines/``  — the profile library: one Markdown record per archetype
    (theory, parameters, sources, I/O contract), 1:1 with the implementations.

Only the archetypes used by the three retained examples are kept.  Add a new
implementation here (and its profile under ``defines/``) when a scenario needs
one; the platform never depends on this package.
"""

from agent_library.finance.anchored_trader import RuleAnchoredTrader, LLMAnchoredTrader
from agent_library.finance.contrarian_trader import RuleContrarianTrader, LLMContrarianTrader
from agent_library.finance.disposition_trader import RuleDispositionTrader, LLMDispositionTrader
from agent_library.finance.fundamental_analyst import RuleFundamentalAnalyst, LLMFundamentalAnalyst
from agent_library.finance.historical_anchor import RuleHistoricalAnchor, LLMHistoricalAnchor
from agent_library.finance.liquidity_provider import RuleLiquidityProvider, LLMLiquidityProvider
from agent_library.finance.momentum_trader import RuleMomentumTrader, LLMMomentumTrader
from agent_library.finance.noise_trader import RuleNoiseTrader, LLMNoiseTrader
from agent_library.finance.rational_updater import RuleRationalUpdater, LLMRationalUpdater
from agent_library.market.information_sis_contagion import MarketInformationSisContagion
from agent_library.market.stock_standard_price_impact import MarketStockStandardPriceImpact

REGISTRY: dict[str, tuple[type, type]] = {
    "anchored-trader": (RuleAnchoredTrader, LLMAnchoredTrader),
    "contrarian-trader": (RuleContrarianTrader, LLMContrarianTrader),
    "disposition-trader": (RuleDispositionTrader, LLMDispositionTrader),
    "fundamental-analyst": (RuleFundamentalAnalyst, LLMFundamentalAnalyst),
    "historical-anchor": (RuleHistoricalAnchor, LLMHistoricalAnchor),
    "liquidity-provider": (RuleLiquidityProvider, LLMLiquidityProvider),
    "momentum-trader": (RuleMomentumTrader, LLMMomentumTrader),
    "noise-trader": (RuleNoiseTrader, LLMNoiseTrader),
    "rational-updater": (RuleRationalUpdater, LLMRationalUpdater),
}

COORDINATOR_REGISTRY: dict[str, type] = {
    "stock-standard-price-impact": MarketStockStandardPriceImpact,
    "information-sis-contagion": MarketInformationSisContagion,
}


def get_coordinator(archetype: str) -> type:
    """Look up a canonical market coordinator class by kebab stem."""
    if archetype not in COORDINATOR_REGISTRY:
        raise KeyError(
            f"Unknown coordinator archetype {archetype!r}. Known: "
            f"{sorted(COORDINATOR_REGISTRY)}"
        )
    return COORDINATOR_REGISTRY[archetype]


def get_agent(archetype: str, engine: str = "Rule") -> type:
    """Look up a canonical agent class by kebab stem and engine."""
    if archetype not in REGISTRY:
        raise KeyError(
            f"Unknown canonical archetype {archetype!r}. Known: "
            f"{sorted(REGISTRY)}"
        )
    rule_cls, llm_cls = REGISTRY[archetype]
    if engine == "Rule":
        return rule_cls
    if engine == "LLM":
        return llm_cls
    raise ValueError(f"engine must be 'Rule' or 'LLM', got {engine!r}")


_BASE_EXPORTS: list[str] = [
    "REGISTRY",
    "COORDINATOR_REGISTRY",
    "get_agent",
    "get_coordinator",
]

__all__ = (
    _BASE_EXPORTS
    + [cls.__name__ for cls in COORDINATOR_REGISTRY.values()]
    + [rule_cls.__name__ for rule_cls, _ in REGISTRY.values()]
    + [llm_cls.__name__ for _, llm_cls in REGISTRY.values()]
)

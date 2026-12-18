"""Archetypes used by the AnchoringEffect example.

These are the only concrete players retained after the repository-wide
consolidation; they live with the example that uses them instead of in a
separate top-level library.
"""

from examples.AnchoringEffect.archetypes.finance.anchored_trader import (
    LLMAnchoredTrader,
    RuleAnchoredTrader,
)
from examples.AnchoringEffect.archetypes.finance.contrarian_trader import (
    LLMContrarianTrader,
    RuleContrarianTrader,
)
from examples.AnchoringEffect.archetypes.finance.disposition_trader import (
    LLMDispositionTrader,
    RuleDispositionTrader,
)
from examples.AnchoringEffect.archetypes.finance.fundamental_analyst import (
    LLMFundamentalAnalyst,
    RuleFundamentalAnalyst,
)
from examples.AnchoringEffect.archetypes.finance.historical_anchor import (
    LLMHistoricalAnchor,
    RuleHistoricalAnchor,
)
from examples.AnchoringEffect.archetypes.finance.liquidity_provider import (
    LLMLiquidityProvider,
    RuleLiquidityProvider,
)
from examples.AnchoringEffect.archetypes.finance.momentum_trader import (
    LLMMomentumTrader,
    RuleMomentumTrader,
)
from examples.AnchoringEffect.archetypes.finance.noise_trader import (
    LLMNoiseTrader,
    RuleNoiseTrader,
)
from examples.AnchoringEffect.archetypes.finance.rational_updater import (
    LLMRationalUpdater,
    RuleRationalUpdater,
)
from examples.AnchoringEffect.archetypes.market.stock_standard_price_impact import (
    MarketStockStandardPriceImpact,
)

__all__ = [
    "MarketStockStandardPriceImpact",
    "RuleAnchoredTrader", "LLMAnchoredTrader",
    "RuleContrarianTrader", "LLMContrarianTrader",
    "RuleDispositionTrader", "LLMDispositionTrader",
    "RuleFundamentalAnalyst", "LLMFundamentalAnalyst",
    "RuleHistoricalAnchor", "LLMHistoricalAnchor",
    "RuleLiquidityProvider", "LLMLiquidityProvider",
    "RuleMomentumTrader", "LLMMomentumTrader",
    "RuleNoiseTrader", "LLMNoiseTrader",
    "RuleRationalUpdater", "LLMRationalUpdater",
]

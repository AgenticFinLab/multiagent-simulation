"""HerdEffectRuleLLM Players - Hybrid Rule + LLM Investors

Hybrid design:
    - Market: Rule-based coordinator (same as HerdEffect)
    - Investors: LLM-driven with embedded quantitative rules in system prompts
    - Each investor receives market data, reasons via LLM, outputs trade decision

All parameters are configured via players.yml config file.

Usage
-----
1. **Via Streamlit Web UI (Recommended):**

   ```bash
   cd /path/to/multiagent-simulation
   streamlit run app/app.py
   ```
   Then select "HerdEffectRuleLLM" from the scenario dropdown.

2. **Command Line:**

   ```bash
   python examples/HerdEffect/RuleLLM/run_herd_rulellm.py \
       -c configs/HerdEffect/RuleLLM/simulation.yml
   ```

Environment Variables:
    ARK_API_KEY: ByteDance Doubao API key (required for LLM calls)
"""

import json
import logging
import os
import random
import importlib
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from lmbase.inference.api_call import LangChainAPIInference
from lmbase.inference.base import InferInput

from masim.player.general import GeneralPlayer
from masim.player.base import Action, Observation, StepResult
from masim.utils.history import HistoryBuffer
from masim.utils.rng import derive_rng

logger = logging.getLogger("HerdEffectRuleLLM")

from lmbase.inference.api_call import LangChainAPIInference
from lmbase.inference.base import InferInput
from masim.utils.llm_utils import (
    parse_llm_response_with_thinking,
    is_retryable_llm_error,
    robust_llm_call,
)
from masim.format import get_order_format


def load_prompt(prompt_path: str) -> str:
    """Load a prompt string from module path."""
    module_path, var_name = prompt_path.rsplit(":", 1)
    module = importlib.import_module(module_path)
    return getattr(module, var_name)


NON_RETRYABLE_API_MARKERS = (
    "AccountOverdue",
    "Authentication",
    "Unauthorized",
    "PermissionDenied",
    "invalid api key",
    "insufficient quota",
)
RETRYABLE_API_MARKERS = (
    "timeout",
    "timed out",
    "connection",
    "temporarily",
    "rate limit",
    "ratelimit",
    "too many requests",
    "429",
)


def is_retryable_llm_error(exc: BaseException) -> bool:
    """Return True for transient provider errors that can be retried."""
    message = f"{exc.__class__.__name__}: {exc}".lower()
    if any(marker.lower() in message for marker in NON_RETRYABLE_API_MARKERS):
        return False
    return any(marker in message for marker in RETRYABLE_API_MARKERS)


# =============================================================================
# Market - Coordinator (Rule-based, same as HerdEffect)
# =============================================================================


class Market(GeneralPlayer):
    """
    Central market with order-based clearing mechanism.

    All parameters configured via extras in players.yml:
        - initial_price, fundamental_value, supply_elasticity
        - mean_reversion, noise_std, custom_state_hot_limit, record_path
    """

    async def perceive(
        self,
        observation: Observation,
        prev_result: Optional[StepResult] = None,
    ) -> None:
        round_num = observation.round
        self.state.custom_state["round"] = round_num

        if "price" not in self.state.custom_state:
            extras = self.config.extras
            self.state.custom_state["price"] = extras["initial_price"]
            self.state.custom_state["_rng"] = derive_rng(
                self.config.extras.get("seed"), salt=self.config.identity
            )

            record_path = extras["record_path"]
            base_path = os.path.join(record_path, self.config.identity)
            custom_state_hot_limit = extras["custom_state_hot_limit"]

            self.state.custom_state["price_history"] = HistoryBuffer(
                folder=os.path.join(base_path, "price"),
                entry_limit=custom_state_hot_limit,
                initial_values=[extras["initial_price"]],
            )
            self.state.custom_state["volume_history"] = HistoryBuffer(
                folder=os.path.join(base_path, "volume"),
                entry_limit=custom_state_hot_limit,
                initial_values=[0],
            )

        orders = []
        if observation.inbounds:
            for inb in observation.inbounds:
                order = inb.payload
                orders.append(
                    {
                        "investor": inb.sender_id,
                        "price": order["bid_price"],
                        "quantity": order["quantity"],
                        "strategy": order["strategy"],
                        "cash": order["cash"],
                        "position": order["position"],
                    }
                )
        self.state.custom_state["orders"] = orders

    async def decide(self) -> Dict[str, Any]:
        extras = self.config.extras
        round_num = self.state.custom_state["round"]
        current_price = self.state.custom_state["price"]
        orders = self.state.custom_state["orders"]

        # Order-Based Clearing
        buy_orders = [o for o in orders if o["quantity"] > 0]
        sell_orders = [o for o in orders if o["quantity"] < 0]

        total_buy_qty = sum(o["quantity"] for o in buy_orders)
        total_sell_qty = abs(sum(o["quantity"] for o in sell_orders))
        net_demand = total_buy_qty - total_sell_qty

        # Price dynamics
        supply_elasticity = extras["supply_elasticity"]
        price_impact = supply_elasticity * net_demand

        fundamental_value = extras["fundamental_value"]
        mean_reversion_rate = extras["mean_reversion"]
        mean_reversion = mean_reversion_rate * (fundamental_value - current_price)

        noise_std = extras["noise_std"]
        noise = self.state.custom_state["_rng"].gauss(0, noise_std)

        new_price = max(1.0, current_price + price_impact + mean_reversion + noise)
        price_return = (new_price - current_price) / current_price
        total_volume = total_buy_qty + total_sell_qty

        # Update state
        prev_price = self.state.custom_state["price"]
        self.state.custom_state["price"] = new_price
        self.state.custom_state["price_history"].append(new_price)
        self.state.custom_state["volume_history"].append(total_volume)

        logger.debug(f"\n{'='*60}")  # pylint: disable=logging-fstring-interpolation
        logger.debug(
            f"[Market] Round {round_num}"
        )  # pylint: disable=logging-fstring-interpolation
        logger.debug(
            f"  Price: {prev_price:.2f} → {new_price:.2f} ({price_return*100:+.2f}%)"
        )
        logger.debug(
            f"  Net Demand: {net_demand:+.2f}"
        )  # pylint: disable=logging-fstring-interpolation
        logger.debug(
            f"  Total Volume: {total_volume:.2f}"
        )  # pylint: disable=logging-fstring-interpolation
        if orders:
            logger.debug(
                f"  Orders ({len(orders)}):"
            )  # pylint: disable=logging-fstring-interpolation
            for o in orders:
                logger.debug(
                    f"    {o['investor']:20s} [{o['strategy']:12s}]: "
                    f"P={o['price']:7.2f}, Q={o['quantity']:+7.2f}"
                )

        market_data = {
            "price": new_price,
            "prev_price": prev_price,
            "return": price_return,
            "return_pct": price_return * 100,
            "volume": total_volume,
            "net_demand": net_demand,
            "round": round_num,
            # Same field set as the LLM / Rag variants' broadcasts: the replay
            # UI and analysis read ``fundamental`` from the broadcast.
            "fundamental": fundamental_value,
        }

        return {
            "market_data": market_data,
            "outbound_messages": [
                {"payload": market_data, "content_type": "market_price"}
            ],
        }

    async def act(self, decision_payload: Dict[str, Any]) -> Action:
        return Action(
            action_type="market_broadcast",
            payload=decision_payload,
            source_id=self.identity,
        )


# =============================================================================
# Base LLM Investor
# =============================================================================


class BaseLLMInvestor(GeneralPlayer):
    """
    Base class for LLM investors with cash/position tracking.

    Parameters from config extras:
        - initial_cash, initial_position
        - llm config (sys_message, user_message, lm_type, lm_name, generation_config)
    """

    def _get_llm_config(self) -> Dict[str, Any]:
        """Get LLM configuration from extras."""
        return self.config.extras["llm"]

    async def perceive(
        self,
        observation: Observation,
        prev_result: Optional[StepResult] = None,
    ) -> None:
        round_num = observation.round
        self.state.custom_state["round"] = round_num

        if "cash" not in self.state.custom_state:
            extras = self.config.extras
            self.state.custom_state["cash"] = extras["initial_cash"]
            self.state.custom_state["position"] = extras["initial_position"]

            record_path = extras["record_path"]
            base_path = os.path.join(record_path, self.config.identity)
            custom_state_hot_limit = extras["custom_state_hot_limit"]

            load_dotenv()
            llm_config = extras["llm"]
            self.state.custom_state["lm_name"] = llm_config["lm_name"]
            self.state.custom_state["generation_config"] = llm_config[
                "generation_config"
            ]
            self.state.custom_state["llm_client"] = LangChainAPIInference(
                lm_name=llm_config["lm_name"],
                generation_config=llm_config["generation_config"],
            )

            self.state.custom_state["price_history"] = HistoryBuffer(
                folder=os.path.join(base_path, "price"),
                entry_limit=custom_state_hot_limit,
            )

            llm_config = extras["llm"]
            self.state.custom_state["llm_client"] = LangChainAPIInference(
                lm_name=llm_config["lm_name"],
                generation_config=llm_config["generation_config"],
            )

        # Get market data
        if observation.inbounds:
            for inb in observation.inbounds:
                market_data = inb.payload
                self.state.custom_state["market_data"] = market_data
                self.state.custom_state["price_history"].append(market_data["price"])

    def __getstate__(self):
        state = self.__dict__.copy()
        if "state" in state and hasattr(state["state"], "custom_state"):
            custom = state["state"].custom_state
            if "llm_client" in custom:
                custom = dict(custom)
                del custom["llm_client"]
                state["state"].custom_state = custom
        return state

    def __setstate__(self, state):
        self.__dict__.update(state)
        if hasattr(self, "state") and hasattr(self.state, "custom_state"):
            custom = self.state.custom_state
            if "lm_name" in custom and "llm_client" not in custom:
                custom["llm_client"] = LangChainAPIInference(
                    lm_name=custom["lm_name"],
                    generation_config=custom["generation_config"],
                )

    async def decide(self) -> Dict[str, Any]:
        extras = self.config.extras
        llm_config = self._get_llm_config()
        round_num = self.state.custom_state["round"]
        cash = self.state.custom_state["cash"]
        position = self.state.custom_state["position"]
        market_data = self.state.custom_state["market_data"]

        strategy_name = self.__class__.__name__

        if market_data is None:
            return self._hold_order(round_num, strategy_name)

        price = market_data["price"]
        prev_price = market_data["prev_price"]
        price_return = market_data["return"]
        volume = market_data["volume"]
        net_demand = market_data["net_demand"]

        # Get recent prices for calculations
        price_history = list(self.state.custom_state["price_history"].recent)
        recent_prices_str = (
            ", ".join(f"{p:.2f}" for p in price_history[-5:])
            if price_history
            else "N/A"
        )

        # Build prompt - resolve module paths to actual prompt content
        sys_msg_path = llm_config["sys_message"]
        user_msg_path = llm_config["user_message"]

        sys_msg = load_prompt(sys_msg_path) if sys_msg_path else ""
        user_template = load_prompt(user_msg_path) if user_msg_path else ""

        # Format user message
        user_msg = user_template.format(
            round=round_num,
            price=price,
            prev_price=prev_price,
            return_pct=price_return * 100,
            volume=volume,
            net_demand=net_demand,
            fundamental=extras["fundamental"],
            recent_prices=recent_prices_str,
            cash=cash,
            position=position,
            portfolio_value=cash + position * price,
        )

        messages = [InferInput(system_msg=sys_msg, user_msg=user_msg)]

        # Route through robust_llm_call: exponential backoff, permanent-vs-transient
        # error discrimination, and a synthetic fallback-hold on retry exhaustion.
        llm_client = self.state.custom_state["llm_client"]
        decision = robust_llm_call(
            llm_client,
            sys_msg,
            user_msg,
            parse_fn=parse_llm_response_with_thinking,
            validate_fn=get_order_format("HerdEffect").validate_decision,
            max_retries=5,
            fallback="hold",
            identity=self.identity,
        )

        if decision.get("_fallback"):
            counts = self.state.custom_state.setdefault("llm_fallback_counts", {})
            counts["retryable_api_error"] = (
                int(counts.get("retryable_api_error", 0)) + 1
            )
            logger.warning(
                "[%s] R%d LLM unavailable; emitting noop (skip trade this round).",
                self.identity,
                round_num,
            )
            noop_bid_price = float(market_data["price"])
            noop_order = {
                "bid_price": noop_bid_price,
                "quantity": 0.0,
                "strategy": strategy_name,
                "investor": self.identity,
                "reasoning": "llm_fallback_noop",
                "analysis": "",
                "cash": self.state.custom_state["cash"],
                "position": self.state.custom_state["position"],
                "_skipped_reason": "llm_fallback_noop",
            }
            return {
                **noop_order,
                "outbound_messages": [
                    {"payload": noop_order, "content_type": "investor_bid"}
                ],
            }

        # Extract decision
        action = str(decision["action"]).strip().lower()
        bid_price = float(decision["bid_price"])
        quantity = float(decision["quantity"])
        reasoning = decision["reasoning"]
        analysis = decision["analysis"]

        # The schema requires a POSITIVE quantity for both buy and sell, so the
        # sign must come from `action`; using the raw quantity executed every
        # sell as a buy.
        if action == "sell":
            quantity = -abs(quantity)
        elif action == "buy":
            quantity = abs(quantity)
        else:  # hold
            quantity = 0.0

        # Execute trade
        if quantity > 0:
            cost = quantity * bid_price
            if cost <= cash:
                self.state.custom_state["cash"] -= cost
                self.state.custom_state["position"] += quantity
            else:
                quantity = 0
        elif quantity < 0:
            if abs(quantity) <= self.state.custom_state["position"]:
                proceeds = abs(quantity) * bid_price
                self.state.custom_state["cash"] += proceeds
                self.state.custom_state["position"] += quantity
            else:
                quantity = 0

        logger.debug(
            f"[{self.identity:20s}] R{round_num} ({strategy_name:20s}): "
            f"P={bid_price:7.2f}, Q={quantity:+7.2f} | "
            f"Cash={self.state.custom_state['cash']:8.2f}, "
            f"Pos={self.state.custom_state['position']:+7.2f}"
        )

        return {
            "bid_price": bid_price,
            "quantity": quantity,
            "strategy": strategy_name,
            "investor": self.identity,
            "reasoning": reasoning[:120],
            "analysis": analysis,
            "cash": self.state.custom_state["cash"],
            "position": self.state.custom_state["position"],
            "outbound_messages": [
                {
                    "payload": {
                        "bid_price": bid_price,
                        "quantity": quantity,
                        "strategy": strategy_name,
                        "investor": self.identity,
                        "reasoning": reasoning[:100],
                        "analysis": analysis,
                        "cash": self.state.custom_state["cash"],
                        "position": self.state.custom_state["position"],
                    },
                    "content_type": "investor_bid",
                }
            ],
        }

    def _hold_order(self, round_num, strategy_name, reason=""):
        return {
            "bid_price": 0,
            "quantity": 0,
            "strategy": strategy_name,
            "investor": self.identity,
            "reasoning": reason[:120] if reason else "hold",
            "analysis": "",
            "cash": self.state.custom_state["cash"],
            "position": self.state.custom_state["position"],
            "outbound_messages": [
                {
                    "payload": {
                        "bid_price": 0,
                        "quantity": 0,
                        "strategy": strategy_name,
                        "investor": self.identity,
                        "reasoning": reason[:100] if reason else "hold",
                        "analysis": "",
                        "cash": self.state.custom_state["cash"],
                        "position": self.state.custom_state["position"],
                    },
                    "content_type": "investor_bid",
                }
            ],
        }

    async def act(self, decision_payload: Dict[str, Any]) -> Action:
        return Action(
            action_type="investor_bid",
            payload=decision_payload,
            source_id=self.identity,
        )


# =============================================================================
# Concrete LLM Investor Classes
# =============================================================================


class RuleLLMMomentumInvestor(BaseLLMInvestor):
    """Hybrid rule+LLM MomentumInvestor: following trend signals. Theory: simulation-bases.md §4.1."""

    pass


class RuleLLMContrarianInvestor(BaseLLMInvestor):
    """Hybrid rule+LLM ContrarianInvestor: betting against the crowd. Theory: simulation-bases.md §4.2."""

    pass


class RuleLLMRiskAverseInvestor(BaseLLMInvestor):
    """Hybrid rule+LLM RiskAverseInvestor: managing volatility. Theory: simulation-bases.md §4.3."""

    pass


class RuleLLMAggressiveInvestor(BaseLLMInvestor):
    """Hybrid rule+LLM AggressiveInvestor: acceleration bonus momentum. Theory: simulation-bases.md §4.5."""

    pass


class RuleLLMNoiseTrader(BaseLLMInvestor):
    """Hybrid rule+LLM NoiseTrader: random uninformed decisions. Theory: simulation-bases.md §4.4."""

    pass

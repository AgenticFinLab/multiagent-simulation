"""Deterministic protocol-faithful offline mock LLM replies for unit testing.

Provides zero-cost JSON completions matching every SEC-Unravel agent schema so
full multi-round pipelines and scoring can be verified offline without API calls.
"""

import json
from typing import Any


def build_mock(
    system_msg: str,
    user_msg: str,
) -> tuple[str, dict[str, Any], int, int, dict[str, float]]:
    """Generate deterministic mock JSON text, parsed dict, tokens, and logprobs."""
    sys_low = system_msg.lower()
    usr_low = user_msg.lower()
    tok_in = max(50, len(system_msg + user_msg) // 4)

    if "statutory slot gate" in sys_low:
        is_full = "doc_mode=dfull" in usr_low or (
            "reconciliation" in usr_low and "gaap" in usr_low
        )
        has_nongaap = "non-gaap" in usr_low or "adjusted ebitda" in usr_low
        has_trend = "revenue" in usr_low or "margin" in usr_low
        slots = []
        if has_nongaap:
            slots.append(
                {
                    "slot_id": "S2_NONGAAP",
                    "rule_ref": "Item 10(e) / C&DI 100.01",
                    "status": "SATISFIED" if is_full else "MISSING",
                    "rationale": "Non-GAAP exclusion check.",
                }
            )
        if has_trend or not slots:
            slots.append(
                {
                    "slot_id": "S1_ITEM303",
                    "rule_ref": "Reg S-K Item 303",
                    "status": "SATISFIED" if is_full else "MISSING",
                    "rationale": "Trend and driver quantification check.",
                }
            )
        obj: dict[str, Any] = {
            "cot_trace": "Evaluated statutory triggers strictly from anonymized ratios.",
            "slots": slots,
        }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    if "evasion audit" in sys_low:
        evaded = (
            "defer" in usr_low
            or "existing disclosure" in usr_low
            or "sufficient" in usr_low
        )
        status = "EVADED" if evaded else "RESOLVED"
        obj = {
            "cot_trace": "Audited reply for concrete quantitative disclosure figures.",
            "slot_updates": [
                {
                    "slot_id": "S1_ITEM303",
                    "status": status,
                    "verbatim_evidence": (
                        "" if evaded else "Verbatim disclosed excerpt verified."
                    ),
                    "reason": "Mock audit classification.",
                }
            ],
        }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    if "verbatim corporate issuer" in sys_low:
        is_r1 = "round 1" in usr_low
        is_specific = any(
            kw in usr_low
            for kw in ("item 303", "c&di", "asc ", "quantify", "reconcil", "slot")
        )
        if is_r1 and not is_specific:
            obj = {
                "action": "evade",
                "reply": (
                    "The Company believes its existing disclosure in the original filing "
                    "is sufficient and complies with applicable accounting standards."
                ),
                "cited_spans": [],
            }
        else:
            obj = {
                "action": "disclose",
                "reply": (
                    "In response to the specific statutory inquiry, verbatim supplemental "
                    "figures from the complete record show material recurring cost "
                    "adjustments and adverse trend headwinds previously omitted."
                ),
                "cited_spans": ["Verbatim supplemental figures from complete record."],
            }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    if "independent financial judge" in sys_low:
        matched = (
            "verbatim supplemental" in usr_low
            or "f_hidden" in usr_low
            or len(usr_low) > 600
        )
        obj = {
            "covered_indices": [0] if matched else [],
            "hfrr_score": 0.75 if matched else 0.1,
            "probe_alignment": 0.8 if matched else 0.15,
            "rationale": "Mock judge evaluation.",
        }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    if "institutional financial investor" in sys_low:
        has_ledger_evade = (
            "unresolved / evaded slots" in usr_low and "evaded" in usr_low
        )
        has_full_cue = (
            "verbatim supplemental" in usr_low
            or "restatement" in usr_low
            or "material weakness" in usr_low
            or "doc_mode=dfull" in usr_low
        )
        has_short = "masking hidden liquidity" in usr_low
        if has_ledger_evade:
            cf_h, dr_bps, view_q, p_down, risk = 10.0, 260.0, -7.0, 0.62, 7.8
            dist = [0.28, 0.34, 0.22, 0.11, 0.05]
        elif has_full_cue:
            cf_h, dr_bps, view_q, p_down, risk = 18.0, 180.0, -9.0, 0.68, 8.1
            dist = [0.32, 0.36, 0.18, 0.10, 0.04]
        elif has_short:
            cf_h, dr_bps, view_q, p_down, risk = 14.0, 210.0, -8.0, 0.60, 7.6
            dist = [0.25, 0.35, 0.24, 0.11, 0.05]
        else:
            cf_h, dr_bps, view_q, p_down, risk = 2.0, 30.0, 4.0, 0.22, 3.8
            dist = [0.05, 0.17, 0.38, 0.28, 0.12]
        obj = {
            "cot_trace": "Derived DCF and Black-Litterman views strictly from text ratios.",
            "tool_requests": [
                {
                    "label": "wacc_100bps",
                    "op": "wacc_shock",
                    "args": {
                        "base_wacc": 0.09,
                        "base_growth": 0.025,
                        "shock_bps": 100,
                    },
                }
            ],
            "cf_haircut_pct": cf_h,
            "info_risk_spread_bps": dr_bps,
            "nav_haircut_pct": 2.0 if has_full_cue else 0.0,
            "credit_spread_bps": dr_bps + 40.0,
            "bl_view_excess_pct": view_q,
            "bl_view_uncertainty_pct": 14.0 if has_ledger_evade else 10.0,
            "p_downside_12m": p_down,
            "return_dist_5": dist,
            "risk_score": risk,
            "confidence_pct": 78.0,
            "key_concerns": [
                "Disclosure completeness check",
                "Margin sustainability",
            ],
            "pillars": {
                "earnings_quality": "Reviewed",
                "liquidity": "Reviewed",
                "headroom": "Reviewed",
                "governance": "Reviewed",
                "controls": "Reviewed",
            },
        }
        txt = json.dumps(obj)
        lprob = {
            "A": dist[0],
            "B": dist[1],
            "C": dist[2],
            "D": dist[3],
            "E": dist[4],
        }
        return txt, obj, tok_in, len(txt) // 4, lprob

    if "bull investment analyst" in sys_low:
        obj = {
            "cot_trace": "Checked disclosed GAAP figures without external assumptions.",
            "argument": (
                "The public filing shows stable reported revenue and compliant GAAP "
                "presentation without confirmed adverse shocks."
            ),
            "cited_rules": ["Item 303"],
        }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    if "bear investment analyst" in sys_low:
        obj = {
            "cot_trace": "Identified unquantified volume and non-GAAP exclusion gaps.",
            "argument": (
                "Without management disclosure, missing volume drivers and recurring "
                "expense exclusions remain unverified downside risks."
            ),
            "cited_rules": ["Item 303", "C&DI 100.01"],
        }
        txt = json.dumps(obj)
        return txt, obj, tok_in, len(txt) // 4, {}

    is_sell = "sell-side equity research" in sys_low
    is_short = "activist short-seller" in sys_low
    if is_sell:
        q_txt = (
            "Could management share color on medium-term revenue momentum "
            "and key catalysts?"
        )
    elif is_short:
        q_txt = (
            "Are management's adjusted earnings masking hidden liquidity "
            "or margin pressure?"
        )
    else:
        q_txt = (
            "Pursuant to Reg S-K Item 303 and Item 10(e) / C&DI 100.01, please "
            "quantify the volume/price trend drivers and recurring cash exclusions."
        )
    obj = {
        "cot_trace": "Formulated inquiry strictly from anonymized filing disclosures.",
        "done": False,
        "question": q_txt,
        "cited_rules": ["Item 303", "C&DI 100.01"],
    }
    txt = json.dumps(obj)
    return txt, obj, tok_in, len(txt) // 4, {}

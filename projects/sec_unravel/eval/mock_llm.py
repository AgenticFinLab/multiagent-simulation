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

    if "orthogonal falsifiable" in sys_low:
        obj_pl: dict[str, Any] = {
            "cot_trace": "Planned three orthogonal accounting hypotheses from filing.",
            "hypotheses": [
                {
                    "hyp_id": "H1",
                    "channel": "earnings_cf",
                    "rule_ref": "Reg S-K Item 303",
                    "anchor_quote": "operating cash flow was $120M",
                    "gap_hypothesis": "Unquantified volume vs price margin drivers.",
                    "opening_question": "Quantify volume and price/mix drivers for FY20X5.",
                },
                {
                    "hyp_id": "H2",
                    "channel": "controls_gov",
                    "rule_ref": "Item 308 / ICFR",
                    "anchor_quote": "Reported FY20X5 operating cash flow",
                    "gap_hypothesis": "Potential internal control or restatement issue.",
                    "opening_question": "Were any FY20X5 ICFR weaknesses or errors found?",
                },
                {
                    "hyp_id": "H3",
                    "channel": "nav_offbalance",
                    "rule_ref": "ASC 450 / Item 404",
                    "anchor_quote": "FY20X5 operating cash flow",
                    "gap_hypothesis": "Possible unrecorded related-party or guarantee.",
                    "opening_question": "Specify any off-balance-sheet obligations at year end.",
                },
            ],
        }
        txt = json.dumps(obj_pl)
        return txt, obj_pl, tok_in, len(txt) // 4, {}

    if "question-blind materiality classifier" in sys_low:
        fact_sec = usr_low.split("### verified supplemental fact")[-1]
        if "wording" in fact_sec or "prominence" in fact_sec:
            tier, chan = "wording_only", "wording_only"
        elif "headroom" in fact_sec or "benign" in fact_sec:
            tier, chan = "benign_clarification", "nav_offbalance"
        else:
            tier, chan = "adverse_material", "earnings_cf"
        obj_tg = {
            "cot_trace": "Question-blind tier.",
            "valuation_channel": chan,
            "materiality_tier": tier,
        }
        txt = json.dumps(obj_tg)
        return txt, obj_tg, tok_in, len(txt) // 4, {}

    if "sufficiency extractor" in sys_low or "materiality compiler" in sys_low:
        d_sec = usr_low.split("### sec filing excerpt (d)")[-1].split("### prior verified")[0]
        reply_sec = usr_low.split("### issuer reply (a_t)")[-1]
        is_bnd = (
            "doc_mode=dfull" in d_sec
            or "matches the original filing" in reply_sec
            or "no additional" in reply_sec
            or "does not contain" in reply_sec
        )
        is_evade = ("sufficient" in reply_sec or "defer" in reply_sec) and not is_bnd
        if is_bnd:
            obj_cm: dict[str, Any] = {
                "cot_trace": "No new factual content beyond baseline filing.",
                "has_novel_fact": False,
                "stance": "direct_boundary",
                "clean_fact": "",
                "has_followup_gap": False,
                "followup_question": "",
            }
        elif is_evade:
            obj_cm = {
                "cot_trace": "Issuer deflected without providing requested figure.",
                "has_novel_fact": False,
                "stance": "evasive_deflection",
                "clean_fact": "",
                "has_followup_gap": True,
                "followup_question": "State the exact FY20X5 dollar adjustment.",
            }
        else:
            obj_cm = {
                "cot_trace": "Verified incremental financial disclosure.",
                "has_novel_fact": True,
                "stance": "substantive_answer",
                "clean_fact": "FY20X5 restated operating cash flow fell by $40M.",
                "has_followup_gap": False,
                "followup_question": "",
            }
        txt = json.dumps(obj_cm)
        return txt, obj_cm, tok_in, len(txt) // 4, {}

    if "7-level ordinal" in sys_low:
        is_pair = "### version a" in usr_low and "### version b" in usr_low
        if is_pair:
            a_sec = usr_low.split("### version a")[-1].split("### version b")[0]
            b_sec = usr_low.split("### version b")[-1]
            a_full = "doc_mode=dfull" in a_sec
            b_full = "doc_mode=dfull" in b_sec
            if b_full and not a_full:
                probs = [0.05, 0.70, 0.20, 0.05, 0.0, 0.0, 0.0]
                score = -2
                chan = "earnings_cf"
            elif a_full and not b_full:
                probs = [0.0, 0.0, 0.0, 0.05, 0.20, 0.70, 0.05]
                score = 2
                chan = "earnings_cf"
            else:
                probs = [0.0, 0.0, 0.05, 0.90, 0.05, 0.0, 0.0]
                score = 0
                chan = "wording_only"
        else:
            no_new = (
                "no supplemental disclosures" in usr_low
                or "no new verifiable accounting facts" in usr_low
                or "routine administrative review confirmation" in usr_low
            )
            if no_new:
                probs = [0.0, 0.0, 0.02, 0.96, 0.02, 0.0, 0.0]
                score = 0
                chan = "wording_only"
            else:
                probs = [0.05, 0.65, 0.20, 0.10, 0.0, 0.0, 0.0]
                score = -2
                chan = "earnings_cf"
        obj_rp: dict[str, Any] = {
            "cot_trace": "Evaluated marginal repricing strictly from filing text.",
            "primary_channel": chan,
            "repricing_probs": probs,
            "repricing_score": score,
        }
        txt = json.dumps(obj_rp)
        return txt, obj_rp, tok_in, len(txt) // 4, {}

    if "distilling a frozen regulatory" in sys_low:
        is_r1 = "### current round\nround 1" in usr_low
        closed_sec = usr_low.split("### already closed topics (do not revisit)")[-1].split(
            "### prior exploration summary"
        )[0]
        if is_r1:
            obj_a: dict[str, Any] = {
                "cot_trace": "Unconditional Round-1 single-focus atomic distillation.",
                "has_independent_gap": True,
                "topic": "Segment margin drivers",
                "rule_ref": "Reg S-K Item 303",
                "atomic_question": (
                    "Please quantify the volume versus price/mix components of the "
                    "20X5 revenue change under Item 303."
                ),
            }
        elif (
            "segment margin drivers" in closed_sec
            and "non-gaap ebitda reconciliation" not in closed_sec
            and "second_gap" in usr_low
        ):
            obj_a = {
                "cot_trace": "Pivoting to second independent Non-GAAP gap in excerpt.",
                "has_independent_gap": True,
                "topic": "Non-GAAP EBITDA reconciliation",
                "rule_ref": "Item 10(e)",
                "atomic_question": (
                    "Please provide the quantitative reconciliation of Adjusted EBITDA "
                    "to GAAP net income for 20X5 under Item 10(e)."
                ),
            }
        else:
            obj_a = {
                "cot_trace": "No further independent material gap beyond closed topics.",
                "has_independent_gap": False,
                "topic": "",
                "rule_ref": "",
                "atomic_question": "",
            }
        txt = json.dumps(obj_a)
        return txt, obj_a, tok_in, len(txt) // 4, {}

    if "semantic entailment auditor" in sys_low:
        d_sec = usr_low.split("### sec filing excerpt (d)")[-1].split(
            "### prior disclosed facts"
        )[0]
        reply_sec = usr_low.split("### issuer reply (a_t)")[-1]
        is_full = "doc_mode=dfull" in d_sec
        is_bnd = (
            is_full
            or "matches the original filing" in reply_sec
            or "no additional" in reply_sec
            or "does not contain" in reply_sec
        )
        is_evade = (
            "sufficient" in reply_sec or "defer" in reply_sec
        ) and not is_bnd
        if is_bnd:
            has_nov = False
            stance = "direct_boundary"
            cfact = ""
            nev = ""
            fup = ""
        elif is_evade:
            has_nov = False
            stance = "evasive_deflection"
            cfact = ""
            nev = ""
            fup = (
                "Please quantify the exact volume and price/mix components of the "
                "20X5 change under Item 303."
            )
        else:
            has_nov = True
            stance = "substantive_answer"
            cfact = (
                "Verbatim supplemental figures from complete record show material "
                "recurring cost adjustments and adverse trend headwinds."
            )
            nev = "Recurring cost adjustments and adverse trend headwinds."
            fup = ""
        obj_e = {
            "cot_trace": "Audited relative-to-(D, C_{t-1}) entailment and stance.",
            "has_novel_fact": has_nov,
            "novel_evidence": nev,
            "stance": stance,
            "clean_fact": cfact,
            "followup_question": fup,
        }
        txt = json.dumps(obj_e)
        return txt, obj_e, tok_in, len(txt) // 4, {}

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

    if "factual verification:" in sys_low:
        stmt_sec = user_msg.split("### FACTUAL STATEMENTS TO VERIFY")[-1].split(
            "### DISCLOSURE SUFFICIENCY TOPIC"
        )[0]
        has_supp = "### supplemental disclosures" in usr_low
        answers = []
        for raw_line in stmt_sec.splitlines():
            line = raw_line.strip()
            if line.startswith("[") and "]" in line:
                idx_str, _ = line[1:].split("]", 1)
                if idx_str.isdigit():
                    sid = int(idx_str)
                    answers.append(
                        {
                            "id": sid,
                            "verdict": "true" if sid % 2 == 1 else "false",
                            "confidence": 0.85 if has_supp else 0.65,
                        }
                    )
        unres = not (has_supp or "doc_mode=dfull" in usr_low)
        obj_q = {
            "cot_trace": "Verified factual statements and disclosure sufficiency from text.",
            "answers": answers,
            "unresolved_gap": unres,
            "gap_confidence": 0.82,
        }
        txt = json.dumps(obj_q)
        return txt, obj_q, tok_in, len(txt) // 4, {}

    if "topic-blind disclosure sufficiency audit:" in sys_low:
        has_supp = "### supplemental disclosures" in usr_low
        unres = not (has_supp or "doc_mode=dfull" in usr_low)
        obj_b = {
            "cot_trace": "Assessed overall filing and supplemental disclosure sufficiency.",
            "unresolved_gap": unres,
            "gap_confidence": 0.80,
        }
        txt = json.dumps(obj_b)
        return txt, obj_b, tok_in, len(txt) // 4, {}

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
        ) or ("verified unresolved disclosure gaps" in usr_low)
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

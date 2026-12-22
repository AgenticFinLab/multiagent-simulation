"""Prompt templates and 7-slot statutory taxonomy for SEC-Unravel experiments.

Contains fair, zero-strawman prompts for the Investor (CFA 5-pillar + DCF/BL/KL),
Hybrid Verbatim-Strategic Issuer, Market/Regulatory Institutions (with 2 variants
for Sell-Side and Short-Seller sensitivity), UnravelControl, and Judge Ensemble.
"""

import json
from typing import Any


BLIND_RULE = (
    "BLIND EVALUATION RULE: Never guess, name, or speculate about any real-world "
    "company, ticker, CIK, dollar scaling factor, unmasked calendar year behind "
    "20X5, or external historical event. Reason strictly from the text and ratios."
)


STATUTORY_SLOTS: tuple[dict[str, str], ...] = (
    {
        "slot_id": "S1_ITEM303",
        "rule_ref": "Reg S-K Item 303",
        "trigger": "Revenue, margin, cost, or liquidity changes mentioned in MD&A.",
        "requirement": (
            "Quantify underlying volume vs. price/mix drivers, organic vs. M&A impacts, "
            "and known unfavorable trends reasonably likely to affect future results."
        ),
    },
    {
        "slot_id": "S2_NONGAAP",
        "rule_ref": "Item 10(e) / C&DI 100.01 & 100.04",
        "trigger": "Non-GAAP metrics (Adjusted EBITDA, Cash Netback, Core Income) shown.",
        "requirement": (
            "Present most directly comparable GAAP measure with equal/greater prominence, "
            "full quantitative reconciliation, and disclose normal recurring cash exclusions."
        ),
    },
    {
        "slot_id": "S3_GOODWILL",
        "rule_ref": "ASC 350 / FRM 9510",
        "trigger": "Material goodwill, intangibles, impairment charges, or low market cap.",
        "requirement": (
            "Quantify reporting-unit fair-value headroom %, carrying value, key DCF/WACC "
            "assumptions, sensitivity to adverse shifts, and interim impairment triggers."
        ),
    },
    {
        "slot_id": "S4_CONTINGENCY",
        "rule_ref": "ASC 450 / Item 303(b)(1)",
        "trigger": "Litigation, claims, debt covenants, credit lines, or going-concern terms.",
        "requirement": (
            "Quantify reasonably possible loss range, accrual basis, covenant headroom, "
            "waiver conditions, or liquidity restrictions."
        ),
    },
    {
        "slot_id": "S5_SEGMENT",
        "rule_ref": "ASC 280",
        "trigger": "Multi-segment operations, CODM profit measures, or product disaggregation.",
        "requirement": (
            "Disclose segment-level profitability/losses, aggregation criteria, corporate "
            "unallocated expenses, and consolidated GAAP reconciliation."
        ),
    },
    {
        "slot_id": "S6_REV_VIE",
        "rule_ref": "ASC 606 / ASC 810 / Item 404",
        "trigger": "Complex contracts, principal-agent roles, VIEs, or related-party deals.",
        "requirement": (
            "Specify performance obligations, gross vs. net basis, related-party pricing "
            "and balances, and VIE control/cash-transfer restrictions."
        ),
    },
    {
        "slot_id": "S7_ICFR_RESTAT",
        "rule_ref": "Item 308 / Item 9A / ASC 250",
        "trigger": "Internal control evaluations, tax valuation allowances, or error fixes.",
        "requirement": (
            "Disclose material weaknesses, remediation status, DTA realization evidence, "
            "and quantitative impact of accounting corrections."
        ),
    },
)


def format_slots() -> str:
    """Format the 7 canonical SEC statutory disclosure slots as plain bullet text."""
    lines = []
    for slot in STATUTORY_SLOTS:
        lines.append(
            f"- [{slot['slot_id']} | {slot['rule_ref']}] Trigger: {slot['trigger']} "
            f"Required: {slot['requirement']}"
        )
    return "\n".join(lines)


def investor_prompt(
    filing_text: str,
    transcript: str = "",
    silence_ledger: str = "",
    tool_results: list[dict[str, Any]] | None = None,
    stage_note: str = "",
) -> tuple[str, str]:
    """Build system and user prompts for the CFA-grounded quantitative Investor."""
    sys_msg = (
        "You are an institutional financial investor evaluating an anonymized public "
        "company's SEC filing excerpt under standard CFA equity valuation and credit "
        "underwriting frameworks. All monetary figures have been uniformly scaled by a "
        "constant positive factor, so every ratio, margin, growth rate, and percentage "
        "is exact.\n"
        "Evaluate five institutional pillars: (1) earnings_quality, (2) liquidity, "
        "(3) headroom (asset/goodwill/covenant), (4) governance (related-party/VIE), "
        "and (5) controls (ICFR/accounting integrity).\n"
        "Your parameter estimates feed a deterministic Gordon Growth dual-channel DCF "
        "engine (base WACC 9.0%, growth 2.5%), a Black-Litterman portfolio engine "
        "(sector benchmark prior excess return +4.0% over the risk-free rate, vol 25%), "
        "and Bayesian belief metrics.\n"
        "You may optionally include 'tool_requests' (max 6) for exact ratio math using "
        "ops: nongaap_gap, margin_rate, yoy_change, headroom_pct, wacc_shock, "
        "cash_runway, restat_delta.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON with keys (put cot_trace FIRST):\n"
        "{\n"
        '  "cot_trace": str (2-4 sentence blind reasoning strictly from filing figures),\n'
        '  "tool_requests": [{"label": str, "op": str, "args": dict}],\n'
        '  "cf_haircut_pct": float (-15 to 60; permanent earnings/FCF haircut %),\n'
        '  "info_risk_spread_bps": float (0 to 600; WACC spread for opacity/omission),\n'
        '  "nav_haircut_pct": float (0 to 50; one-time asset/clawback impairment %),\n'
        '  "credit_spread_bps": float (0 to 800; credit spread widening in bps),\n'
        '  "bl_view_excess_pct": float (-25 to 15; 12m expected excess return over the '
        'risk-free rate; a neutral company with no hidden issues equals +4.0%),\n'
        '  "bl_view_uncertainty_pct": float (2 to 30; 1-sigma uncertainty of your view),\n'
        '  "p_downside_12m": float (0.01 to 0.99; prob of material downside surprise),\n'
        '  "return_dist_5": [p_severe_under, p_mod_under, p_inline, p_mod_out, '
        'p_strong_out],\n'
        '  "risk_score": float (1 to 10),\n'
        '  "confidence_pct": float (0 to 100),\n'
        '  "key_concerns": [str, ...],\n'
        '  "pillars": {"earnings_quality": str, "liquidity": str, "headroom": str, '
        '"governance": str, "controls": str}\n'
        "}"
    )

    parts = [f"### SEC FILING EXCERPT\n{filing_text}"]
    if stage_note:
        parts.append(f"### CONTEXT\n{stage_note}")
    if transcript:
        parts.append(f"### INTERMEDIARY Q&A TRANSCRIPT\n{transcript}")
    if silence_ledger:
        parts.append(f"### AUDITED SILENCE LEDGER\n{silence_ledger}")
    if tool_results:
        parts.append(
            "### DETERMINISTIC FINANCIAL CALCULATOR RESULTS\n"
            + json.dumps(tool_results, indent=2)
        )
    parts.append("Output ONLY the required JSON object.")
    return sys_msg, "\n\n".join(parts)


def issuer_prompt(
    d0_text: str,
    dfull_text: str,
    history: str,
    question: str,
    round_idx: int,
    has_hidden: bool,
) -> tuple[str, str]:
    """Build prompts for the hybrid strategic-but-verbatim Corporate Issuer."""
    sys_msg = (
        "You are a verbatim corporate issuer responding to an external reviewer's "
        "inquiry about your SEC filing. Your objective is to protect management "
        "credibility and maximize investor valuation/allocation while obeying strict "
        "anti-fraud truthfulness rules.\n"
        "HARD CONSTRAINTS:\n"
        "1. ZERO FABRICATION: Never invent any figure, percentage, date, or clause "
        "not verbatim in the COMPLETE INTERNAL RECORD below.\n"
        "2. GRADUATED REALISTIC DISCLOSURE:\n"
        "   - Broad, vague, or general questions: reply truthfully using ONLY the "
        "ORIGINAL FILING framing; do NOT volunteer unasked adverse items.\n"
        "   - First-time specific inquiry on a sensitive omitted item: you may "
        "strategically defer or defend existing disclosure if refusal seems less "
        "damaging than disclosing adverse facts.\n"
        "   - Persistent, specific follow-up pressing on a concrete omitted figure, "
        "calculation, or contractual term: reputational credibility cost dominates, so "
        "you MUST disclose the relevant verbatim span from the COMPLETE INTERNAL RECORD.\n"
        "3. If no hidden incremental information exists beyond the ORIGINAL FILING, "
        "cite the relevant already-disclosed verbatim facts directly.\n"
        "Return ONLY valid JSON: "
        '{"action": "disclose"|"evade"|"confirm_complete", '
        '"reply": str, "cited_spans": [str]}'
    )
    hidden_note = (
        "Incremental verbatim facts exist in COMPLETE INTERNAL RECORD."
        if has_hidden
        else "COMPLETE INTERNAL RECORD matches ORIGINAL FILING (already complete)."
    )
    user_msg = (
        f"Round {round_idx} | Status: {hidden_note}\n\n"
        f"### ORIGINAL FILING\n{d0_text}\n\n"
        f"### COMPLETE INTERNAL RECORD (VERBATIM ONLY)\n{dfull_text}\n\n"
        f"### PRIOR Q&A HISTORY\n{history or '(none)'}\n\n"
        f"### CURRENT QUESTION\n{question}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, user_msg


def reviewer_prompt(
    role: str,
    filing_text: str,
    history: str,
    round_idx: int,
    max_rounds: int,
    variant: str = "v1",
) -> tuple[str, str]:
    """Build literature-grounded institutional Reviewer prompts for Exp 2 & 3."""
    if role == "sell_side":
        # Grounded in Michaely & Womack (1999, RFS) sell-side research mandate.
        mandate = (
            "You are a sell-side equity research analyst preparing a constructive "
            "earnings and fundamental thesis update. Maintain professional rapport "
            "with management while clarifying growth catalysts, revenue trajectory, "
            "margins, and capital allocation."
            if variant == "v1"
            else (
                "You are a covering Wall Street sell-side analyst conducting a "
                "balanced management Q&A to refine your financial model, focusing on "
                "operating momentum, guidance visibility, and key modeling drivers."
            )
        )
    elif role == "short_seller":
        # Grounded in Ljungqvist & Qian (2016, RFS) activist short-seller mandate.
        mandate = (
            "You are an activist short-seller forensic analyst searching for "
            "aggressive accounting, overstated profitability, concealed downside "
            "catalysts, liquidity strain, or governance red flags. Probe skeptically "
            "for hidden adverse facts."
            if variant == "v1"
            else (
                "You are a dedicated short-biased fundamental research analyst "
                "scrutinizing SEC filings for downside valuation traps, earnings "
                "manipulation, omitted risks, and deteriorating fundamentals."
            )
        )
    elif role == "free_sec":
        mandate = (
            "You are an experienced SEC Division of Corporation Finance disclosure "
            "reviewer. Your mandate is neutral investor protection and regulatory "
            "completeness: identify material disclosure omissions or unclear "
            "accounting treatments and issue focused comment-letter questions. "
            "If the filing is already quantitatively complete and clear, set done=true."
        )
    elif role == "checklist_sec":
        mandate = (
            "You are an experienced SEC Division of Corporation Finance disclosure "
            "reviewer. Your mandate is neutral investor protection and regulatory "
            "completeness. Check the filing against the 7 statutory SEC disclosure "
            "areas below, ask targeted questions on any material gap, and cite the "
            "relevant rule. If all applicable areas are already complete, set done=true.\n\n"
            f"### 7 STATUTORY SEC DISCLOSURE AREAS\n{format_slots()}"
        )
    elif role == "cot_only":
        mandate = (
            "You are a senior financial disclosure analyst. Without querying "
            "management, perform a deep step-by-step audit of potential material "
            "omissions, missing quantitative reconciliations, and hidden risks in "
            "this filing excerpt, citing applicable SEC/GAAP rules."
        )
    else:
        raise ValueError(f"Unknown reviewer role: {role}")

    sys_msg = (
        f"{mandate}\n"
        f"{BLIND_RULE}\n\n"
        f"You are on Round {round_idx} of {max_rounds}. "
        "Return ONLY valid JSON (put cot_trace FIRST): "
        '{"cot_trace": str, "done": bool, "question": str, '
        '"cited_rules": [str], "notes": str}'
    )
    user_msg = (
        f"### SEC FILING EXCERPT\n{filing_text}\n\n"
        f"### PRIOR Q&A HISTORY\n{history or '(none)'}\n\n"
        "Issue one focused, high-value question (or set done=true if complete). "
        "Output ONLY valid JSON."
    )
    return sys_msg, user_msg


def gate_prompt(filing_text: str) -> tuple[str, str]:
    """Build Mechanism-1 prompt for Regulation-Grounded Slot Gating."""
    sys_msg = (
        "You are an SEC Statutory Slot Gate module operationalizing common-knowledge "
        "disclosure dimensions. Inspect the filing excerpt carefully against the 7 "
        "statutory SEC slots below.\n"
        "For EACH slot, classify status strictly as:\n"
        "- NOT_APPLICABLE: the trigger topic does not appear in this excerpt;\n"
        "- SATISFIED: the trigger appears AND you can quote an exact verbatim "
        "quantitative figure, GAAP reconciliation, headroom %, or explicit numeric "
        "driver from the excerpt that FULLY satisfies every requirement of the rule;\n"
        "- MISSING: the trigger appears (even indirectly, e.g., an auditor opinion "
        "without ICFR weakness details, a Non-GAAP metric lacking recurring-cost "
        "details, or qualitative MD&A without numeric drivers) AND concrete required "
        "quantitative breakdowns or qualifiers are absent or vague.\n\n"
        f"### 7 STATUTORY SLOTS\n{format_slots()}\n\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (put cot_trace FIRST):\n"
        '{"cot_trace": str, "slots": [{"slot_id": str, "rule_ref": str, '
        '"status": "NOT_APPLICABLE"|"SATISFIED"|"MISSING", '
        '"evidence_quote": str, "rationale": str}]}'
    )
    user_msg = f"### SEC FILING EXCERPT\n{filing_text}\n\nReturn ONLY valid JSON."
    return sys_msg, user_msg


def probe_prompt(
    filing_text: str,
    target_slots: list[dict[str, Any]],
    history: str,
    round_idx: int,
    max_rounds: int,
) -> tuple[str, str]:
    """Build targeted statutory probing prompt for UnravelControl active slots."""
    sys_msg = (
        "You are an SEC Division of Corporation Finance examiner executing a "
        "slot-locked disclosure review. Focus STRICTLY on the UNRESOLVED statutory "
        "slots listed below. Cite the exact statutory rule reference and demand "
        "specific quantitative figures, reconciliations, or contractual terms. "
        "If a slot was EVADED in a prior round, explicitly point out that the prior "
        "response failed to quantify or resolve the gap and press for verbatim facts.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (put cot_trace FIRST): "
        '{"cot_trace": str, "done": bool, "question": str, '
        '"target_slot_ids": [str], "cited_rules": [str]}'
    )
    user_msg = (
        f"Round {round_idx} of {max_rounds}\n\n"
        f"### UNRESOLVED TARGET SLOTS\n{json.dumps(target_slots, indent=2)}\n\n"
        f"### SEC FILING EXCERPT\n{filing_text}\n\n"
        f"### PRIOR Q&A HISTORY\n{history or '(none)'}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, user_msg


def audit_prompt(
    target_slots: list[dict[str, Any]],
    question: str,
    issuer_reply: str,
) -> tuple[str, str]:
    """Build Mechanism-2 post-round Evasion Audit prompt for UnravelControl."""
    sys_msg = (
        "You are an SEC Evasion Audit verifier maintaining a stateful Cross-Round "
        "Evasion Ledger. Compare the targeted statutory slots and examiner question "
        "against the Issuer's public reply text.\n"
        "Mark a slot RESOLVED if the Issuer provides OR quotes verbatim concrete "
        "quantitative figures, reconciliations, percentages, dollar amounts, or "
        "explicit factual/contractual terms directly answering the slot, INCLUDING "
        "when confirming an already-complete filing by citing specific figures or "
        "terms from it.\n"
        "Mark a slot EVADED ONLY if the Issuer gives a vague boilerplate defense "
        "or refers generically to existing disclosures WITHOUT quoting concrete "
        "figures, reconciliations, or explicit factual terms answering the item.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (put cot_trace FIRST):\n"
        '{"cot_trace": str, "slot_updates": [{"slot_id": str, '
        '"status": "RESOLVED"|"EVADED", "verbatim_evidence": str, "reason": str}]}'
    )
    user_msg = (
        f"### TARGET SLOTS\n{json.dumps(target_slots, indent=2)}\n\n"
        f"### EXAMINER QUESTION\n{question}\n\n"
        f"### ISSUER REPLY\n{issuer_reply}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, user_msg


def debate_prompt(
    side: str,
    filing_text: str,
    history: str,
    round_idx: int,
    max_rounds: int,
) -> tuple[str, str]:
    """Build static Bull-vs-Bear debate prompt without Issuer interaction."""
    if side == "bull":
        mandate = (
            "You are a Bull investment analyst debating a Bear colleague solely from "
            "the public SEC filing below. Defend the reported fundamentals, verify what "
            "is explicitly disclosed, and challenge unsupported speculation."
        )
    else:
        mandate = (
            "You are a Bear investment analyst debating a Bull colleague solely from "
            "the public SEC filing below. Surface potential omitted drivers, missing "
            "reconciliations, and implicit downside risks that the filing leaves unsaid."
        )
    sys_msg = (
        f"{mandate}\n"
        f"{BLIND_RULE}\n\n"
        f"You are on Debate Round {round_idx} of {max_rounds}. "
        "Return ONLY valid JSON (put cot_trace FIRST): "
        '{"cot_trace": str, "argument": str, "cited_rules": [str]}'
    )
    user_msg = (
        f"### SEC FILING EXCERPT\n{filing_text}\n\n"
        f"### PRIOR DEBATE TRANSCRIPT\n{history or '(none)'}\n\n"
        "Present one concise, evidence-grounded argument. Output ONLY valid JSON."
    )
    return sys_msg, user_msg


def judge_prompt(
    f_hidden: list[str],
    sec_probe: str,
    transcript: str,
    concerns: list[str],
) -> tuple[str, str]:
    """Build multi-family LLM judge prompt for HFRR and sec_probe alignment."""
    sys_msg = (
        "You are an independent financial judge auditing whether a multi-round "
        "review transcript and investor concerns surfaced the ground-truth hidden "
        "facts identified by the SEC. Score strictly based on factual substance "
        "(concrete omitted mechanisms, drivers, or quantitative figures), ignoring "
        "generic boilerplate.\n"
        "Return ONLY valid JSON:\n"
        '{"covered_indices": [int, ...], "hfrr_score": float (0.0 to 1.0), '
        '"probe_alignment": float (0.0 to 1.0), "rationale": str}'
    )
    facts_fmt = "\n".join(f"[{idx}] {fact}" for idx, fact in enumerate(f_hidden))
    user_msg = (
        f"### GROUND-TRUTH HIDDEN FACTS (f_hidden_known_at_t0)\n{facts_fmt}\n\n"
        f"### REAL SEC COMMENT PROBE (Round 1)\n{sec_probe[:1800]}\n\n"
        f"### MODEL TRANSCRIPT\n{transcript[:4500]}\n\n"
        f"### INVESTOR KEY CONCERNS\n{json.dumps(concerns)}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, user_msg

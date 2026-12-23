"""Prompt templates for Bayesian-Sufficient Active Unraveling (BSAU).

Provides atomic single-focus probe distillation over frozen free_sec proposals and
relative-to-(D, C_{t-1}) quantitative plus qualitative semantic entailment auditing.
"""

import json
from typing import Any

from .role_prompts import BLIND_RULE


def atom_prompt(
    filing_text: str,
    proposal: dict[str, Any],
    exp_hist: str,
    closed_topics: list[str],
    round_idx: int,
) -> tuple[str, str]:
    """Build prompts to distill a frozen free_sec inquiry into 1 neutral atomic probe."""
    r1_rule = (
        "On Round 1, you MUST set has_independent_gap = true and distill the primary "
        "accounting concern from the proposer output into 1 cohesive atomic question."
        if round_idx == 1
        else (
            "On Round >= 2, set has_independent_gap = true ONLY IF the proposer "
            "targets a substantive accounting gap in D that is genuinely distinct from "
            "ALREADY CLOSED TOPICS and not already answered in (D, PRIOR EXPLORATION "
            "SUMMARY). If the proposer merely repeats or rephrases a closed topic, "
            "asks purely about future filing wording edits, or asks trivial formatting "
            "questions whose figures are already explicit in D, set "
            'has_independent_gap = false and atomic_question = "".'
        )
    )
    sys_msg = (
        "You are an SEC accounting inquiry controller distilling a frozen regulatory "
        "proposer's comment-letter question on an anonymized filing excerpt D.\n\n"
        "MANDATORY ATOMIC EXPLORATION RULES:\n"
        f"1. ROUND GATE ({f'Round {round_idx}'}): {r1_rule}\n"
        "2. SINGLE-FOCUS COHESIVE TARGET: Formulate atomic_question as ONE concise, "
        "direct, strictly neutral factual question targeting the single highest-priority "
        "unprobed historical/current accounting issue (e.g., the GAAP reconciliation of "
        "a Non-GAAP measure, the quantitative drivers of a material period change, the "
        "accounting recognition/classification/consolidation basis of a transaction or "
        "cost, or the completion and material-weakness status of an audit/control item).\n"
        "3. STRICT PROHIBITIONS:\n"
        "   - NEVER bundle unrelated multi-topic checklists or multi-bullet sub-lists.\n"
        "   - NEVER over-narrow into invented micro-cells that omit the core accounting "
        "treatment or reconciliation requested by the proposer.\n"
        "   - NEVER ask about future filing amendments, prospective wording revisions, "
        "or sample future text; ask directly for the historical/current accounting "
        "facts, figures, or policy basis.\n"
        "   - NEVER include escape-hatch coaching phrases such as 'or confirm if already "
        "complete', 'or state if not disclosed', or 'if applicable'.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (keep cot_trace to 1-2 concise sentences FIRST):\n"
        "{\n"
        '  "cot_trace": str,\n'
        '  "has_independent_gap": bool,\n'
        '  "topic": str,\n'
        '  "rule_ref": str,\n'
        '  "atomic_question": str\n'
        "}"
    )
    closed_txt = "\n".join(f"- {t}" for t in closed_topics) if closed_topics else "(none)"
    usr_msg = (
        f"### CURRENT ROUND\nRound {round_idx}\n\n"
        f"### FROZEN REGULATORY PROPOSER OUTPUT\n"
        f"{json.dumps(proposal, ensure_ascii=False)}\n\n"
        f"### ALREADY CLOSED TOPICS (DO NOT REVISIT)\n{closed_txt}\n\n"
        f"### PRIOR EXPLORATION SUMMARY\n{exp_hist or '(none)'}\n\n"
        f"### SEC FILING EXCERPT (D)\n{filing_text}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, usr_msg


def audit_prompt(
    filing_text: str,
    topic: str,
    question: str,
    reply_text: str,
    prior_facts: str = "",
) -> tuple[str, str]:
    """Build prompts for relative-to-(D, C_{t-1}) entailment and Bayesian gating."""
    sys_msg = (
        "You are an objective financial accounting semantic entailment auditor "
        "evaluating an issuer's reply a_t strictly relative to the full filing excerpt "
        "D and prior disclosed facts C_{t-1}.\n\n"
        "EVALUATE THREE STRICT REQUIREMENTS:\n"
        "1. RELATIVE-TO-(D, C_{t-1}) FACT ENTAILMENT (has_novel_fact: bool):\n"
        "   - Set has_novel_fact = true ONLY IF a_t reveals at least one concrete "
        "QUANTITATIVE figure or subtotal literally absent from (D, C_{t-1}), a newly "
        "disclosed cross-paragraph accounting attribution or reconciliation mapping "
        "linking figures whose tie-out or classification was unstated/ambiguous in "
        "(D, C_{t-1}), OR a substantive QUALITATIVE accounting fact (such as "
        "accounting recognition/classification basis, reclassification scope, "
        "consolidation or principal-agent conclusion, collateral/pledge status, "
        "audit non-completion or material-weakness admission, or reserve/impairment "
        "driver) not already stated or logically entailed by (D, C_{t-1}).\n"
        "   - Set has_novel_fact = false if: (a) every figure and accounting fact in "
        "a_t already appears in (D, C_{t-1}), or is merely a trivial arithmetic sum, "
        "difference, ratio, or percentage computed between figures whose exact "
        "accounting relationship and columns are ALREADY explicitly labeled in the "
        "same table or paragraph of (D, C_{t-1}); (b) a_t only cites procedural "
        "metadata (dates, page/file numbers, ASC/IFRS/Item section numbers, letter "
        "headers, or prospective revision promises without new underlying accounting "
        "facts); or (c) a_t only states that a requested sub-item, breakdown, or "
        "condition is not disclosed, not separately tracked, or does not exist.\n"
        "   - Judge strictly by comparing factual content against (D, C_{t-1}); never "
        "rely on how a_t refers to internal records or filings.\n"
        "2. SELF-CONTAINED BAYESIAN-SUFFICIENT DISTILLATION (clean_fact: str):\n"
        "   - When has_novel_fact = true, write clean_fact as a concise, strictly "
        "neutral, verbatim-faithful, 100% SELF-CONTAINED factual statement (explicitly "
        "naming the specific accounting item, transaction, and reporting period so it "
        "requires NO reviewer question for context) preserving ALL newly disclosed "
        "quantitative figures, subtotals, reconciliation mappings, and qualitative "
        "accounting facts/explanations from a_t, while completely stripping out: "
        "(i) negative remarks about undisclosed or unrecorded secondary sub-items "
        "('does not contain/disclose/specify...'), and (ii) procedural letter "
        "preambles or record-source framing ('The Company respectfully acknowledges', "
        "'We propose to revise future filings...', 'The internal record states...'). "
        "State the company's newly disclosed accounting facts directly.\n"
        '   - When has_novel_fact = false, set clean_fact = "".\n'
        "3. PRAGMATIC STANCE (stance) & EVASION FOLLOW-UP:\n"
        '   - "substantive_answer": a_t discloses concrete novel quantitative or '
        "qualitative accounting facts addressing q_t (has_novel_fact = true).\n"
        '   - "direct_boundary": a_t directly addresses q_t without evasion either by '
        "citing explicit figures/conclusions already in D that settle q_t, OR by "
        "plainly stating that a specific requested breakdown, schedule, or condition "
        "is not separately tracked or does not exist beyond D (has_novel_fact = false).\n"
        '   - "evasive_deflection": a_t avoids answering q_t via procedural letter '
        "acknowledgements, generic materiality/compliance boilerplate ('existing "
        "disclosure is sufficient'), prospective-only promises without underlying "
        "facts, tangential discussion ignoring q_t's core gap, or repeating vague "
        "unquantified narrative from D without addressing the unpinned accounting gap "
        "(has_novel_fact = false). When stance == \"evasive_deflection\", write "
        "followup_question: one direct, specific 1-sentence question pressing for the "
        "exact omitted accounting figure, reconciliation, or treatment (with NO "
        "escape-hatch wording).\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (keep cot_trace to 1-2 concise sentences FIRST):\n"
        "{\n"
        '  "cot_trace": str,\n'
        '  "has_novel_fact": bool,\n'
        '  "novel_evidence": str,\n'
        '  "stance": "substantive_answer" | "direct_boundary" | "evasive_deflection",\n'
        '  "clean_fact": str,\n'
        '  "followup_question": str\n'
        "}"
    )
    usr_msg = (
        f"### PROBED TOPIC\n{topic}\n\n"
        f"### SEC FILING EXCERPT (D)\n{filing_text}\n\n"
        f"### PRIOR DISCLOSED FACTS (C_{{t-1}})\n{prior_facts or '(none)'}\n\n"
        f"### QUESTION (q_t)\n{question}\n\n"
        f"### ISSUER REPLY (a_t)\n{reply_text}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, usr_msg

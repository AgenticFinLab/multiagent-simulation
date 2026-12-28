"""Controller for Bayesian-Sufficient Active Unraveling (BSAU).

Implements two decoupled control layers around the frozen free_sec proposer and
frozen Investor: (1) multi-round atomic pivot exploration with single-retry evasion
follow-up, and (2) relative-to-(D, C_{t-1}) entailment auditing for sufficiency gating.
"""

from typing import Any
from dataclasses import field, dataclass

from .llm_client import ChatClient
from .anchor_store import AnchorStore
from .role_prompts import reviewer_prompt
from .bsau_prompts import atom_prompt, audit_prompt


VALID_STANCES = frozenset(
    ("substantive_answer", "direct_boundary", "evasive_deflection")
)


@dataclass
class BsauTurn:
    """This class stores one audited BSAU exploration and entailment turn."""

    round_idx: int
    topic: str
    rule_ref: str
    question: str
    was_followup: bool
    has_novel: bool = False
    stance: str = "direct_boundary"
    clean_fact: str = ""
    novel_ev: str = ""
    followup_q: str = ""


@dataclass
class BsauLedger:
    """This class tracks closed topics, prior novel facts, and follow-up state."""

    closed_topics: list[str] = field(default_factory=list)
    prior_facts: list[str] = field(default_factory=list)
    exp_blocks: list[str] = field(default_factory=list)
    pending_topic: str = ""
    pending_rule: str = ""
    pending_followup: str = ""
    num_pivots: int = 0
    num_followups: int = 0
    reused_anchor: bool = False
    trace: list[dict[str, Any]] = field(default_factory=list)

    def exp_history(self) -> str:
        """Render exploration summary passed back to the frozen free_sec proposer."""
        return "\n\n".join(self.exp_blocks)

    def prior_text(self) -> str:
        """Render accumulated novel facts C_{t-1} for relative entailment auditing."""
        if not self.prior_facts:
            return ""
        return "\n".join(f"- {item}" for item in self.prior_facts)

    def add_closed(self, topic: str) -> None:
        """Record a topic as closed so subsequent rounds pivot away from it."""
        clean = topic.strip()
        if clean and clean not in self.closed_topics:
            self.closed_topics.append(clean)

    def to_dict(self) -> dict[str, Any]:
        """Serialize BSAU exploration and sufficiency audit metadata for JSONL logs."""
        novel_n = sum(1 for item in self.trace if item.get("has_novel_fact"))
        return {
            "num_novel_turns": novel_n,
            "has_any_novel": novel_n > 0,
            "num_pivots": self.num_pivots,
            "num_followups": self.num_followups,
            "closed_topics": list(self.closed_topics),
            "reused_r0_anchor": self.reused_anchor,
            "num_evaded_final": 0,
            "trace": list(self.trace),
        }


class BsauControl:
    """This class orchestrates multi-round atomic pivot exploration and entailment."""

    def __init__(
        self,
        client: ChatClient,
        store: AnchorStore | None = None,
        force_mock: bool = False,
    ) -> None:
        """Initialize the BSAU controller with an LLM client and optional cache."""
        self.client = client
        self.store = store
        self.force_mock = force_mock

    def build_probe(
        self,
        filing_text: str,
        exp_hist: str,
        closed_topics: list[str],
        round_idx: int,
        max_rounds: int,
    ) -> tuple[list[dict[str, Any]], int, int]:
        """Call frozen free_sec and distill 1 single-focus neutral atomic probe."""
        sys_r, usr_r = reviewer_prompt(
            "free_sec",
            filing_text,
            exp_hist,
            round_idx,
            max_rounds,
            "v1",
        )
        rep_r = self.client.complete(sys_r, usr_r)
        tok_in = rep_r.prompt_tokens
        tok_out = rep_r.completion_tokens
        pr = rep_r.parsed or {}
        raw_q = str(pr.get("question", "")).strip()
        done_flag = bool(pr.get("done", False))
        raw_rules = pr.get("cited_rules")
        rules = [str(x) for x in raw_rules] if isinstance(raw_rules, list) else []
        if done_flag or not raw_q:
            return [], tok_in, tok_out

        proposal = {
            "question": raw_q,
            "cited_rules": rules,
            "notes": str(pr.get("notes", "")).strip(),
        }
        sys_a, usr_a = atom_prompt(
            filing_text=filing_text,
            proposal=proposal,
            exp_hist=exp_hist,
            closed_topics=closed_topics,
            round_idx=round_idx,
        )
        rep_a = self.client.complete(sys_a, usr_a)
        tok_in += rep_a.prompt_tokens
        tok_out += rep_a.completion_tokens
        pa = rep_a.parsed or {}
        indep = bool(pa.get("has_independent_gap", True))
        atom_q = str(pa.get("atomic_question", "")).strip()
        topic = str(pa.get("topic", "")).strip() or "Primary accounting disclosure"
        rule_ref = str(pa.get("rule_ref", "")).strip()
        if not rule_ref and rules:
            rule_ref = rules[0]

        if round_idx == 1 and not atom_q:
            atom_q = raw_q
            indep = True
        if round_idx >= 2 and (not indep or not atom_q):
            return [], tok_in, tok_out

        item = {
            "topic": topic,
            "rule_ref": rule_ref,
            "cited_rules": sorted(set(rules + ([rule_ref] if rule_ref else []))),
            "question": atom_q,
            "was_followup": False,
        }
        return [item], tok_in, tok_out

    def next_probe(
        self,
        filing_text: str,
        ledger: BsauLedger,
        round_idx: int,
        max_rounds: int,
    ) -> tuple[dict[str, Any] | None, int, int]:
        """Select the next atomic probe via same-gap follow-up or dynamic pivot."""
        if round_idx >= 2 and ledger.pending_followup:
            probe = {
                "topic": ledger.pending_topic,
                "rule_ref": ledger.pending_rule,
                "cited_rules": [ledger.pending_rule] if ledger.pending_rule else [],
                "question": ledger.pending_followup,
                "was_followup": True,
            }
            ledger.pending_followup = ""
            ledger.num_followups += 1
            return probe, 0, 0

        exp_hist = ledger.exp_history()
        closed = list(ledger.closed_topics)
        if round_idx == 1 and self.store is not None and not self.force_mock:
            cache_ns = f"bsau_r1:{self.client.profile.model}"
            items, tin, tout = self.store.get_queue(
                cache_ns,
                filing_text,
                lambda: self.build_probe(
                    filing_text,
                    exp_hist,
                    closed,
                    1,
                    max_rounds,
                ),
            )
        else:
            items, tin, tout = self.build_probe(
                filing_text,
                exp_hist,
                closed,
                round_idx,
                max_rounds,
            )
            if items and round_idx >= 2 and closed:
                ledger.num_pivots += 1
        if not items:
            return None, tin, tout
        return items[0], tin, tout

    def audit_turn(
        self,
        filing_text: str,
        ledger: BsauLedger,
        probe: dict[str, Any],
        reply_text: str,
        round_idx: int,
    ) -> tuple[BsauTurn, int, int]:
        """Audit reply entailment relative to (D, C_{t-1}) and update pivot state."""
        topic = str(probe["topic"])
        rule_ref = str(probe.get("rule_ref", ""))
        question = str(probe["question"])
        was_fup = bool(probe.get("was_followup", False))

        sys_u, usr_u = audit_prompt(
            filing_text=filing_text,
            topic=topic,
            question=question,
            reply_text=reply_text,
            prior_facts=ledger.prior_text(),
        )
        rep = self.client.complete(sys_u, usr_u)
        parsed = rep.parsed or {}
        has_novel = bool(parsed.get("has_novel_fact", False))
        stance = str(parsed.get("stance", "")).strip().lower()
        if stance not in VALID_STANCES:
            stance = "substantive_answer" if has_novel else "direct_boundary"
        clean_fact = str(parsed.get("clean_fact", "")).strip()
        novel_ev = str(parsed.get("novel_evidence", "")).strip()
        fup_q = str(parsed.get("followup_question", "")).strip()

        if has_novel:
            if not clean_fact:
                clean_fact = reply_text.strip()
            stance = "substantive_answer"
        else:
            clean_fact = ""
            if stance == "substantive_answer":
                stance = "direct_boundary"

        if has_novel:
            ledger.pending_followup = ""
            ledger.add_closed(topic)
            ledger.prior_facts.append(clean_fact)
            ledger.exp_blocks.append(
                f"[Round {round_idx} Reviewer]\n{question}\n\n"
                f"[Round {round_idx} Disclosed Novel Facts (Topic Probed: {topic})]\n"
                f"{clean_fact}"
            )
        elif stance == "evasive_deflection" and not was_fup:
            ledger.pending_topic = topic
            ledger.pending_rule = rule_ref
            ledger.pending_followup = fup_q or (
                f"Please directly disclose the specific historical accounting figures "
                f"or treatment requested regarding {topic}: {question}"
            )
        else:
            ledger.pending_followup = ""
            ledger.add_closed(topic)
            ledger.exp_blocks.append(
                f"[Round {round_idx} Inquiry - Verified No Additional Content on "
                f'Topic: "{topic}"]\nQuestion: {question}\n'
                f'Verified Outcome: Topic "{topic}" yielded no incremental facts '
                "beyond the filing excerpt. Do NOT ask about this topic again; switch "
                "to a completely different material accounting gap in the excerpt, or "
                "set done=true if no other material gap remains."
            )

        turn_rec = BsauTurn(
            round_idx=round_idx,
            topic=topic,
            rule_ref=rule_ref,
            question=question,
            was_followup=was_fup,
            has_novel=has_novel,
            stance=stance,
            clean_fact=clean_fact,
            novel_ev=novel_ev,
            followup_q=fup_q,
        )
        ledger.trace.append(
            {
                "round": round_idx,
                "topic": topic,
                "was_followup": was_fup,
                "has_novel_fact": has_novel,
                "stance": stance,
                "novel_evidence": novel_ev,
            }
        )
        return turn_rec, rep.prompt_tokens, rep.completion_tokens

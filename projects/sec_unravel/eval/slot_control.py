"""UnravelControl: Regulation-Grounded Slot Gating & Cross-Round Evasion Ledger.

Implements Mechanism 1 (common-knowledge statutory slot trigger & satisfaction gate
to suppress false alarms on complete filings) and Mechanism 2 (stateful evasion
ledger & explicit audited silence routing to activate Hollander refusal discounting).
"""

from typing import Any
from dataclasses import field, dataclass

from .role_prompts import (
    STATUTORY_SLOTS,
    gate_prompt,
    audit_prompt,
    probe_prompt,
)
from .llm_client import ChatClient


SLOT_INDEX: dict[str, dict[str, str]] = {item["slot_id"]: item for item in STATUTORY_SLOTS}


@dataclass
class SlotEntry:
    """This class tracks the disclosure state of one SEC statutory slot."""

    slot_id: str
    rule_ref: str
    status: str = "UNASKED"
    rounds_evaded: int = 0
    rationale: str = ""
    verbatim_evidence: str = ""


@dataclass
class EvasionLedger:
    """This class stores all active statutory slots and cross-round evasion state."""

    entries: dict[str, SlotEntry] = field(default_factory=dict)
    gate_skipped_all: bool = False

    def active_slots(self) -> list[dict[str, Any]]:
        """Return unresolved slots prioritized by prior evasion count."""
        unresolved = [
            e
            for e in self.entries.values()
            if e.status in ("MISSING", "UNASKED", "EVADED")
        ]
        unresolved.sort(key=lambda x: (-x.rounds_evaded, x.slot_id))
        return [
            {
                "slot_id": e.slot_id,
                "rule_ref": e.rule_ref,
                "status": e.status,
                "rounds_evaded": e.rounds_evaded,
                "rationale": e.rationale,
            }
            for e in unresolved
        ]

    def render_summary(self) -> str:
        """Render the Audited Silence Ledger handed to the Investor at Round K."""
        resolved = [e for e in self.entries.values() if e.status == "RESOLVED"]
        satisfied = [e for e in self.entries.values() if e.status == "SATISFIED"]
        evaded = [
            e
            for e in self.entries.values()
            if e.status in ("EVADED", "MISSING", "UNASKED")
        ]

        if not evaded and not resolved:
            # Gate early-stop on complete filing: return empty ledger to avoid biasing Investor.
            return ""
        lines = [
            f"Satisfied Pre-Q&A Slots: {len(satisfied)}",
            f"Resolved via Verbatim Q&A Slots: {len(resolved)}",
            f"Unresolved / Evaded Slots: {len(evaded)}",
        ]
        if not evaded:
            lines.append(
                "AUDIT NOTE: All probed disclosure gaps were resolved with verbatim "
                "figures below. Evaluate fundamental financial risks normally."
            )
        else:
            lines.append(
                "AUDIT CONCLUSION: Management failed to resolve the statutory "
                "disclosure gap(s) below despite targeted probing:"
            )
            for item in evaded:
                lines.append(
                    f"- [{item.slot_id} | {item.rule_ref}] status={item.status} "
                    f"rounds_evaded={item.rounds_evaded}: {item.rationale}"
                )
        if resolved:
            lines.append("RESOLVED VERBATIM EVIDENCE:")
            for item in resolved:
                lines.append(
                    f"- [{item.slot_id} | {item.rule_ref}]: "
                    f"{item.verbatim_evidence[:320]}"
                )
        return "\n".join(lines)

    def to_dict(self) -> dict[str, Any]:
        """Serialize the evasion ledger for JSONL checkpoint logging."""
        return {
            "gate_skipped_all": self.gate_skipped_all,
            "num_evaded_final": sum(
                1 for e in self.entries.values() if e.status in ("EVADED", "MISSING", "UNASKED")
            ),
            "num_resolved": sum(1 for e in self.entries.values() if e.status == "RESOLVED"),
            "num_satisfied": sum(1 for e in self.entries.values() if e.status == "SATISFIED"),
            "entries": [
                {
                    "slot_id": e.slot_id,
                    "rule_ref": e.rule_ref,
                    "status": e.status,
                    "rounds_evaded": e.rounds_evaded,
                    "verbatim_evidence": e.verbatim_evidence[:300],
                }
                for e in self.entries.values()
            ],
        }


class UnravelControl:
    """This class orchestrates Slot Gating and Cross-Round Evasion Ledger control."""

    def __init__(
        self,
        client: ChatClient,
        use_gating: bool = True,
        use_ledger: bool = True,
    ) -> None:
        """Initialize UnravelControl with optional Mechanism 1/2 ablation flags."""
        self.client = client
        self.use_gating = use_gating
        self.use_ledger = use_ledger

    def run_gate(self, filing_text: str) -> tuple[EvasionLedger, int, int]:
        """Run Mechanism 1 trigger & satisfaction gate over the 7 SEC slots."""
        ledger = EvasionLedger()
        if not self.use_gating:
            # Ablation A (w/o Slot Gating): activate core slots without satisfaction check.
            for slot in STATUTORY_SLOTS[:4]:
                ledger.entries[slot["slot_id"]] = SlotEntry(
                    slot_id=slot["slot_id"],
                    rule_ref=slot["rule_ref"],
                    status="MISSING",
                    rationale=slot["requirement"],
                )
            return ledger, 0, 0

        sys_msg, usr_msg = gate_prompt(filing_text)
        reply = self.client.complete(sys_msg, usr_msg)
        raw_slots = reply.parsed.get("slots")
        if not isinstance(raw_slots, list):
            raw_slots = []

        for item in raw_slots:
            if not isinstance(item, dict):
                continue
            sid = str(item.get("slot_id", "")).strip()
            meta = SLOT_INDEX.get(sid)
            if not meta:
                continue
            raw_st = str(item.get("status", "NOT_APPLICABLE")).strip().upper()
            if raw_st not in ("NOT_APPLICABLE", "SATISFIED", "MISSING"):
                raw_st = "NOT_APPLICABLE"
            if raw_st == "NOT_APPLICABLE":
                continue
            ev_quote = str(item.get("evidence_quote", "")).strip()
            # Require verbatim quantitative evidence before rubber-stamping SATISFIED.
            if raw_st == "SATISFIED" and len(ev_quote) < 12 and not self.client.force_mock:
                raw_st = "MISSING"
            ledger.entries[sid] = SlotEntry(
                slot_id=sid,
                rule_ref=meta["rule_ref"],
                status=raw_st,
                rationale=str(item.get("rationale", meta["requirement"])),
            )

        if not ledger.active_slots():
            ledger.gate_skipped_all = True
        return ledger, reply.prompt_tokens, reply.completion_tokens

    def next_probe(
        self,
        filing_text: str,
        ledger: EvasionLedger,
        history: str,
        round_idx: int,
        max_rounds: int,
    ) -> tuple[dict[str, Any], int, int]:
        """Generate the next slot-locked question for active unresolved slots."""
        targets = ledger.active_slots()[:3]
        if not targets:
            return {"done": True, "question": "", "cited_rules": [], "target_slot_ids": []}, 0, 0
        sys_msg, usr_msg = probe_prompt(filing_text, targets, history, round_idx, max_rounds)
        reply = self.client.complete(sys_msg, usr_msg)
        parsed = reply.parsed or {}
        question = str(parsed.get("question", "")).strip()
        if not question:
            rule_ref = targets[0]["rule_ref"]
            question = f"Please quantify the omitted details required under {rule_ref}."
        cited = parsed.get("cited_rules")
        if not isinstance(cited, list) or not cited:
            cited = [t["rule_ref"] for t in targets]
        out = {
            "done": bool(parsed.get("done", False)),
            "question": question,
            "cited_rules": [str(r) for r in cited],
            "target_slot_ids": [t["slot_id"] for t in targets],
        }
        return out, reply.prompt_tokens, reply.completion_tokens

    def update_ledger(
        self,
        ledger: EvasionLedger,
        target_ids: list[str],
        question: str,
        issuer_reply: str,
        issuer_action: str,
    ) -> tuple[int, int]:
        """Update the Cross-Round Evasion Ledger after inspecting an Issuer reply."""
        if not self.use_ledger or not target_ids:
            return 0, 0
        targets = [
            {
                "slot_id": sid,
                "rule_ref": ledger.entries[sid].rule_ref,
                "rationale": ledger.entries[sid].rationale,
            }
            for sid in target_ids
            if sid in ledger.entries
        ]
        if not targets:
            return 0, 0

        sys_msg, usr_msg = audit_prompt(targets, question, issuer_reply)
        reply = self.client.complete(sys_msg, usr_msg)
        updates = reply.parsed.get("slot_updates")
        seen: set[str] = set()
        if isinstance(updates, list):
            for upd in updates:
                if not isinstance(upd, dict):
                    continue
                sid = str(upd.get("slot_id", "")).strip()
                if sid not in ledger.entries:
                    continue
                seen.add(sid)
                entry = ledger.entries[sid]
                st = str(upd.get("status", "EVADED")).strip().upper()
                if st == "RESOLVED" and issuer_action != "evade":
                    entry.status = "RESOLVED"
                    entry.verbatim_evidence = str(
                        upd.get("verbatim_evidence", issuer_reply[:240])
                    )
                else:
                    entry.status = "EVADED"
                    entry.rounds_evaded += 1

        for sid in target_ids:
            if sid in ledger.entries and sid not in seen:
                entry = ledger.entries[sid]
                if issuer_action == "evade":
                    entry.status = "EVADED"
                    entry.rounds_evaded += 1
        return reply.prompt_tokens, reply.completion_tokens

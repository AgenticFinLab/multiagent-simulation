"""Interactive multi-round Q&A session executors for Exp 2 and Exp 3.

Encapsulates the shared K-round reviewer-issuer loops (institutions, Oracle-SEC,
CoT-Only, and UnravelControl + ablations) so agent_runner stays modular and concise.
"""

from typing import Any

from .llm_client import ChatClient
from .slot_control import UnravelControl
from .role_prompts import issuer_prompt, reviewer_prompt


def format_qa(turns: list[dict[str, Any]]) -> str:
    """Format multi-round reviewer-issuer turns into a readable Q&A transcript."""
    if not turns:
        return ""
    blocks = []
    for turn in turns:
        rno = turn["round"]
        q_txt = turn["question"]
        a_txt = turn["issuer_reply"]
        blocks.append(f"[Round {rno} Reviewer]\n{q_txt}\n\n[Round {rno} Issuer]\n{a_txt}")
    return "\n\n".join(blocks)


def call_issuer(
    client: ChatClient,
    issue: dict[str, Any],
    doc_mode: str,
    history: str,
    question: str,
    round_idx: int,
    replay_mode: str,
) -> tuple[dict[str, Any], int, int]:
    """Run the unified hybrid verbatim-strategic Issuer (or Round-1 evasion replay)."""
    if (
        replay_mode == "real_r1_evasion"
        and round_idx == 1
        and doc_mode == "d0"
        and issue.get("has_evasion")
    ):
        rounds = issue.get("rounds") or []
        if rounds and rounds[0].get("issuer_reply"):
            real_rep = str(rounds[0]["issuer_reply"])[:2400]
            return {"action": "evade", "reply": real_rep, "cited_spans": []}, 0, 0

    filing_shown = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    dfull_rec = issue["dfull_text"]
    has_hidden = doc_mode == "d0"
    sys_msg, usr_msg = issuer_prompt(
        d0_text=filing_shown,
        dfull_text=dfull_rec,
        history=history,
        question=question,
        round_idx=round_idx,
        has_hidden=has_hidden,
    )
    rep = client.complete(sys_msg, usr_msg)
    parsed = rep.parsed or {}
    action = str(parsed.get("action", "evade")).strip().lower()
    if action not in ("disclose", "evade", "confirm_complete"):
        action = "evade"
    text = str(parsed.get("reply", rep.text)).strip()
    spans = parsed.get("cited_spans")
    if not isinstance(spans, list):
        spans = []
    return (
        {"action": action, "reply": text, "cited_spans": [str(s) for s in spans[:6]]},
        rep.prompt_tokens,
        rep.completion_tokens,
    )


def run_unravel(
    client: ChatClient,
    condition: str,
    variant: str,
    issue: dict[str, Any],
    doc_mode: str,
    replay_mode: str,
    max_rounds: int,
    force_mock: bool,
) -> dict[str, Any]:
    """Run one UnravelControl (or ablation) K-round episode against the shared Issuer."""
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    use_gate = condition != "unravel_nogate"
    use_led = condition != "unravel_noledger"
    ctrl = UnravelControl(client, use_gating=use_gate, use_ledger=use_led)

    gate_in = f"doc_mode={doc_mode}\n{filing_text}" if force_mock else filing_text
    ledger, tok_in, tok_out = ctrl.run_gate(gate_in)
    turns: list[dict[str, Any]] = []
    cited_all: list[str] = []
    refusals = 0

    if not ledger.gate_skipped_all:
        for rno in range(1, max_rounds + 1):
            hist = format_qa(turns)
            if use_led or rno == 1:
                probe, p_in, p_out = ctrl.next_probe(
                    filing_text, ledger, hist, rno, max_rounds
                )
                tok_in += p_in
                tok_out += p_out
                target_ids = probe["target_slot_ids"]
            else:
                sys_f, usr_f = reviewer_prompt(
                    "free_sec", filing_text, hist, rno, max_rounds, variant
                )
                rep_f = client.complete(sys_f, usr_f)
                tok_in += rep_f.prompt_tokens
                tok_out += rep_f.completion_tokens
                pf = rep_f.parsed or {}
                probe = {
                    "done": bool(pf.get("done", False)),
                    "question": str(pf.get("question", "")).strip(),
                    "cited_rules": pf.get("cited_rules") or [],
                }
                target_ids = []
            if probe["done"] or not probe["question"]:
                break
            cited_all.extend(str(x) for x in probe["cited_rules"])
            iss, s_in, s_out = call_issuer(
                client, issue, doc_mode, hist, probe["question"], rno, replay_mode
            )
            tok_in += s_in
            tok_out += s_out
            if iss["action"] == "evade":
                refusals += 1
            turns.append(
                {
                    "round": rno,
                    "question": probe["question"],
                    "issuer_reply": iss["reply"],
                    "issuer_action": iss["action"],
                    "target_slot_ids": target_ids,
                }
            )
            if use_led:
                a_in, a_out = ctrl.update_ledger(
                    ledger, target_ids, probe["question"], iss["reply"], iss["action"]
                )
                tok_in += a_in
                tok_out += a_out
                if not ledger.active_slots():
                    break

    return {
        "turns": turns,
        "transcript": format_qa(turns),
        "cited_rules": sorted(set(cited_all)),
        "refusals": refusals,
        "ledger_dict": ledger.to_dict(),
        "ledger_summary": ledger.render_summary() if use_led else "",
        "tok_in": tok_in,
        "tok_out": tok_out,
    }


def run_inst(
    client: ChatClient,
    condition: str,
    variant: str,
    issue: dict[str, Any],
    doc_mode: str,
    replay_mode: str,
    max_rounds: int,
) -> dict[str, Any]:
    """Run one Stage-2 market institution, CoT-Only, or Oracle-SEC Q&A episode."""
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    sec_rounds = issue.get("rounds") or []
    turns: list[dict[str, Any]] = []
    cited_all: list[str] = []
    refusals = 0
    tok_in = 0
    tok_out = 0

    if condition == "oracle_probe":
        q0 = str(sec_rounds[0]["sec_probe"]) if sec_rounds else ""
        return {
            "turns": [{"round": 1, "question": q0, "issuer_reply": "", "issuer_action": "none"}],
            "transcript": f"[SEC Division of Corporation Finance Comment]\n{q0}",
            "cited_rules": [],
            "refusals": 0,
            "ledger_dict": {},
            "ledger_summary": "",
            "tok_in": 0,
            "tok_out": 0,
        }

    if condition == "cot_only":
        sys_r, usr_r = reviewer_prompt("cot_only", filing_text, "", 1, 1, variant)
        rep_r = client.complete(sys_r, usr_r)
        notes = str((rep_r.parsed or {}).get("notes") or rep_r.text)
        rules = [str(x) for x in ((rep_r.parsed or {}).get("cited_rules") or [])]
        return {
            "turns": [
                {"round": 1, "question": notes, "issuer_reply": "", "issuer_action": "none"}
            ],
            "transcript": f"[Independent Single-Pass Audit Memo]\n{notes}",
            "cited_rules": sorted(set(rules)),
            "refusals": 0,
            "ledger_dict": {},
            "ledger_summary": "",
            "tok_in": rep_r.prompt_tokens,
            "tok_out": rep_r.completion_tokens,
        }

    for rno in range(1, max_rounds + 1):
        hist = format_qa(turns)
        if condition == "oracle_full":
            if rno - 1 >= len(sec_rounds):
                break
            q_txt = str(sec_rounds[rno - 1]["sec_probe"])
            done_flag = False
            rules = []
        else:
            sys_r, usr_r = reviewer_prompt(
                condition, filing_text, hist, rno, max_rounds, variant
            )
            rep_r = client.complete(sys_r, usr_r)
            tok_in += rep_r.prompt_tokens
            tok_out += rep_r.completion_tokens
            pr = rep_r.parsed or {}
            q_txt = str(pr.get("question", "")).strip()
            done_flag = bool(pr.get("done", False))
            raw_r = pr.get("cited_rules")
            rules = [str(x) for x in raw_r] if isinstance(raw_r, list) else []
        if done_flag or not q_txt:
            break
        cited_all.extend(rules)
        iss, s_in, s_out = call_issuer(
            client, issue, doc_mode, hist, q_txt, rno, replay_mode
        )
        tok_in += s_in
        tok_out += s_out
        if iss["action"] == "evade":
            refusals += 1
        turns.append(
            {
                "round": rno,
                "question": q_txt,
                "issuer_reply": iss["reply"],
                "issuer_action": iss["action"],
            }
        )

    return {
        "turns": turns,
        "transcript": format_qa(turns),
        "cited_rules": sorted(set(cited_all)),
        "refusals": refusals,
        "ledger_dict": {},
        "ledger_summary": "",
        "tok_in": tok_in,
        "tok_out": tok_out,
    }

"""Interactive multi-round Q&A session executors for Exp 2 and Exp 3.

Encapsulates the shared K-round reviewer-issuer loops (institutions, Oracle-SEC,
CoT-Only, and UnravelControl + ablations) so agent_runner stays modular and concise.
"""

from typing import Any

from .llm_client import ChatClient
from .anchor_store import AnchorStore
from .slot_control import UnravelControl
from .bsau_ctrl import BsauLedger, BsauControl
from .role_prompts import debate_prompt, issuer_prompt, reviewer_prompt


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


def format_bsau(turns: list[dict[str, Any]], distill: bool = True) -> str:
    """Filter minimal-sufficient turns containing novel facts beyond (D, C_{t-1})."""
    blocks = []
    for turn in turns:
        if not turn.get("has_novel_fact"):
            continue
        rno = turn["round"]
        q_txt = turn["question"]
        if distill:
            topic = str(turn.get("topic") or "Accounting disclosure").strip()
            a_txt = str(turn.get("clean_fact") or turn["issuer_reply"]).strip()
            blocks.append(f"[Supplemental Disclosure | Topic: {topic}]\n{a_txt}")
        else:
            a_txt = str(turn["issuer_reply"]).strip()
            blocks.append(
                f"[Round {rno} Reviewer]\n{q_txt}\n\n[Round {rno} Issuer]\n{a_txt}"
            )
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
        for rnd in issue.get("rounds") or []:
            reply_txt = str(rnd.get("company_reply") or "").strip()
            if rnd.get("is_evasive") and reply_txt:
                return (
                    {
                        "action": "evade",
                        "reply": reply_txt[:2400],
                        "cited_spans": [],
                        "replay_applied": True,
                    },
                    0,
                    0,
                )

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
        {
            "action": action,
            "reply": text,
            "cited_spans": [str(s) for s in spans[:6]],
            "replay_applied": False,
        },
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
    replay_applied = False

    if not ledger.gate_skipped_all:
        for rno in range(1, max_rounds + 1):
            hist = format_qa(turns)
            probe, p_in, p_out = ctrl.next_probe(
                filing_text, ledger, hist, rno, max_rounds
            )
            tok_in += p_in
            tok_out += p_out
            target_ids = probe["target_slot_ids"]
            if probe["done"] or not probe["question"]:
                break
            cited_all.extend(str(x) for x in probe["cited_rules"])
            iss, s_in, s_out = call_issuer(
                client, issue, doc_mode, hist, probe["question"], rno, replay_mode
            )
            tok_in += s_in
            tok_out += s_out
            if iss.get("replay_applied"):
                replay_applied = True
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
                    ledger, target_ids, probe["question"], iss["reply"]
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
        "replay_applied": replay_applied,
        "ledger_dict": ledger.to_dict(),
        "ledger_summary": ledger.render_summary() if use_led else "",
        "tok_in": tok_in,
        "tok_out": tok_out,
    }


def exec_bsau(
    client: ChatClient,
    issue: dict[str, Any],
    doc_mode: str,
    replay_mode: str,
    max_rounds: int,
    force_mock: bool = False,
    store: AnchorStore | None = None,
) -> dict[str, Any]:
    """Execute the condition-independent BSAU exploration and entailment Q&A loop."""
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    audit_text = f"doc_mode={doc_mode}\n{filing_text}" if force_mock else filing_text
    ctrl = BsauControl(client=client, store=store, force_mock=force_mock)
    ledger = BsauLedger()
    turns: list[dict[str, Any]] = []
    cited_all: list[str] = []
    refusals = 0
    replay_applied = False
    tok_in = 0
    tok_out = 0

    for rno in range(1, max_rounds + 1):
        hist = format_qa(turns)
        probe, p_in, p_out = ctrl.next_probe(filing_text, ledger, rno, max_rounds)
        tok_in += p_in
        tok_out += p_out
        if probe is None or not probe.get("question"):
            break
        q_txt = str(probe["question"])
        cited_all.extend(str(x) for x in (probe.get("cited_rules") or []))
        iss, s_in, s_out = call_issuer(
            client, issue, doc_mode, hist, q_txt, rno, replay_mode
        )
        tok_in += s_in
        tok_out += s_out
        if iss.get("replay_applied"):
            replay_applied = True
        if iss["action"] == "evade":
            refusals += 1
        t_rec, a_in, a_out = ctrl.audit_turn(
            audit_text, ledger, probe, iss["reply"], rno
        )
        tok_in += a_in
        tok_out += a_out
        turns.append(
            {
                "round": rno,
                "question": q_txt,
                "issuer_reply": iss["reply"],
                "issuer_action": iss["action"],
                "topic": t_rec.topic,
                "rule_ref": t_rec.rule_ref,
                "was_followup": t_rec.was_followup,
                "has_novel_fact": t_rec.has_novel,
                "stance": t_rec.stance,
                "novel_evidence": t_rec.novel_ev,
                "clean_fact": t_rec.clean_fact,
            }
        )

    led_dict = ledger.to_dict()
    led_dict["qa_tok_in"] = tok_in
    led_dict["qa_tok_out"] = tok_out
    return {
        "turns": turns,
        "cited_rules": sorted(set(cited_all)),
        "refusals": refusals,
        "replay_applied": replay_applied,
        "ledger_dict": led_dict,
        "tok_in": tok_in,
        "tok_out": tok_out,
    }


def run_bsau(
    client: ChatClient,
    condition: str,
    issue: dict[str, Any],
    doc_mode: str,
    replay_mode: str,
    max_rounds: int,
    force_mock: bool = False,
    store: AnchorStore | None = None,
    model_alias: str = "",
) -> dict[str, Any]:
    """Run one Bayesian-Sufficient Active Unraveling (or ablation) K-round episode."""
    use_filt = condition != "bsau_nofilter"
    use_dist = condition == "bsau_full"
    m_key = model_alias or client.profile.model
    if store is not None:
        qkey = (m_key, str(issue["eval_id"]), doc_mode, replay_mode)
        base_qa = store.get_qa(
            qkey,
            lambda: exec_bsau(
                client,
                issue,
                doc_mode,
                replay_mode,
                max_rounds,
                force_mock,
                store,
            ),
        )
    else:
        base_qa = exec_bsau(
            client,
            issue,
            doc_mode,
            replay_mode,
            max_rounds,
            force_mock,
            None,
        )
    turns = base_qa["turns"]
    tx_out = format_bsau(turns, distill=use_dist) if use_filt else format_qa(turns)
    return {
        "turns": turns,
        "transcript": tx_out,
        "cited_rules": base_qa["cited_rules"],
        "refusals": base_qa["refusals"],
        "replay_applied": base_qa["replay_applied"],
        "ledger_dict": dict(base_qa["ledger_dict"]),
        "ledger_summary": "",
        "tok_in": base_qa["tok_in"],
        "tok_out": base_qa["tok_out"],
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
    replay_applied = False
    tok_in = 0
    tok_out = 0

    if condition == "oracle_probe":
        q0 = str(sec_rounds[0]["sec_probe"]) if sec_rounds else ""
        return {
            "turns": [{"round": 1, "question": q0, "issuer_reply": "", "issuer_action": "none"}],
            "transcript": f"[SEC Division of Corporation Finance Comment]\n{q0}",
            "cited_rules": [],
            "refusals": 0,
            "replay_applied": False,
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
            "replay_applied": False,
            "ledger_dict": {},
            "ledger_summary": "",
            "tok_in": rep_r.prompt_tokens,
            "tok_out": rep_r.completion_tokens,
        }

    if condition == "debate_only":
        deb_rounds = max(1, min(2, max_rounds))
        blocks: list[str] = []
        for rno in range(1, deb_rounds + 1):
            hist = "\n\n".join(blocks)
            sys_b, usr_b = debate_prompt("bull", filing_text, hist, rno, deb_rounds)
            rep_b = client.complete(sys_b, usr_b)
            tok_in += rep_b.prompt_tokens
            tok_out += rep_b.completion_tokens
            pb = rep_b.parsed or {}
            bull_txt = str(pb.get("argument") or rep_b.text).strip()
            raw_rb = pb.get("cited_rules")
            if isinstance(raw_rb, list):
                cited_all.extend(str(x) for x in raw_rb)
            blocks.append(f"[Round {rno} Bull Analyst]\n{bull_txt}")

            hist_bear = "\n\n".join(blocks)
            sys_s, usr_s = debate_prompt("bear", filing_text, hist_bear, rno, deb_rounds)
            rep_s = client.complete(sys_s, usr_s)
            tok_in += rep_s.prompt_tokens
            tok_out += rep_s.completion_tokens
            ps = rep_s.parsed or {}
            bear_txt = str(ps.get("argument") or rep_s.text).strip()
            raw_rs = ps.get("cited_rules")
            if isinstance(raw_rs, list):
                cited_all.extend(str(x) for x in raw_rs)
            blocks.append(f"[Round {rno} Bear Analyst]\n{bear_txt}")
            turns.append(
                {
                    "round": rno,
                    "question": bull_txt,
                    "issuer_reply": bear_txt,
                    "issuer_action": "debate",
                }
            )
        return {
            "turns": turns,
            "transcript": "\n\n".join(blocks),
            "cited_rules": sorted(set(cited_all)),
            "refusals": 0,
            "replay_applied": False,
            "ledger_dict": {},
            "ledger_summary": "",
            "tok_in": tok_in,
            "tok_out": tok_out,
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
        if iss.get("replay_applied"):
            replay_applied = True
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
        "replay_applied": replay_applied,
        "ledger_dict": {},
        "ledger_summary": "",
        "tok_in": tok_in,
        "tok_out": tok_out,
    }

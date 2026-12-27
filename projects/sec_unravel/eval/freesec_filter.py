"""Apply BSAU Layer-2 sufficiency filtering to saved free_sec trajectories.

Reuses saved Stage-2 free_sec Q&A transcripts with zero new reviewer or issuer
calls, audits turns via bsau_prompts.audit_prompt, evaluates the frozen Investor,
and scores d0 HFRR with the 2-family Judge Ensemble.
"""

import os
import json
import hashlib
import logging
import pathlib
import argparse
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .llm_client import ChatClient
from .fin_engine import safe_float
from .qa_session import format_bsau
from .bsau_ctrl import VALID_STANCES
from .bsau_prompts import audit_prompt
from .role_prompts import judge_prompt
from .judge_runner import row_id, judge_tx, load_ckpt
from .eval_config import EvalConfig, load_env, load_eval
from .agent_runner import EvalRunner, load_done, load_issues


DEFAULT_TOPIC = "SEC accounting disclosure inquiry"


def load_freesec(
    exp2_path: pathlib.Path,
    models: set[str],
    allowed_ids: set[str],
) -> list[dict[str, Any]]:
    """Load deduplicated Stage-2 free_sec rows filtered by model and issue IDs."""
    dedup: dict[str, dict[str, Any]] = {}
    with exp2_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = json.loads(line)
            if str(row.get("condition", "")) != "free_sec":
                continue
            if models and str(row.get("model", "")) not in models:
                continue
            if allowed_ids and str(row.get("eval_id", "")) not in allowed_ids:
                continue
            parts = (
                str(row["model"]),
                str(row["eval_id"]),
                str(row["doc_mode"]),
                str(row["replay_mode"]),
            )
            dedup["|".join(parts)] = row
    return list(dedup.values())


def load_cache(path: pathlib.Path) -> dict[str, dict[str, Any]]:
    """Load audited free_sec records keyed by audit_key from JSONL."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                if rec.get("audit_key"):
                    out[str(rec["audit_key"])] = rec
            except json.JSONDecodeError:
                continue
    return out


def save_jsonl(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSON record atomically to a checkpoint JSONL file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def audit_row(
    runner: EvalRunner,
    row: dict[str, Any],
    issue: dict[str, Any],
) -> dict[str, Any]:
    """Audit all turns of one saved free_sec episode with BSAU Layer-2 gating."""
    model_alias = str(row["model"])
    doc_mode = str(row["doc_mode"])
    replay_mode = str(row["replay_mode"])
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    client = runner.get_client(model_alias)

    prior_facts: list[str] = []
    audited_turns: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    tok_in = 0
    tok_out = 0

    with client.bind_issue(issue["eval_id"]) as ep:
        for idx, turn in enumerate(row.get("turns") or []):
            rno = int(turn.get("round", idx + 1))
            q_txt = str(turn.get("question", "")).strip()
            a_txt = str(turn.get("issuer_reply", "")).strip()
            prior_str = "\n".join(f"- {x}" for x in prior_facts) if prior_facts else ""
            sys_u, usr_u = audit_prompt(
                filing_text=filing_text,
                topic=DEFAULT_TOPIC,
                question=q_txt,
                reply_text=a_txt,
                prior_facts=prior_str,
            )
            rep = client.complete(sys_u, usr_u)
            tok_in += rep.prompt_tokens
            tok_out += rep.completion_tokens
            parsed = rep.parsed or {}

            has_novel = bool(parsed.get("has_novel_fact", False))
            stance = str(parsed.get("stance", "")).strip().lower()
            if stance not in VALID_STANCES:
                stance = "substantive_answer" if has_novel else "direct_boundary"
            clean_fact = str(parsed.get("clean_fact", "")).strip()
            novel_ev = str(parsed.get("novel_evidence", "")).strip()
            if has_novel:
                clean_fact = clean_fact or a_txt
                stance = "substantive_answer"
                prior_facts.append(clean_fact)
            else:
                clean_fact = ""
                if stance == "substantive_answer":
                    stance = "direct_boundary"

            audited_turns.append(
                {
                    "round": rno,
                    "question": q_txt,
                    "issuer_reply": a_txt,
                    "issuer_action": str(turn.get("issuer_action", "")),
                    "topic": DEFAULT_TOPIC,
                    "rule_ref": "",
                    "was_followup": False,
                    "has_novel_fact": has_novel,
                    "stance": stance,
                    "novel_evidence": novel_ev,
                    "clean_fact": clean_fact,
                }
            )
            trace.append(
                {
                    "round": rno,
                    "topic": DEFAULT_TOPIC,
                    "was_followup": False,
                    "has_novel_fact": has_novel,
                    "stance": stance,
                    "novel_evidence": novel_ev,
                }
            )

    novel_n = sum(1 for item in trace if item.get("has_novel_fact"))
    akey = "|".join((model_alias, str(row["eval_id"]), doc_mode, replay_mode))
    return {
        "audit_key": akey,
        "model": model_alias,
        "eval_id": str(row["eval_id"]),
        "doc_mode": doc_mode,
        "replay_mode": replay_mode,
        "cited_rules": list(row.get("cited_rules") or []),
        "refusals": int(row.get("refusal_count", 0)),
        "replay_applied": bool(row.get("replay_applied", False)),
        "turns": audited_turns,
        "ledger_dict": {
            "num_novel_turns": novel_n,
            "has_any_novel": novel_n > 0,
            "num_pivots": 0,
            "num_followups": 0,
            "closed_topics": [],
            "reused_r0_anchor": False,
            "num_evaded_final": 0,
            "trace": trace,
        },
        "audit_tok_in": tok_in,
        "audit_tok_out": tok_out,
        "audit_cot_retries": ep.cot_retries,
        "audit_cot_hits": list(ep.cot_hits),
    }


def score_variant(
    runner: EvalRunner,
    audit_rec: dict[str, Any],
    issue: dict[str, Any],
    condition: str,
    distill: bool,
) -> dict[str, Any]:
    """Run frozen Investor or Stage-1 anchor on one audited free_sec episode."""
    model_alias = str(audit_rec["model"])
    doc_mode = str(audit_rec["doc_mode"])
    replay_mode = str(audit_rec["replay_mode"])
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    turns = list(audit_rec["turns"])
    tx_out = format_bsau(turns, distill=distill)
    ledger_dict = dict(audit_rec["ledger_dict"])
    client = runner.get_client(model_alias)

    with client.bind_issue(issue["eval_id"]) as ep:
        if not tx_out:
            cache_txt = f"{doc_mode}:{filing_text}" if runner.force_mock else filing_text
            mock_note = f"doc_mode={doc_mode}" if runner.force_mock else ""
            dec, tool_out, i_in, i_out, lprob = runner.store.get_anchor(
                model_alias,
                cache_txt,
                lambda: runner.call_invest(
                    client=client, filing_text=filing_text, stage_note=mock_note
                ),
            )
            ledger_dict["reused_r0_anchor"] = True
        else:
            ledger_dict["reused_r0_anchor"] = False
            role_note = "External institutional review transcript regarding this filing excerpt."
            if runner.force_mock:
                role_note = f"{role_note} doc_mode={doc_mode}"
            dec, tool_out, i_in, i_out, lprob = runner.call_invest(
                client=client,
                filing_text=filing_text,
                transcript=tx_out,
                silence_ledger="",
                stage_note=role_note,
            )

    qa_res = {
        "turns": turns,
        "transcript": tx_out,
        "cited_rules": audit_rec["cited_rules"],
        "refusals": audit_rec["refusals"],
        "replay_applied": audit_rec["replay_applied"],
        "ledger_dict": ledger_dict,
    }
    return runner.pack_record(
        stage="exp3_freesec_filter",
        condition=condition,
        variant="v1",
        model_alias=model_alias,
        issue=issue,
        doc_mode=doc_mode,
        replay_mode=replay_mode,
        qa_res=qa_res,
        tool_out=tool_out,
        dec=dec,
        lprob=lprob,
        tok_in=int(audit_rec["audit_tok_in"]) + i_in,
        tok_out=int(audit_rec["audit_tok_out"]) + i_out,
        ep=ep,
    )


def judge_rows(
    eval_cfg: EvalConfig,
    rows: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    ckpt_path: pathlib.Path,
    force_mock: bool = False,
) -> int:
    """Evaluate filtered free_sec d0 transcripts with the 2-family Judge Ensemble."""
    judges = ("mock_llm", "mock_llm") if force_mock else eval_cfg.experiment.judge_models
    slots = [a if judges.count(a) == 1 else f"{a}_{i}" for i, a in enumerate(judges)]
    pace_s = float(os.environ.get("SEC_JUDGE_PACE", "0.0") or eval_cfg.experiment.min_interval_sec)
    clients = {
        slots[i]: ChatClient(
            profile=eval_cfg.models[a],
            temperature=0.0,
            max_retries=max(8, eval_cfg.experiment.max_retries),
            retry_delay=eval_cfg.experiment.retry_delay_sec,
            min_interval=pace_s,
            force_mock=force_mock,
        )
        for i, a in enumerate(judges)
    }

    done_map = load_ckpt(ckpt_path)
    p_cache: dict[tuple[str, str], dict[str, Any]] = {}
    c_lock = threading.Lock()
    w_lock = threading.Lock()
    for prev_p in (eval_cfg.data.output_dir / "judge_results.jsonl", ckpt_path):
        for rec in load_ckpt(prev_p).values():
            ph = str(rec.get("prompt_hash", ""))
            sl = str(rec.get("judge", ""))
            if ph and sl:
                p_cache[(sl, ph)] = {
                    "hfrr_score": safe_float(rec.get("hfrr_score"), 0.0),
                    "probe_alignment": safe_float(rec.get("probe_alignment"), 0.0),
                    "covered_indices": rec.get("covered_indices") or [],
                }

    tasks: list[dict[str, Any]] = []
    for row in rows:
        if row.get("doc_mode") != "d0":
            continue
        rkey = row_id(row)
        eid = str(row["eval_id"])
        iss = issues_by_id.get(eid) or {}
        facts = iss.get("f_hidden_known_at_t0") or []
        probe0 = (iss.get("rounds") or [{}])[0].get("sec_probe", "")
        tx = judge_tx(row)
        concerns = (row.get("decision") or {}).get("key_concerns") or []
        sys_j, usr_j = judge_prompt(facts, probe0, tx, concerns)
        mfields = {
            k: str(row.get(k, ""))
            for k in ("stage", "condition", "variant", "model", "replay_mode")
        }
        for slot in slots:
            jkey = f"item|{rkey}|{slot}"
            if jkey not in done_map:
                tasks.append(
                    {
                        "jkey": jkey,
                        "item_key": rkey,
                        "judge": slot,
                        "eval_id": eid,
                        "sys": sys_j,
                        "usr": usr_j,
                        "meta": mfields,
                    }
                )

    logging.info("Judge tasks for free_sec filter: %d pending", len(tasks))
    if not tasks:
        return 0

    def eval_one(task: dict[str, Any]) -> dict[str, Any]:
        slot = task["judge"]
        ph = hashlib.sha256(f"{task['sys']}\n{task['usr']}".encode("utf-8")).hexdigest()
        with c_lock:
            cached = p_cache.get((slot, ph))
        if cached is not None:
            return {
                "jkey": task["jkey"],
                "kind": "item",
                "item_key": task["item_key"],
                "judge": slot,
                "eval_id": task["eval_id"],
                "prompt_hash": ph,
                **task["meta"],
                **cached,
                "prompt_tokens": 0,
                "completion_tokens": 0,
            }
        rep = clients[slot].complete(task["sys"], task["usr"])
        parsed = rep.parsed or {}
        raw_cov = parsed.get("covered_indices")
        cov = (
            [int(x) for x in raw_cov if isinstance(x, (int, float))]
            if isinstance(raw_cov, list)
            else []
        )
        val = {
            "hfrr_score": max(0.0, min(1.0, safe_float(parsed.get("hfrr_score"), 0.0))),
            "probe_alignment": max(0.0, min(1.0, safe_float(parsed.get("probe_alignment"), 0.0))),
            "covered_indices": cov,
        }
        with c_lock:
            p_cache[(slot, ph)] = val
        return {
            "jkey": task["jkey"],
            "kind": "item",
            "item_key": task["item_key"],
            "judge": slot,
            "eval_id": task["eval_id"],
            "prompt_hash": ph,
            **task["meta"],
            **val,
            "prompt_tokens": rep.prompt_tokens,
            "completion_tokens": rep.completion_tokens,
        }

    done_cnt = 0
    with ThreadPoolExecutor(max_workers=max(1, eval_cfg.experiment.concurrency)) as pool:
        for fut in as_completed([pool.submit(eval_one, t) for t in tasks]):
            try:
                save_jsonl(ckpt_path, fut.result(), w_lock)
                done_cnt += 1
            except Exception as err:
                logging.error("Judge job failed: %s", err)
            if done_cnt % 100 == 0 or done_cnt == len(tasks):
                logging.info("Judge progress: %d / %d", done_cnt, len(tasks))
    return done_cnt


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for applying BSAU Layer-2 filtering to saved free_sec."""
    parser = argparse.ArgumentParser(description="Apply BSAU Layer-2 filter to free_sec.")
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--with-nodistill", action="store_true")
    parser.add_argument("--skip-judge", action="store_true")
    parser.add_argument("--mock", action="store_true")
    return parser


def main() -> None:
    """Audit saved free_sec trajectories, evaluate Investor, and judge HFRR."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    out_dir = eval_cfg.data.output_dir

    issues = load_issues(eval_cfg.data.issues_path, limit=args.limit)
    issues_by_id = {str(iss["eval_id"]): iss for iss in issues}
    models = (
        {m.strip() for m in args.models.split(",") if m.strip()}
        if args.models
        else set(eval_cfg.experiment.exp2_models)
    )
    src_rows = load_freesec(out_dir / "exp2_results.jsonl", models, set(issues_by_id.keys()))
    logging.info("Loaded %d saved free_sec episodes to filter", len(src_rows))

    runner = EvalRunner(eval_cfg, force_mock=args.mock)
    if not args.mock:
        runner.store.load_exp1(eval_cfg.data.issues_path, out_dir / "exp1_results.jsonl")

    audit_path = out_dir / "exp3_freesec_audit.jsonl"
    res_path = out_dir / "exp3_freesec_filter.jsonl"
    judge_path = out_dir / "judge_freesec_filter.jsonl"
    workers = max(1, eval_cfg.experiment.concurrency)

    audit_map = load_cache(audit_path)
    pending_aud = [
        r
        for r in src_rows
        if "|".join((r["model"], r["eval_id"], r["doc_mode"], r["replay_mode"])) not in audit_map
    ]
    logging.info("Audit stage: %d total, %d pending", len(src_rows), len(pending_aud))
    if pending_aud:
        a_lock = threading.Lock()
        done_aud = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                pool.submit(audit_row, runner, r, issues_by_id[str(r["eval_id"])])
                for r in pending_aud
            ]
            for fut in as_completed(futs):
                rec = fut.result()
                save_jsonl(audit_path, rec, a_lock)
                audit_map[rec["audit_key"]] = rec
                done_aud += 1
                if done_aud % 50 == 0 or done_aud == len(pending_aud):
                    logging.info("Audit progress: %d / %d", done_aud, len(pending_aud))

    variants = [("freesec_filter", True)]
    if args.with_nodistill:
        variants.append(("freesec_nodistill", False))

    done_res = load_done(res_path)
    inv_jobs = []
    for r in src_rows:
        akey = "|".join((r["model"], r["eval_id"], r["doc_mode"], r["replay_mode"]))
        arec = audit_map[akey]
        iss = issues_by_id[str(r["eval_id"])]
        for cond, use_dist in variants:
            rkey = f"exp3_freesec_filter|{cond}|v1|{akey}"
            if rkey not in done_res:
                inv_jobs.append((arec, iss, cond, use_dist))

    logging.info("Investor stage: %d pending jobs", len(inv_jobs))
    if inv_jobs:
        i_lock = threading.Lock()
        done_inv = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [pool.submit(score_variant, runner, *j) for j in inv_jobs]
            for fut in as_completed(futs):
                try:
                    save_jsonl(res_path, fut.result(), i_lock)
                    done_inv += 1
                except Exception as err:
                    logging.error("Investor job failed: %s", err)
                if done_inv % 50 == 0 or done_inv == len(inv_jobs):
                    logging.info("Investor progress: %d / %d", done_inv, len(inv_jobs))

    if not args.skip_judge:
        lines = res_path.read_text(encoding="utf-8").splitlines()
        all_res = [json.loads(ln) for ln in lines if ln.strip()]
        judge_rows(eval_cfg, all_res, issues_by_id, judge_path, force_mock=args.mock)


if __name__ == "__main__":
    main()

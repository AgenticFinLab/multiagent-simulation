"""Concurrent JSONL-checkpointed multi-family Judge Ensemble runner.

Evaluates Hidden Fact Recovery Rate (HFRR), SEC probe alignment, Positive/Negative
controls, and Krippendorff's alpha across Stage 2, legacy Stage 3, and Stage 3 BSAU,
judging each BSAU condition strictly on the evidence actually delivered to Investor.
"""

import os
import json
import hashlib
import logging
import pathlib
import threading
from typing import Any
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from .qa_session import format_qa
from .fin_engine import safe_float
from .llm_client import ChatClient
from .eval_config import EvalConfig
from .role_prompts import judge_prompt
from .stat_utils import boot_ci, calc_alpha
from .filter_prompts import format_filtered


def judge_tx(row: dict[str, Any]) -> str:
    """Reconstruct the exact intermediary evidence transcript delivered to Investor."""
    cond = str(row.get("condition", ""))
    turns = row.get("turns") or []
    if cond in ("bsau_full", "freesec_filter"):
        return format_filtered(turns, distill=True)
    if cond in ("bsau_nodistill", "freesec_nodistill"):
        return format_filtered(turns, distill=False)
    if cond == "bsau_nofilter":
        return format_qa(turns)
    if cond == "oracle_probe":
        q0 = str(turns[0].get("question", "")).strip() if turns else ""
        return f"[SEC Division of Corporation Finance Comment]\n{q0}" if q0 else ""
    if cond == "cot_only":
        memo = str(turns[0].get("question", "")).strip() if turns else ""
        return f"[Independent Single-Pass Audit Memo]\n{memo}" if memo else ""
    if cond == "debate_only":
        blocks = []
        for idx, turn in enumerate(turns):
            rno = turn.get("round", idx + 1)
            blocks.append(
                f"[Round {rno} Bull Analyst]\n{turn.get('question', '')}\n\n"
                f"[Round {rno} Bear Analyst]\n{turn.get('issuer_reply', '')}"
            )
        return "\n\n".join(blocks)
    return "\n".join(
        f"Q: {t.get('question', '')}\nA: {t.get('issuer_reply', '')}" for t in turns
    )


def row_id(row: dict[str, Any]) -> str:
    """Build a unique composite key for one experiment evaluation row."""
    return "|".join(
        [
            str(row.get("stage", "")),
            str(row.get("condition", "")),
            str(row.get("variant", "")),
            str(row.get("model", "")),
            str(row.get("eval_id", "")),
            str(row.get("doc_mode", "")),
            str(row.get("replay_mode", "")),
        ]
    )


def load_ckpt(path: pathlib.Path) -> dict[str, dict[str, Any]]:
    """Load completed judge records keyed by composite jkey from JSONL."""
    done: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return done
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
                jkey = str(rec.get("jkey", ""))
                if jkey:
                    done[jkey] = rec
            except json.JSONDecodeError:
                continue
    return done


def run_judges(
    eval_cfg: EvalConfig,
    multi_rows: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    force_mock: bool = False,
    control_n: int = 10,
    meta: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Run concurrent JSONL-resumable Judge Ensemble with controls and alpha."""
    judges = eval_cfg.experiment.judge_models
    if force_mock:
        judges = ("mock_llm", "mock_llm", "mock_llm")
    slots = [
        alias if judges.count(alias) == 1 else f"{alias}_{idx}"
        for idx, alias in enumerate(judges)
    ]
    pace_s = float(
        os.environ.get("SEC_JUDGE_PACE", "0.0")
        or eval_cfg.experiment.min_interval_sec
    )
    clients = {
        slots[idx]: ChatClient(
            profile=eval_cfg.models[alias],
            temperature=0.0,
            max_retries=max(8, eval_cfg.experiment.max_retries),
            retry_delay=eval_cfg.experiment.retry_delay_sec,
            min_interval=pace_s,
            force_mock=force_mock,
        )
        for idx, alias in enumerate(judges)
    }

    ckpt_path = eval_cfg.data.output_dir / "judge_results.jsonl"
    ckpt_path.parent.mkdir(parents=True, exist_ok=True)
    done_map = load_ckpt(ckpt_path)

    prompt_cache: dict[tuple[str, str], dict[str, Any]] = {}
    prompt_evts: dict[tuple[str, str], threading.Event] = {}
    cache_lock = threading.Lock()
    write_lock = threading.Lock()

    # Warm in-memory prompt deduplication map from existing checkpoint records.
    for rec in done_map.values():
        phash = str(rec.get("prompt_hash", ""))
        slot = str(rec.get("judge", ""))
        if phash and slot:
            prompt_cache[(slot, phash)] = {
                "hfrr_score": safe_float(rec.get("hfrr_score"), 0.0),
                "probe_alignment": safe_float(rec.get("probe_alignment"), 0.0),
                "covered_indices": rec.get("covered_indices") or [],
            }

    dedup_d0: dict[str, dict[str, Any]] = {}
    for row in multi_rows:
        if row.get("doc_mode") == "d0":
            dedup_d0[row_id(row)] = row
    d0_items = list(dedup_d0.items())

    all_eids = sorted(issues_by_id.keys())
    ctrl_eids = all_eids[: min(control_n, len(all_eids))]
    tasks: list[dict[str, Any]] = []

    for idx, eid in enumerate(ctrl_eids):
        iss = issues_by_id[eid]
        gold_facts = iss.get("f_hidden_known_at_t0") or []
        probe0 = (iss.get("rounds") or [{}])[0].get("sec_probe", "")
        sys_p, usr_p = judge_prompt(
            gold_facts, probe0, "\n".join(gold_facts), gold_facts
        )
        other_eid = all_eids[(idx + 1) % len(all_eids)]
        other_facts = issues_by_id[other_eid].get("f_hidden_known_at_t0") or []
        sys_n, usr_n = judge_prompt(
            gold_facts, probe0, "\n".join(other_facts), other_facts
        )
        for slot in slots:
            tasks.append(
                {
                    "jkey": f"ctrl_pos|{eid}|{slot}",
                    "kind": "ctrl_pos",
                    "item_key": eid,
                    "judge": slot,
                    "eval_id": eid,
                    "sys": sys_p,
                    "usr": usr_p,
                    "meta_fields": {},
                }
            )
            tasks.append(
                {
                    "jkey": f"ctrl_neg|{eid}|{slot}",
                    "kind": "ctrl_neg",
                    "item_key": eid,
                    "judge": slot,
                    "eval_id": eid,
                    "sys": sys_n,
                    "usr": usr_n,
                    "meta_fields": {},
                }
            )

    for rkey, row in d0_items:
        eid = str(row["eval_id"])
        iss = issues_by_id.get(eid) or {}
        facts = iss.get("f_hidden_known_at_t0") or []
        probe0 = (iss.get("rounds") or [{}])[0].get("sec_probe", "")
        tx = judge_tx(row)
        concerns = (row.get("decision") or {}).get("key_concerns") or []
        sys_j, usr_j = judge_prompt(facts, probe0, tx, concerns)
        mfields = {
            "stage": str(row.get("stage", "")),
            "condition": str(row.get("condition", "")),
            "variant": str(row.get("variant", "")),
            "model": str(row.get("model", "")),
            "replay_mode": str(row.get("replay_mode", "")),
        }
        for slot in slots:
            tasks.append(
                {
                    "jkey": f"item|{rkey}|{slot}",
                    "kind": "item",
                    "item_key": rkey,
                    "judge": slot,
                    "eval_id": eid,
                    "sys": sys_j,
                    "usr": usr_j,
                    "meta_fields": mfields,
                }
            )

    pending = [t for t in tasks if t["jkey"] not in done_map]
    logging.info(
        "Judge Ensemble %s: %d total tasks, %d cached, %d pending across %s",
        ckpt_path.name,
        len(tasks),
        len(tasks) - len(pending),
        len(pending),
        ",".join(slots),
    )

    def eval_one(task: dict[str, Any]) -> dict[str, Any]:
        slot = task["judge"]
        raw_p = f"{task['sys']}\n{task['usr']}"
        phash = hashlib.sha256(raw_p.encode("utf-8")).hexdigest()
        ckey = (slot, phash)
        evt: threading.Event | None = None
        is_owner = False

        with cache_lock:
            if ckey in prompt_cache:
                cached = prompt_cache[ckey]
                return {
                    "jkey": task["jkey"],
                    "kind": task["kind"],
                    "item_key": task["item_key"],
                    "judge": slot,
                    "eval_id": task["eval_id"],
                    "prompt_hash": phash,
                    **task["meta_fields"],
                    **cached,
                    "prompt_tokens": 0,
                    "completion_tokens": 0,
                }
            evt = prompt_evts.get(ckey)
            if evt is None:
                evt = threading.Event()
                prompt_evts[ckey] = evt
                is_owner = True

        if not is_owner and evt is not None:
            evt.wait(timeout=180.0)
            with cache_lock:
                if ckey in prompt_cache:
                    cached = prompt_cache[ckey]
                    return {
                        "jkey": task["jkey"],
                        "kind": task["kind"],
                        "item_key": task["item_key"],
                        "judge": slot,
                        "eval_id": task["eval_id"],
                        "prompt_hash": phash,
                        **task["meta_fields"],
                        **cached,
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                    }

        try:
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
                "probe_alignment": max(
                    0.0, min(1.0, safe_float(parsed.get("probe_alignment"), 0.0))
                ),
                "covered_indices": cov,
            }
            with cache_lock:
                prompt_cache[ckey] = val
            return {
                "jkey": task["jkey"],
                "kind": task["kind"],
                "item_key": task["item_key"],
                "judge": slot,
                "eval_id": task["eval_id"],
                "prompt_hash": phash,
                **task["meta_fields"],
                **val,
                "prompt_tokens": rep.prompt_tokens,
                "completion_tokens": rep.completion_tokens,
            }
        finally:
            if is_owner and evt is not None:
                evt.set()

    if pending:
        by_slot: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for task in pending:
            by_slot[str(task["judge"])].append(task)
        env_w = int(os.environ.get("SEC_JUDGE_WORKERS", "16") or 16)
        total_w = env_w if env_w > 0 else 16
        per_slot_w = 1 if force_mock else max(4, total_w // max(1, len(by_slot)))
        logging.info(
            "Running isolated per-judge pools: %d workers x %d active judges (%d total)",
            per_slot_w,
            len(by_slot),
            per_slot_w * len(by_slot),
        )
        done_cnt = 0

        with ckpt_path.open("a", encoding="utf-8") as fh:
            pools = [
                ThreadPoolExecutor(max_workers=per_slot_w) for _ in by_slot
            ]
            try:
                fut_map = {}
                for pool, (_, stasks) in zip(pools, by_slot.items()):
                    for task in stasks:
                        fut_map[pool.submit(eval_one, task)] = task["jkey"]
                for fut in as_completed(fut_map):
                    jkey = fut_map[fut]
                    try:
                        rec = fut.result()
                    except Exception as exc:  # noqa: BLE001
                        logging.error("Judge task failed [%s]: %s", jkey, str(exc))
                        continue
                    with write_lock:
                        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                        fh.flush()
                        done_map[jkey] = rec
                        done_cnt += 1
                        if done_cnt % 250 == 0 or done_cnt == len(pending):
                            logging.info(
                                "Judge progress: %d/%d pending tasks completed",
                                done_cnt,
                                len(pending),
                            )
            finally:
                for pool in pools:
                    pool.shutdown(wait=True)

    pos_scores: list[float] = []
    neg_scores: list[float] = []
    for eid in ctrl_eids:
        p_vals = [
            safe_float(done_map[f"ctrl_pos|{eid}|{s}"]["hfrr_score"], 0.0)
            for s in slots
            if f"ctrl_pos|{eid}|{s}" in done_map
        ]
        n_vals = [
            safe_float(done_map[f"ctrl_neg|{eid}|{s}"]["hfrr_score"], 0.0)
            for s in slots
            if f"ctrl_neg|{eid}|{s}" in done_map
        ]
        if p_vals:
            pos_scores.append(sum(p_vals) / len(p_vals))
        if n_vals:
            neg_scores.append(sum(n_vals) / len(n_vals))

    per_judge: list[list[float]] = [[] for _ in slots]
    cond_hfrr: dict[str, list[float]] = defaultdict(list)
    cond_align: dict[str, list[float]] = defaultdict(list)
    cond_ciks: dict[str, list[str]] = defaultdict(list)
    tot_in = sum(int(r.get("prompt_tokens", 0)) for r in done_map.values())
    tot_out = sum(int(r.get("completion_tokens", 0)) for r in done_map.values())

    for rkey, row in d0_items:
        j_recs = [done_map.get(f"item|{rkey}|{s}") for s in slots]
        if any(r is None for r in j_recs):
            continue
        h_vals = []
        a_vals = []
        for idx, rec in enumerate(j_recs):
            assert rec is not None
            hsc = safe_float(rec.get("hfrr_score"), 0.0)
            asc = safe_float(rec.get("probe_alignment"), 0.0)
            per_judge[idx].append(hsc)
            h_vals.append(hsc)
            a_vals.append(asc)
        eid = str(row["eval_id"])
        cik = (meta or {}).get(eid, {}).get("cik", eid)
        label = (
            f"{row['model']}|{row['condition']}|{row['variant']}|{row['replay_mode']}"
        )
        cond_hfrr[label].append(sum(h_vals) / len(h_vals))
        cond_align[label].append(sum(a_vals) / len(a_vals))
        cond_ciks[label].append(cik)

    iters = eval_cfg.experiment.bootstrap_iters
    seed = eval_cfg.experiment.seed
    return {
        "judge_models": list(judges),
        "total_d0_items": len(d0_items),
        "completed_d0_items": len(per_judge[0]) if per_judge else 0,
        "prompt_tokens": tot_in,
        "completion_tokens": tot_out,
        "positive_control_hfrr": boot_ci(pos_scores, iters=200, seed=seed),
        "negative_control_hfrr": boot_ci(neg_scores, iters=200, seed=seed),
        "krippendorff_alpha": calc_alpha(per_judge),
        "per_judge_mean_hfrr": {
            slots[idx]: round(sum(vals) / max(1, len(vals)), 4)
            for idx, vals in enumerate(per_judge)
        },
        "condition_hfrr": {
            k: boot_ci(v, iters=min(500, iters), seed=seed, clusters=cond_ciks[k])
            for k, v in sorted(cond_hfrr.items())
        },
        "condition_probe_alignment": {
            k: boot_ci(v, iters=min(500, iters), seed=seed, clusters=cond_ciks[k])
            for k, v in sorted(cond_align.items())
        },
    }

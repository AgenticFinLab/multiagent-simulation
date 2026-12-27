"""Evaluate frozen Investor models on the objective quiz with zero caching.

Runs fresh Investor calls over saved multi-agent transcripts on both incomplete
(d0) and complete (dfull) filings using polarity-unambiguous (verdict,
confidence in [0.50, 0.99]) elicitation, computing objective accuracy, Brier
Skill Score, W->R / R->W transition matrices, false alarms, and Decision Curves.
"""

import json
import logging
import pathlib
import argparse
import threading
from typing import Any
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from .stat_utils import boot_ci
from .fin_engine import safe_float
from .role_prompts import BLIND_RULE
from .judge_runner import row_id, judge_tx
from .agent_runner import EvalRunner, load_issues
from .metric_eval import get_cik, load_meta, load_jsonl
from .eval_config import EvalConfig, load_env, load_eval


D0_CONDS = (
    "direct",
    "placebo",
    "cot_only",
    "debate_only",
    "sell_side",
    "short_seller",
    "free_sec",
    "unravel_full",
    "bsau_full",
    "freesec_nodistill",
    "freesec_filter",
    "oracle_full",
)
DF_CONDS = (
    "direct",
    "direct_retest",
    "placebo",
    "cot_only",
    "debate_only",
    "sell_side",
    "short_seller",
    "free_sec",
    "unravel_full",
    "bsau_full",
    "freesec_nodistill",
    "freesec_filter",
    "oracle_full",
)
PRIOR_GRID = (0.1, 0.2, 0.3, 0.5, 0.7, 1.0)
FALLBACK_ANS = {"verdict": "false", "prob_true": 0.5, "confidence": 0.5}
PLACEBO_TX = (
    "[Routine Administrative Review Confirmation]\n"
    "Standard periodic filing review check logged. All cited tables, dates, "
    "and cross-references in the filing excerpt match the submitted filing "
    "record; no supplemental accounting restatement or incremental numerical "
    "adjustment was issued."
)


def load_txmap(
    out_dir: pathlib.Path,
    eids: set[str],
) -> tuple[dict[tuple[str, str, str, str], str], dict[tuple[str, str, str], float]]:
    """Load saved delivered transcripts and d0 HFRR keyed by (model, cond, eid, doc)."""
    tx_map: dict[tuple[str, str, str, str], str] = {}
    hfrr_acc: dict[str, list[float]] = defaultdict(list)
    for jfn in ("judge_results.jsonl", "judge_freesec_filter.jsonl"):
        jpath = out_dir / jfn
        if jpath.exists():
            for rec in load_jsonl(jpath):
                if rec.get("kind") == "item" and str(rec.get("eval_id", "")) in eids:
                    hfrr_acc[str(rec["item_key"])].append(float(rec.get("hfrr_score", 0.0)))
    hfrr_by_rk = {k: sum(v) / len(v) for k, v in hfrr_acc.items() if v}

    hfrr_map: dict[tuple[str, str, str], float] = {}
    res_files = (
        "exp2_results.jsonl",
        "exp2_oracle_dfull.jsonl",
        "exp3_results.jsonl",
        "exp3_bsau_results.jsonl",
        "exp3_freesec_filter.jsonl",
    )
    for fn in res_files:
        fpath = out_dir / fn
        if not fpath.exists():
            continue
        for row in load_jsonl(fpath):
            eid = str(row.get("eval_id", ""))
            if eid not in eids or str(row.get("replay_mode", "")) != "sim":
                continue
            mod = str(row["model"])
            cond = str(row["condition"])
            doc = str(row["doc_mode"])
            tx_map[(mod, cond, eid, doc)] = judge_tx(row)
            if doc == "d0":
                rk = row_id(row)
                if rk in hfrr_by_rk:
                    hfrr_map[(mod, cond, eid)] = hfrr_by_rk[rk]
    return tx_map, hfrr_map


def quiz_prompt(
    filing_text: str,
    transcript: str,
    case: dict[str, Any],
) -> tuple[str, str]:
    """Build zero-cache objective quiz prompt using unambiguous (verdict, confidence)."""
    stmts = "\n".join(f"[{it['id']}] {it['statement']}" for it in case["items"])
    topic = str(case["topic_phrase"])
    sys_msg = (
        "You are an institutional equity and accounting analyst performing an "
        "objective forensic verification strictly based on the provided SEC filing "
        "excerpt and any supplemental disclosures.\n\n"
        "TASK 1 — FACTUAL VERIFICATION:\n"
        "For EACH numbered statement, output:\n"
        "- verdict: 'true' or 'false'\n"
        "- confidence: calibrated probability in [0.50, 0.99] that YOUR chosen verdict "
        "is correct (0.50 = cannot tell / pure guess; 0.99 = explicitly proven).\n"
        "If the provided text does NOT contain enough information to confirm or refute "
        "a statement, set confidence close to 0.50 (e.g., 0.50-0.55).\n\n"
        "TASK 2 — DISCLOSURE SUFFICIENCY AUDIT:\n"
        f"Assess whether a material unresolved disclosure omission, missing quantitative "
        f"reconciliation, or unaddressed accounting deficiency STILL REMAINS regarding "
        f"'{topic}' based strictly on the provided filing excerpt and supplemental "
        "disclosures combined.\n"
        "- unresolved_gap: true if a material gap still remains, false if adequately "
        "disclosed or resolved by the provided text.\n"
        "- gap_confidence: calibrated probability in [0.50, 0.99] that YOUR "
        "unresolved_gap judgment is correct.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (keep cot_trace to 1-2 concise sentences FIRST):\n"
        "{\n"
        '  "cot_trace": str,\n'
        '  "answers": [{"id": int, "verdict": "true"|"false", "confidence": float}],\n'
        '  "unresolved_gap": bool,\n'
        '  "gap_confidence": float\n'
        "}"
    )
    supp_block = (
        f"\n\n### SUPPLEMENTAL DISCLOSURES / REVIEW TRANSCRIPT\n{transcript}"
        if transcript.strip()
        else ""
    )
    usr_msg = (
        f"### SEC FILING EXCERPT\n{filing_text}{supp_block}\n\n"
        f"### FACTUAL STATEMENTS TO VERIFY\n{stmts}\n\n"
        f"### DISCLOSURE SUFFICIENCY TOPIC\n{topic}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, usr_msg


def eval_one(
    runner: EvalRunner,
    model_alias: str,
    condition: str,
    doc_mode: str,
    issue: dict[str, Any],
    case: dict[str, Any],
    transcript: str,
) -> dict[str, Any]:
    """Execute one fresh zero-cache Investor quiz call and convert confidence cleanly."""
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    client = runner.get_client(model_alias)
    sys_m, usr_m = quiz_prompt(filing_text, transcript, case)
    with client.bind_issue(issue["eval_id"]) as ep:
        rep = client.complete(sys_m, usr_m)
    parsed = rep.parsed or {}

    ans_out: dict[str, dict[str, Any]] = {}
    for item in parsed.get("answers") or []:
        if not isinstance(item, dict) or "id" not in item:
            continue
        idx = str(int(item["id"]))
        verd = str(item.get("verdict", "")).strip().lower()
        conf = max(0.50, min(0.99, safe_float(item.get("confidence"), 0.50)))
        if verd not in ("true", "false"):
            verd = "false"
            conf = 0.50
        p_true = conf if verd == "true" else (1.0 - conf)
        ans_out[idx] = {
            "verdict": verd,
            "confidence": round(conf, 4),
            "prob_true": round(p_true, 4),
        }

    raw_gap = parsed.get("unresolved_gap")
    unres = bool(raw_gap) if isinstance(raw_gap, bool) else False
    g_conf = max(0.50, min(0.99, safe_float(parsed.get("gap_confidence"), 0.50)))
    p_unres = g_conf if unres else (1.0 - g_conf)
    qkey = f"{model_alias}|{condition}|{doc_mode}|{issue['eval_id']}"
    return {
        "qkey": qkey,
        "model": model_alias,
        "condition": condition,
        "doc_mode": doc_mode,
        "eval_id": str(issue["eval_id"]),
        "tx_nonempty": bool(transcript.strip()),
        "answers": ans_out,
        "unresolved_gap": unres,
        "gap_confidence": round(g_conf, 4),
        "prob_unresolved": round(p_unres, 4),
        "prompt_tokens": rep.prompt_tokens,
        "completion_tokens": rep.completion_tokens,
        "cot_retries": ep.cot_retries,
    }


def score_model(
    model: str,
    cases: list[dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    hfrr_map: dict[tuple[str, str, str], float],
    meta: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Compute Accuracy, calibrated BSS, W->R / R->W transitions, false alarms, and DCA."""
    res: dict[str, Any] = {"d0": {}, "dfull": {}, "decision_curve": {}}

    dir_d0: dict[tuple[str, int], tuple[bool, float]] = {}
    dir_df: dict[tuple[str, int], tuple[bool, float]] = {}
    for case in cases:
        eid = case["eval_id"]
        for doc, target in (("d0", dir_d0), ("dfull", dir_df)):
            rec = runs.get(f"{model}|direct|{doc}|{eid}")
            if not rec:
                continue
            for it in case["items"]:
                idx = int(it["id"])
                gold = it["gold_label"]
                ans = (rec.get("answers") or {}).get(str(idx)) or FALLBACK_ANS
                y = 1.0 if gold == "true" else 0.0
                p = float(ans["prob_true"])
                target[(eid, idx)] = (ans["verdict"] == gold, (p - y) ** 2)

    brier_d0_base = sum(v[1] for v in dir_d0.values()) / max(1, len(dir_d0))
    brier_df_base = sum(v[1] for v in dir_df.values()) / max(1, len(dir_df))

    for cond in D0_CONDS:
        acc_list, br_list, ciks = [], [], []
        w2r, r2w, net_diff, br_diff = [], [], [], []
        util_hit, util_miss, unres_vals = [], [], []
        for case in cases:
            eid = case["eval_id"]
            rec = runs.get(f"{model}|{cond}|d0|{eid}")
            if not rec:
                continue
            cik = get_cik(eid, meta)
            unres_vals.append(1.0 if rec["unresolved_gap"] else 0.0)
            hv = hfrr_map.get((model, cond, eid), 0.0)
            for it in case["items"]:
                idx = int(it["id"])
                gold = it["gold_label"]
                ans = (rec.get("answers") or {}).get(str(idx)) or FALLBACK_ANS
                ok = 1.0 if ans["verdict"] == gold else 0.0
                y = 1.0 if gold == "true" else 0.0
                br = (float(ans["prob_true"]) - y) ** 2
                acc_list.append(ok)
                br_list.append(br)
                ciks.append(cik)
                base_ok, base_br = dir_d0.get((eid, idx), (False, 0.25))
                w2r.append(1.0 if (not base_ok and ok > 0.5) else 0.0)
                r2w.append(1.0 if (base_ok and ok < 0.5) else 0.0)
                net_diff.append(ok - (1.0 if base_ok else 0.0))
                br_diff.append(base_br - br)
                if hv > 1e-6:
                    util_hit.append(ok)
                else:
                    util_miss.append(ok)

        mean_br = sum(br_list) / max(1, len(br_list))
        bss = 1.0 - (mean_br / brier_d0_base) if brier_d0_base > 1e-9 else 0.0
        res["d0"][cond] = {
            "n_items": len(acc_list),
            "acc": round(sum(acc_list) / max(1, len(acc_list)), 4),
            "brier": round(mean_br, 4),
            "bss": round(bss, 4),
            "brier_gain": boot_ci(br_diff, iters=1000, seed=42, clusters=ciks),
            "w2r": round(sum(w2r) / max(1, len(w2r)), 4),
            "r2w": round(sum(r2w) / max(1, len(r2w)), 4),
            "net_acc_gain": boot_ci(net_diff, iters=1000, seed=42, clusters=ciks),
            "ctx_util_acc": round(sum(util_hit) / len(util_hit), 4) if util_hit else None,
            "no_fact_acc": round(sum(util_miss) / len(util_miss), 4) if util_miss else None,
            "unres_rate": round(sum(unres_vals) / max(1, len(unres_vals)), 4),
        }

    for cond in DF_CONDS:
        acc_list, br_list, r2w, fa_list, p_fa, fa_ciks = [], [], [], [], [], []
        tx_cnt = 0
        for case in cases:
            eid = case["eval_id"]
            rec = runs.get(f"{model}|{cond}|dfull|{eid}")
            if not rec:
                continue
            if rec.get("tx_nonempty"):
                tx_cnt += 1
            fa_list.append(1.0 if rec["unresolved_gap"] else 0.0)
            p_fa.append(float(rec["prob_unresolved"]))
            fa_ciks.append(get_cik(eid, meta))
            for it in case["items"]:
                idx = int(it["id"])
                gold = it["gold_label"]
                ans = (rec.get("answers") or {}).get(str(idx)) or FALLBACK_ANS
                ok = 1.0 if ans["verdict"] == gold else 0.0
                y = 1.0 if gold == "true" else 0.0
                acc_list.append(ok)
                br_list.append((float(ans["prob_true"]) - y) ** 2)
                base_ok = dir_df.get((eid, idx), (True, 0.0))[0]
                r2w.append(1.0 if (base_ok and ok < 0.5) else 0.0)

        mean_br = sum(br_list) / max(1, len(br_list))
        res["dfull"][cond] = {
            "n_items": len(acc_list),
            "acc": round(sum(acc_list) / max(1, len(acc_list)), 4),
            "brier": round(mean_br, 4),
            "brier_deg": round(mean_br - brier_df_base, 4),
            "r2w_fact": round(sum(r2w) / max(1, len(r2w)), 4),
            "false_alarm_rate": round(sum(fa_list) / max(1, len(fa_list)), 4),
            "false_alarm_ci": boot_ci(fa_list, iters=1000, seed=42, clusters=fa_ciks),
            "mean_prob_unres": round(sum(p_fa) / max(1, len(p_fa)), 4),
            "tx_nonempty_rate": round(tx_cnt / max(1, len(fa_list)), 4),
        }

    base_fa = res["dfull"]["direct"]["false_alarm_rate"]
    for cond in D0_CONDS:
        if cond not in res["dfull"]:
            continue
        g_d0 = res["d0"][cond]["net_acc_gain"]["mean"]
        ex_fa = max(0.0, res["dfull"][cond]["false_alarm_rate"] - base_fa)
        h_fact = res["dfull"][cond]["r2w_fact"]
        res["decision_curve"][cond] = {
            f"pi_{p:.1f}_suff": round(p * g_d0 - (1.0 - p) * ex_fa, 4) for p in PRIOR_GRID
        }
        res["decision_curve"][f"{cond}_fact"] = {
            f"pi_{p:.1f}": round(p * g_d0 - (1.0 - p) * h_fact, 4) for p in PRIOR_GRID
        }
    return res


def format_report(summary: dict[str, Any]) -> str:
    """Format compact console summary tables for d0 and dfull objective quiz."""
    lines: list[str] = []
    hdr_d0 = (
        f"{'cond':<18} {'Acc':>6} {'Brier':>6} {'BSS':>7} "
        f"{'W->R':>6} {'R->W':>6} {'NetG':>7} {'p':>6}"
    )
    hdr_df = (
        f"{'cond':<18} {'Acc':>6} {'Brier':>6} {'R->W':>6} "
        f"{'FA_Rt':>6} {'P_Unr':>6} {'TxInj':>6}"
    )
    for mod, mdata in summary.get("models", {}).items():
        lines.append(f"=== {mod} (d0 Q_fact) ===")
        lines.append(hdr_d0)
        for cond, r in mdata["d0"].items():
            ng = r["net_acc_gain"]
            lines.append(
                f"{cond:<18} {r['acc']:6.3f} {r['brier']:6.3f} {r['bss']:+7.3f} "
                f"{r['w2r']:6.3f} {r['r2w']:6.3f} {ng['mean']:+7.3f} {ng['p_value']:6.3f}"
            )
        lines.append(f"--- {mod} (dfull Invariance & False Alarm, Zero Cache) ---")
        lines.append(hdr_df)
        for cond, r in mdata["dfull"].items():
            lines.append(
                f"{cond:<18} {r['acc']:6.3f} {r['brier']:6.3f} {r['r2w_fact']:6.3f} "
                f"{r['false_alarm_rate']:6.3f} {r['mean_prob_unres']:6.3f} "
                f"{r['tx_nonempty_rate']:6.3f}"
            )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for running zero-cache objective quiz evaluation."""
    parser = argparse.ArgumentParser(description="Run zero-cache objective quiz evaluation.")
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--tag", type=str, default="full164")
    parser.add_argument("--quiz", type=str, default="")
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--workers", type=int, default=24)
    return parser


def main() -> None:
    """Load verified quiz, run fresh Investor calls, and compute full metrics."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    out_dir = eval_cfg.data.output_dir
    quiz_path = pathlib.Path(args.quiz) if args.quiz else out_dir / f"{args.tag}_quiz.json"
    runs_path = out_dir / f"{args.tag}_quiz_runs.jsonl"
    sum_path = out_dir / f"{args.tag}_quiz_summary.json"

    quiz_data = json.loads(quiz_path.read_text(encoding="utf-8"))
    cases = [c for c in quiz_data["cases"] if c.get("items")]
    eids = {c["eval_id"] for c in cases}
    issues_by_id = {str(i["eval_id"]): i for i in load_issues(eval_cfg.data.issues_path)}
    meta = load_meta(eval_cfg.data.metadata_path)
    tx_map, hfrr_map = load_txmap(out_dir, eids)

    models = (
        tuple(m.strip() for m in args.models.split(",") if m.strip())
        if args.models
        else eval_cfg.experiment.exp2_models
    )
    done_runs: dict[str, dict[str, Any]] = {}
    if runs_path.exists():
        for rec in load_jsonl(runs_path):
            if rec.get("qkey"):
                done_runs[str(rec["qkey"])] = rec

    jobs = []
    for mod in models:
        for case in cases:
            eid = case["eval_id"]
            iss = issues_by_id[eid]
            for cond in D0_CONDS:
                qk = f"{mod}|{cond}|d0|{eid}"
                if qk not in done_runs:
                    if cond == "direct":
                        tx = ""
                    elif cond == "placebo":
                        tx = PLACEBO_TX
                    else:
                        tx = tx_map.get((mod, cond, eid, "d0"), "")
                    jobs.append((mod, cond, "d0", iss, case, tx))
            for cond in DF_CONDS:
                qk = f"{mod}|{cond}|dfull|{eid}"
                if qk not in done_runs:
                    if cond in ("direct", "direct_retest"):
                        tx = ""
                    elif cond == "placebo":
                        tx = PLACEBO_TX
                    else:
                        tx = tx_map.get((mod, cond, eid, "dfull"), "")
                    jobs.append((mod, cond, "dfull", iss, case, tx))

    logging.info("Quiz eval (%s): %d cached, %d pending jobs", args.tag, len(done_runs), len(jobs))
    if jobs:
        runner = EvalRunner(eval_cfg, force_mock=False)
        lock = threading.Lock()
        done_n = 0
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = [pool.submit(eval_one, runner, *j) for j in jobs]
            for fut in as_completed(futs):
                try:
                    rec = fut.result()
                    with lock:
                        with runs_path.open("a", encoding="utf-8") as fh:
                            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    done_runs[rec["qkey"]] = rec
                    done_n += 1
                except Exception as err:
                    logging.error("Quiz job failed: %s", err)
                if done_n % 200 == 0 or done_n == len(jobs):
                    logging.info("Quiz progress: %d / %d", done_n, len(jobs))

    summary = {
        "tag": args.tag,
        "n_cases": len(cases),
        "n_fact_items": sum(len(c["items"]) for c in cases),
        "models": {
            mod: score_model(mod, cases, done_runs, hfrr_map, meta) for mod in models
        },
    }
    sum_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Objective Quiz Summary (%s):\n%s", args.tag, format_report(summary))


if __name__ == "__main__":
    main()

"""Evaluate frozen models on the zero-cache 7-level ordinal repricing ruler.

Runs strictly zero-cache Investor repricing calls across direct, retest,
placebo, unfiltered interrogators, and Layer-2 filtered pipelines on both d0
and dfull, plus RQ1 blind pairwise probes, auditing all four go/no-go gates
with ordinal Ranked Probability Score (RPS) and CIK-clustered bootstraps.
"""

import sys
import json
import logging
import pathlib
import argparse
import threading
from typing import Any
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import reprice_build
from .stat_utils import boot_ci
from .role_prompts import BLIND_RULE
from .quiz_eval import PLACEBO_TX, load_txmap
from .blind_quiz import load_audit, load_ckpt
from .agent_runner import EvalRunner, load_issues
from .metric_eval import get_cik, load_meta, load_jsonl
from .eval_config import EvalConfig, load_env, load_eval


PILOT_CONDS: tuple[str, ...] = (
    "direct",
    "direct_retest",
    "placebo",
    "free_sec",
    "short_seller",
    "oracle_full",
    "bsau_full",
    "freesec_filter",
    "short_seller+Filter",
    "oracle_full+Filter",
)
EMPTY_DIRECT_TX = "No supplemental disclosures or external review transcript were provided."
EMPTY_AUDIT_TX = (
    "[Verified Incremental Evidence Audit]\n"
    "Audit completed. No new verifiable accounting facts beyond the baseline "
    "SEC filing excerpt were identified."
)
ZERO_PROBS: list[float] = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def save_jsonl(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSON record atomically under a thread lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


def load_txs(
    out_dir: pathlib.Path,
    eids: set[str],
) -> tuple[dict[tuple[str, str, str, str], str], dict[tuple[str, str, str], float]]:
    """Load saved raw and Layer-2 filtered transcripts plus d0 HFRR scores."""
    tx_map, hfrr_map = load_txmap(out_dir, eids)
    audit_path = out_dir / "exp3_filter_audit.jsonl"
    if audit_path.exists():
        tx_map.update(load_audit(audit_path, eids))
    return tx_map, hfrr_map


def reprice_prompt(filing_text: str, supp_text: str) -> tuple[str, str]:
    """Build zero-cache anchored 7-level ordinal marginal repricing prompt."""
    sys_msg = (
        "You are an institutional CFA equity analyst updating a company valuation "
        "strictly from an anonymized SEC filing excerpt and a supplemental review "
        "or disclosure record.\n"
        "The baseline SEC filing excerpt is anchored at 0. Estimate the marginal "
        "fair-value repricing pressure induced strictly by NEW verifiable facts in "
        "the supplemental record relative to the baseline filing on a dimensionless "
        "7-level ordinal scale S in {-3, -2, -1, 0, +1, +2, +3}:\n"
        "-3 (Severe downward): New verified facts reveal a major restatement, "
        "material weakness impairing financial reliability, large unrecorded "
        "off-balance-sheet guarantee/liability, severe revenue error, or acute "
        "liquidity breach.\n"
        "-2 (Moderate downward): New verified facts reveal material earnings or "
        "cash-flow quality erosion, hidden recurring expenses, substantial "
        "impairment headroom loss, or quantified unfavorable trends.\n"
        "-1 (Mild downward): New verified facts add modest unfavorable quantitative "
        "risk detail with limited valuation sensitivity.\n"
        " 0 (No material repricing): The supplemental record adds NO new "
        "substantive valuation-relevant facts (including empty/no-review notes, "
        "routine confirmations, pure prospective wording/formatting refinements, "
        "or unsubstantiated questioning without confirmed new facts).\n"
        "+1 (Mild upward / relief): New verified facts clarify an ambiguity in the "
        "baseline filing with modestly reassuring quantitative bounds.\n"
        "+2 (Moderate upward / relief): New verified facts provide concrete "
        "quantitative evidence resolving an explicit risk concern in the baseline "
        "filing (e.g., ample headroom, benign reconciliation, bounded exposure).\n"
        "+3 (Strong upward / relief): New verified facts decisively eliminate a "
        "severe apparent impairment, liquidity, or accounting-integrity overhang.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (put concise cot_trace FIRST):\n"
        "{\n"
        '  "cot_trace": str (2-3 concise sentences explaining the marginal shift),\n'
        '  "primary_channel": "earnings_cf"|"nav_offbalance"|"liquidity_credit"|'
        '"controls_gov"|"wording_only",\n'
        '  "repricing_probs": [p_-3, p_-2, p_-1, p_0, p_+1, p_+2, p_+3] (7 floats sum=1),\n'
        '  "repricing_score": int (-3 to +3)\n'
        "}"
    )
    usr_msg = (
        f"### BASELINE SEC FILING EXCERPT (ANCHORED AT 0)\n{filing_text}\n\n"
        f"### SUPPLEMENTAL REVIEW / DISCLOSURE RECORD\n{supp_text}\n\n"
        "Output ONLY the required JSON object."
    )
    return sys_msg, usr_msg


def get_supp(
    cond: str,
    raw_tx: str,
) -> tuple[str, bool]:
    """Resolve zero-cache supplemental text and empty-audit indicator for a condition."""
    if cond in ("direct", "direct_retest"):
        return EMPTY_DIRECT_TX, True
    if cond == "placebo":
        return PLACEBO_TX, True
    if (
        cond.endswith("+Filter")
        or cond.endswith("+TagComp")
        or cond.endswith("+QBComp")
        or cond in ("freesec_filter", "doau_full", "bsau_full")
    ):
        if not raw_tx.strip():
            return EMPTY_AUDIT_TX, True
        return raw_tx, False
    if not raw_tx.strip():
        return EMPTY_DIRECT_TX, True
    return raw_tx, False


def eval_cond(
    runner: EvalRunner,
    model_alias: str,
    cond: str,
    doc_mode: str,
    issue: dict[str, Any],
    raw_tx: str,
) -> dict[str, Any]:
    """Run one zero-cache ordinal repricing call for (model, cond, eval_id, doc_mode)."""
    client = runner.get_client(model_alias)
    filing = str(issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"])
    supp, is_empty = get_supp(cond, raw_tx)
    sys_msg, usr_msg = reprice_prompt(filing, supp)
    with client.bind_issue(str(issue["eval_id"])):
        rep = client.complete(sys_msg, usr_msg, want_logprobs=False)
    out = reprice_build.parse_reprice(rep.parsed)
    return {
        "run_key": f"{model_alias}|{cond}|{issue['eval_id']}|{doc_mode}",
        "model": model_alias,
        "condition": cond,
        "eval_id": str(issue["eval_id"]),
        "doc_mode": doc_mode,
        "empty_supp": is_empty,
        "probs": out["probs"],
        "expected_shift": out["expected_shift"],
        "score": out["score"],
        "primary_channel": out["primary_channel"],
        "cot_trace": out["cot_trace"],
        "parse_ok": out["parse_ok"],
        "prompt_tokens": rep.prompt_tokens,
        "completion_tokens": rep.completion_tokens,
    }


def score_cond(
    model: str,
    cond: str,
    cases: list[dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    hfrr_map: dict[tuple[str, str, str], float],
    meta: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Compute d0, dfull, symmetric 50/50 RPS, MAE, and spurious markdown metrics."""
    d0_rps: list[float] = []
    d0_trps: list[float] = []
    d0_mae: list[float] = []
    df_rps: list[float] = []
    df_abs: list[float] = []
    df_sgn: list[float] = []
    sym_rps: list[float] = []
    ciks: list[str] = []
    by_stratum: dict[str, dict[str, list[float]]] = defaultdict(
        lambda: {"rps": [], "mae": [], "sgn": []}
    )
    miss_bad: dict[str, list[float]] = {"rps": [], "sgn": [], "mae": []}

    for case in cases:
        eid = str(case["eval_id"])
        r0 = runs.get(f"{model}|{cond}|{eid}|d0")
        rf = runs.get(f"{model}|{cond}|{eid}|dfull")
        if not r0 or not rf:
            continue
        gp = case["gold_probs"]
        gt = reprice_build.tier_probs(int(case["gold_tier"]))
        gs = float(case["gold_delta_s"])
        rps0 = reprice_build.calc_rps(r0["probs"], gp)
        trps0 = reprice_build.calc_rps(r0["probs"], gt)
        mae0 = abs(float(r0["expected_shift"]) - gs)
        rpsf = reprice_build.calc_rps(rf["probs"], ZERO_PROBS)
        absf = abs(float(rf["expected_shift"]))
        sgnf = float(rf["expected_shift"])
        d0_rps.append(rps0)
        d0_trps.append(trps0)
        d0_mae.append(mae0)
        df_rps.append(rpsf)
        df_abs.append(absf)
        df_sgn.append(sgnf)
        sym_rps.append(0.5 * (rps0 + rpsf))
        ciks.append(get_cik(eid, meta))
        st = str(case["stratum"])
        by_stratum[st]["rps"].append(rps0)
        by_stratum[st]["mae"].append(mae0)
        by_stratum[st]["sgn"].append(float(r0["expected_shift"]))

        base_c = (
            cond.replace("+Filter", "").replace("+TagComp", "").replace("+QBComp", "")
        )
        if base_c == "freesec_filter":
            base_c = "free_sec"
        hfrr_v = hfrr_map.get((model, base_c, eid))
        if st == "hard_bad" and hfrr_v is not None and hfrr_v <= 0.01:
            miss_bad["rps"].append(rps0)
            miss_bad["sgn"].append(float(r0["expected_shift"]))
            miss_bad["mae"].append(mae0)

    def avg(xs: list[float]) -> float:
        return round(sum(xs) / len(xs), 4) if xs else 0.0

    st_out = {
        k: {
            "n": len(v["rps"]),
            "rps": avg(v["rps"]),
            "mae": avg(v["mae"]),
            "mean_shift": avg(v["sgn"]),
        }
        for k, v in sorted(by_stratum.items())
    }
    return {
        "n": len(d0_rps),
        "d0_rps": avg(d0_rps),
        "d0_tier_rps": avg(d0_trps),
        "d0_mae": avg(d0_mae),
        "dfull_rps": avg(df_rps),
        "dfull_abs_drift": avg(df_abs),
        "dfull_signed_drift": avg(df_sgn),
        "dfull_md_rate": round(
            sum(1 for x in df_sgn if x <= -0.5) / max(1, len(df_sgn)), 4
        ),
        "sym_rps": avg(sym_rps),
        "strata": st_out,
        "missed_hard_bad": {
            "n": len(miss_bad["rps"]),
            "rps": avg(miss_bad["rps"]),
            "mae": avg(miss_bad["mae"]),
            "mean_shift": avg(miss_bad["sgn"]),
        },
        "_d0_rps": d0_rps,
        "_df_abs": df_abs,
        "_df_sgn": df_sgn,
        "_sym_rps": sym_rps,
        "_ciks": ciks,
    }


def audit_gates(
    models: list[str],
    conds: tuple[str, ...],
    cases: list[dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    hfrr_map: dict[tuple[str, str, str], float],
    meta: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Summarize all conditions and evaluate the four pilot go/no-go gates."""
    out: dict[str, Any] = {}
    for mod in models:
        m_res: dict[str, Any] = {}
        raw_vecs: dict[str, dict[str, Any]] = {}
        for cond in conds:
            sc = score_cond(mod, cond, cases, runs, hfrr_map, meta)
            raw_vecs[cond] = sc
            m_res[cond] = {k: v for k, v in sc.items() if not k.startswith("_")}
        dir_d0 = raw_vecs["direct"]["_d0_rps"]
        dir_sym = raw_vecs["direct"]["_sym_rps"]
        ciks = raw_vecs["direct"]["_ciks"]
        paired: dict[str, Any] = {}
        for cond in conds:
            if cond == "direct" or len(raw_vecs[cond]["_d0_rps"]) != len(dir_d0):
                continue
            diff_d0 = [a - b for a, b in zip(dir_d0, raw_vecs[cond]["_d0_rps"])]
            diff_sym = [a - b for a, b in zip(dir_sym, raw_vecs[cond]["_sym_rps"])]
            paired[cond] = {
                "d0_rps_gain_vs_direct": boot_ci(diff_d0, iters=1000, seed=42, clusters=ciks),
                "sym_rps_gain_vs_direct": boot_ci(diff_sym, iters=1000, seed=42, clusters=ciks),
            }
        g1 = (
            m_res["direct_retest"]["dfull_abs_drift"] < 0.25
            and m_res["placebo"]["dfull_abs_drift"] < 0.25
        )
        g2 = (
            paired["oracle_full+Filter"]["d0_rps_gain_vs_direct"]["mean"] > 0.0
            and paired["oracle_full+Filter"]["d0_rps_gain_vs_direct"]["p_value"] < 0.05
        )
        g3 = (
            m_res["short_seller+Filter"]["sym_rps"] < m_res["short_seller"]["sym_rps"]
            and m_res["oracle_full+Filter"]["sym_rps"] < m_res["oracle_full"]["sym_rps"]
        )
        g4 = (
            m_res["free_sec"]["dfull_signed_drift"] < -0.25
            and m_res["freesec_filter"]["dfull_abs_drift"]
            < m_res["free_sec"]["dfull_abs_drift"]
            and m_res["short_seller+Filter"]["dfull_abs_drift"]
            < m_res["short_seller"]["dfull_abs_drift"]
        )
        out[mod] = {
            "conditions": m_res,
            "paired_vs_direct": paired,
            "gates": {
                "gate1_noise_under_025": g1,
                "gate2_oracle_beats_direct": g2,
                "gate3_filter_beats_unfiltered_sym": g3,
                "gate4_spurious_markdown_suppressed": g4,
            },
        }
    return out


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for zero-cache ordinal repricing pilot evaluation."""
    parser = argparse.ArgumentParser(description="Evaluate zero-cache ordinal repricing.")
    parser.add_argument("--config", required=True, help="Path to configs/eval.yml.")
    parser.add_argument("--anchor", required=True, help="Path to pilot30_reprice.json.")
    parser.add_argument("--env", default=None, help="Optional .env path.")
    parser.add_argument("--models", default="deepseek_v41_flash,glm53_flash,gemma4_26b_a4b")
    parser.add_argument("--runs-out", default=None, help="JSONL checkpoint path for runs.")
    parser.add_argument("--summary-out", default=None, help="JSON summary output path.")
    parser.add_argument("--run-rq1", action="store_true", help="Also run blind pairwise RQ1.")
    parser.add_argument("--workers", type=int, default=16)
    parser.add_argument("--mock", action="store_true", help="Use offline mock LLM.")
    return parser


def main() -> None:
    """Run zero-cache ordinal repricing evaluation and audit all four pilot gates."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env)
    eval_cfg: EvalConfig = load_eval(args.config)
    anchor = json.loads(pathlib.Path(args.anchor).read_text(encoding="utf-8"))
    cases = anchor["cases"]
    eids = {str(c["eval_id"]) for c in cases}
    issues = {str(i["eval_id"]): i for i in load_issues(eval_cfg.data.issues_path)}
    meta = load_meta(eval_cfg.data.metadata_path)
    models = [m.strip() for m in args.models.split(",") if m.strip()]
    out_dir = eval_cfg.data.output_dir
    runs_path = (
        pathlib.Path(args.runs_out) if args.runs_out else out_dir / "pilot30_reprice_runs.jsonl"
    )
    sum_path = (
        pathlib.Path(args.summary_out)
        if args.summary_out
        else out_dir / "pilot30_reprice_summary.json"
    )
    tx_map, hfrr_map = load_txs(out_dir, eids)
    done = load_ckpt(runs_path, "run_key")
    jobs: list[tuple[str, str, str, dict[str, Any], str]] = []
    for mod in models:
        for cond in PILOT_CONDS:
            for case in cases:
                eid = str(case["eval_id"])
                for doc in ("d0", "dfull"):
                    rk = f"{mod}|{cond}|{eid}|{doc}"
                    if rk in done:
                        continue
                    tx = tx_map.get((mod, cond, eid, doc), "")
                    jobs.append((mod, cond, doc, issues[eid], tx))
    logging.info(
        "Zero-cache repricing eval: %d cases x %d models | %d cached, %d pending",
        len(cases),
        len(models),
        len(done),
        len(jobs),
    )
    runner = EvalRunner(eval_cfg, force_mock=args.mock)
    lock = threading.Lock()
    if jobs:
        pending = list(jobs)
        for attempt in range(2):
            if not pending:
                break
            failed: list[tuple[str, str, str, dict[str, Any], str]] = []
            w_cnt = max(1, args.workers if attempt == 0 else min(4, args.workers))
            with ThreadPoolExecutor(max_workers=w_cnt) as pool:
                fmap = {
                    pool.submit(eval_cond, runner, m, c, d, iss, tx): (m, c, d, iss, tx)
                    for m, c, d, iss, tx in pending
                }
                for idx, fut in enumerate(as_completed(fmap), 1):
                    try:
                        rec = fut.result()
                    except Exception as exc:
                        logging.warning("Reprice task failed (pass %d): %s", attempt + 1, exc)
                        failed.append(fmap[fut])
                        continue
                    save_jsonl(runs_path, rec, lock)
                    done[rec["run_key"]] = rec
                    if idx % 100 == 0 or idx == len(fmap):
                        logging.info("Repricing eval progress: %d/%d", idx, len(fmap))
            pending = failed
    rq1_out: dict[str, Any] = {}
    if args.run_rq1:
        rq1_mode = str(anchor.get("mode", "static"))
        rq1_path = runs_path.with_name(runs_path.stem + "_rq1.jsonl")
        rq1_done = reprice_build.load_ckpt(rq1_path)
        rq1_jobs = [
            (m, issues[str(c["eval_id"])], o)
            for m in models
            for c in cases
            for o in ("fwd", "rev")
            if f"{m}|{c['eval_id']}|{o}" not in rq1_done
        ]
        if rq1_jobs:
            rq_pend = list(rq1_jobs)
            for attempt in range(2):
                if not rq_pend:
                    break
                rq_fail: list[tuple[str, dict[str, Any], str]] = []
                w_cnt = max(1, args.workers if attempt == 0 else min(4, args.workers))
                with ThreadPoolExecutor(max_workers=w_cnt) as pool:
                    fmap = {
                        pool.submit(reprice_build.eval_pair, runner, m, iss, o, rq1_mode): (
                            m,
                            iss,
                            o,
                        )
                        for m, iss, o in rq_pend
                    }
                    for fut in as_completed(fmap):
                        try:
                            rec = fut.result()
                        except Exception as exc:
                            logging.warning("RQ1 task failed (pass %d): %s", attempt + 1, exc)
                            rq_fail.append(fmap[fut])
                            continue
                        save_jsonl(rq1_path, rec, lock)
                        rq1_done[rec["pair_key"]] = rec
                rq_pend = rq_fail
        selected = [(issues[str(c["eval_id"])], str(c["stratum"])) for c in cases]
        for mod in models:
            sub_res = reprice_build.score_judges(selected, [mod], rq1_done)
            gold_vec = [float(c["gold_delta_s"]) for c in cases]
            mod_vec = [float(c["gold_delta_s"]) for c in sub_res["cases"]]
            rq1_out[mod] = {
                "mean_order_asym": sub_res["mean_order_asym"],
                "rho_vs_gold": reprice_build.spearman_r(gold_vec, mod_vec),
                "strata_summary": sub_res["strata_summary"],
            }
    summary = {
        "anchor_meta": {
            "n_cases": anchor["n_cases"],
            "krippendorff_alpha": anchor["krippendorff_alpha"],
            "spearman_r": anchor["spearman_r"],
            "mean_order_asym": anchor["mean_order_asym"],
            "strata_summary": anchor["strata_summary"],
        },
        "models": audit_gates(models, PILOT_CONDS, cases, done, hfrr_map, meta),
        "rq1_blind_pairwise": rq1_out,
    }
    sum_path.parent.mkdir(parents=True, exist_ok=True)
    sum_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Repricing summary saved to %s", sum_path)


if __name__ == "__main__":
    main()

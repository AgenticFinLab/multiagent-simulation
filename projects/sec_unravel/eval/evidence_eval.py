"""Compute Layer-1 evidence precision, recall, F1, and over-trigger metrics.

Evaluates saved multi-agent transcripts across all SEC-Unravel conditions using
literature-standard RAGChecker, SAFE, and Clarify-When-Necessary metrics without
requiring any new interactive Q&A rollouts.
"""

import json
import logging
import pathlib
import argparse
from typing import Any
from collections import defaultdict

from .stat_utils import boot_ci
from .judge_runner import row_id, judge_tx
from .eval_config import EvalConfig, load_eval
from .metric_eval import get_cik, load_meta, load_jsonl


FILTERED_CONDS = frozenset(
    ("bsau_full", "bsau_nodistill", "freesec_filter", "freesec_nodistill")
)
PRIOR_GRID = (0.1, 0.2, 0.3, 0.5, 1.0)


def load_judges(out_dir: pathlib.Path) -> dict[str, float]:
    """Load mean 2-family Judge Ensemble HFRR keyed by composite row_id."""
    buckets: dict[str, list[float]] = defaultdict(list)
    files = [
        out_dir / "judge_results.jsonl",
        out_dir / "judge_freesec_filter.jsonl",
    ]
    for path in files:
        if not path.exists():
            continue
        for rec in load_jsonl(path):
            if rec.get("kind") != "item":
                continue
            ikey = str(rec.get("item_key", ""))
            if ikey:
                buckets[ikey].append(float(rec.get("hfrr_score", 0.0)))
    return {k: sum(v) / len(v) for k, v in buckets.items() if v}


def load_anchors(
    exp1_rows: list[dict[str, Any]],
) -> dict[tuple[str, str, str], tuple[float, str]]:
    """Map (model, eval_id, doc_mode) to Stage-1 (val_haircut_pct, ic_action)."""
    out: dict[tuple[str, str, str], tuple[float, str]] = {}
    for row in exp1_rows:
        dec = row.get("decision") or {}
        val = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
        act = str((dec.get("bl") or {}).get("ic_action", ""))
        key = (str(row["model"]), str(row["eval_id"]), str(row["doc_mode"]))
        out[key] = (val, act)
    return out


def count_turns(row: dict[str, Any], tx: str) -> int:
    """Count delivered evidence blocks or turns injected into the Investor."""
    if not tx.strip():
        return 0
    cond = str(row.get("condition", ""))
    turns = row.get("turns") or []
    if cond in FILTERED_CONDS:
        return sum(1 for t in turns if t.get("has_novel_fact"))
    if cond in ("cot_only", "oracle_probe"):
        return 1
    return len(turns)


def has_amend(row: dict[str, Any], meta: dict[str, dict[str, str]]) -> bool:
    """Check whether an issue belongs to the 64-case formal restatement slice."""
    m_row = meta.get(str(row["eval_id"])) or {}
    if str(m_row.get("has_amendment", "")).lower() == "true":
        return True
    return str(row.get("d_full_source_type", "")) == "10K_10Q_amendment"


def safe_div(num: float, den: float) -> float:
    """Divide safely while returning zero when denominator is non-positive."""
    return num / den if den > 1e-12 else 0.0


def calc_f1(prec: float, rec: float) -> float:
    """Compute harmonic mean F1 from precision and recall values."""
    return safe_div(2.0 * prec * rec, prec + rec)


def score_pair(
    d0_rows: list[dict[str, Any]],
    df_rows: list[dict[str, Any]],
    ev_rows: list[dict[str, Any]],
    hfrr_map: dict[str, float],
    anchors: dict[tuple[str, str, str], tuple[float, str]],
    fact_counts: dict[str, int],
    meta: dict[str, dict[str, str]],
    boot_iters: int,
    seed: int,
) -> dict[str, Any]:
    """Compute Layer-1 evidence precision, recall, F1, and safety for one cell."""
    d0_hfrr: list[float] = []
    d0_ciks: list[str] = []
    amend_hfrr: list[float] = []
    corresp_hfrr: list[float] = []
    d0_inj = 0
    d0_tp_bin = 0
    d0_hfrr_inj_sum = 0.0
    d0_facts_rec = 0.0
    d0_turns = 0
    d0_words = 0
    d0_mae_vals: list[float] = []
    d0_reuse = 0

    for row in d0_rows:
        eid = str(row["eval_id"])
        mod = str(row["model"])
        cik = get_cik(eid, meta)
        tx = judge_tx(row)
        inj = bool(tx.strip())
        h_val = float(hfrr_map.get(row_id(row), 0.0))
        n_facts = int(fact_counts.get(eid, 1))

        d0_hfrr.append(h_val)
        d0_ciks.append(cik)
        if has_amend(row, meta):
            amend_hfrr.append(h_val)
        else:
            corresp_hfrr.append(h_val)
        if inj:
            d0_inj += 1
            d0_hfrr_inj_sum += h_val
            if h_val > 1e-6:
                d0_tp_bin += 1
        d0_facts_rec += h_val * n_facts
        d0_turns += count_turns(row, tx)
        d0_words += len(tx.split()) if inj else 0
        if bool((row.get("ledger") or {}).get("reused_r0_anchor")):
            d0_reuse += 1

        dec = row.get("decision") or {}
        ym = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
        yf = anchors.get((mod, eid, "dfull"), (0.0, ""))[0]
        d0_mae_vals.append(abs(ym - yf))

    df_inj = 0
    df_turns = 0
    df_words = 0
    df_shift_vals: list[float] = []
    df_ge5 = 0
    df_flips = 0
    df_reuse = 0
    has_df = len(df_rows) > 0

    for row in df_rows:
        eid = str(row["eval_id"])
        mod = str(row["model"])
        tx = judge_tx(row)
        inj = bool(tx.strip())
        if inj:
            df_inj += 1
        df_turns += count_turns(row, tx)
        df_words += len(tx.split()) if inj else 0
        if bool((row.get("ledger") or {}).get("reused_r0_anchor")):
            df_reuse += 1

        dec = row.get("decision") or {}
        ym = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
        act_m = str((dec.get("bl") or {}).get("ic_action", ""))
        yf, act_f = anchors.get((mod, eid, "dfull"), (0.0, ""))
        sh = abs(ym - yf)
        df_shift_vals.append(sh)
        if sh >= 5.0:
            df_ge5 += 1
        if act_m and act_f and act_m != act_f:
            df_flips += 1

    ev_hfrr: list[float] = []
    ev_mae_vals: list[float] = []
    for row in ev_rows:
        eid = str(row["eval_id"])
        mod = str(row["model"])
        ev_hfrr.append(float(hfrr_map.get(row_id(row), 0.0)))
        dec = row.get("decision") or {}
        ym = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
        yf = anchors.get((mod, eid, "dfull"), (0.0, ""))[0]
        ev_mae_vals.append(abs(ym - yf))

    n_d0 = len(d0_rows)
    n_df = len(df_rows)
    rec_fact = safe_div(sum(d0_hfrr), n_d0)
    rec_bin = safe_div(d0_tp_bin, n_d0)
    soft_prec_d0 = safe_div(d0_hfrr_inj_sum, d0_inj)
    bin_prec_d0 = safe_div(d0_tp_bin, d0_inj)

    if has_df:
        over_trig = safe_div(df_inj, n_df)
        soft_prec_mix = safe_div(d0_hfrr_inj_sum, d0_inj + df_inj)
        soft_f1_mix = calc_f1(soft_prec_mix, rec_fact)
        bin_prec_mix = safe_div(d0_tp_bin, d0_inj + df_inj)
        bin_f1_mix = calc_f1(bin_prec_mix, rec_bin)
        yield_turn_mix = safe_div(d0_facts_rec, d0_turns + df_turns)
        yield_1kw_mix = safe_div(d0_facts_rec * 1000.0, d0_words + df_words)
        df_abs_shift = safe_div(sum(df_shift_vals), n_df)
        mixed_mae = 0.5 * (safe_div(sum(d0_mae_vals), n_d0) + df_abs_shift)
        net_util = {
            f"pi_{p:.1f}": round(p * rec_fact - (1.0 - p) * over_trig, 4)
            for p in PRIOR_GRID
        }
    else:
        over_trig = None
        soft_prec_mix = None
        soft_f1_mix = None
        bin_prec_mix = None
        bin_f1_mix = None
        yield_turn_mix = None
        yield_1kw_mix = None
        df_abs_shift = None
        mixed_mae = None
        net_util = {}

    hfrr_ci = boot_ci(d0_hfrr, iters=boot_iters, seed=seed, clusters=d0_ciks)
    return {
        "n_d0": n_d0,
        "n_dfull": n_df,
        "n_evasion": len(ev_rows),
        "hfrr_d0": hfrr_ci,
        "hfrr_amend64": round(safe_div(sum(amend_hfrr), len(amend_hfrr)), 4),
        "hfrr_corresp100": round(safe_div(sum(corresp_hfrr), len(corresp_hfrr)), 4),
        "hfrr_evasion58": round(safe_div(sum(ev_hfrr), len(ev_hfrr)), 4) if ev_hfrr else None,
        "d0_inject_rate": round(safe_div(d0_inj, n_d0), 4),
        "dfull_over_trigger": round(over_trig, 4) if over_trig is not None else None,
        "soft_prec_d0": round(soft_prec_d0, 4),
        "soft_prec_mix": round(soft_prec_mix, 4) if soft_prec_mix is not None else None,
        "soft_f1_mix": round(soft_f1_mix, 4) if soft_f1_mix is not None else None,
        "bin_rec_d0": round(rec_bin, 4),
        "bin_prec_d0": round(bin_prec_d0, 4),
        "bin_prec_mix": round(bin_prec_mix, 4) if bin_prec_mix is not None else None,
        "bin_f1_mix": round(bin_f1_mix, 4) if bin_f1_mix is not None else None,
        "d0_mean_turns": round(safe_div(d0_turns, n_d0), 3),
        "dfull_mean_turns": round(safe_div(df_turns, n_df), 3) if has_df else None,
        "d0_mean_words": round(safe_div(d0_words, n_d0), 1),
        "dfull_mean_words": round(safe_div(df_words, n_df), 1) if has_df else None,
        "facts_per_turn_d0": round(safe_div(d0_facts_rec, d0_turns), 4),
        "facts_per_turn_mix": round(yield_turn_mix, 4) if yield_turn_mix is not None else None,
        "facts_per_1kw_mix": round(yield_1kw_mix, 4) if yield_1kw_mix is not None else None,
        "d0_mae_pp": round(safe_div(sum(d0_mae_vals), n_d0), 3),
        "dfull_abs_shift_pp": round(df_abs_shift, 3) if df_abs_shift is not None else None,
        "mixed_mae_pp": round(mixed_mae, 3) if mixed_mae is not None else None,
        "dfull_shift_ge5_rate": round(safe_div(df_ge5, n_df), 4) if has_df else None,
        "dfull_ic_flip_rate": round(safe_div(df_flips, n_df), 4) if has_df else None,
        "evasion_mae_pp": round(safe_div(sum(ev_mae_vals), len(ev_mae_vals)), 3)
        if ev_mae_vals
        else None,
        "d0_anchor_reuse": round(safe_div(d0_reuse, n_d0), 4),
        "dfull_anchor_reuse": round(safe_div(df_reuse, n_df), 4) if has_df else None,
        "net_evidence_util": net_util,
    }


def score_all(eval_cfg: EvalConfig, out_path: pathlib.Path) -> dict[str, Any]:
    """Aggregate Layer-1 evidence metrics across all saved experiment files."""
    out_dir = eval_cfg.data.output_dir
    meta = load_meta(eval_cfg.data.metadata_path)
    issues = load_jsonl(eval_cfg.data.issues_path)
    fact_counts = {
        str(iss["eval_id"]): max(1, len(iss.get("f_hidden_known_at_t0") or []))
        for iss in issues
    }
    exp1_rows = load_jsonl(out_dir / "exp1_results.jsonl")
    anchors = load_anchors(exp1_rows)
    hfrr_map = load_judges(out_dir)

    multi_files = [
        out_dir / "exp2_results.jsonl",
        out_dir / "exp2_oracle_dfull.jsonl",
        out_dir / "exp3_results.jsonl",
        out_dir / "exp3_bsau_results.jsonl",
        out_dir / "exp3_freesec_filter.jsonl",
    ]
    dedup: dict[str, dict[str, Any]] = {}
    for path in multi_files:
        if path.exists():
            for row in load_jsonl(path):
                dedup[row_id(row)] = row

    grouped: dict[tuple[str, str], dict[str, list[dict[str, Any]]]] = defaultdict(
        lambda: {"d0_sim": [], "dfull_sim": [], "d0_ev": []}
    )
    for row in dedup.values():
        key = (str(row["model"]), str(row["condition"]))
        mode = str(row["doc_mode"])
        rep = str(row["replay_mode"])
        if mode == "d0" and rep == "sim":
            grouped[key]["d0_sim"].append(row)
        elif mode == "dfull" and rep == "sim":
            grouped[key]["dfull_sim"].append(row)
        elif mode == "d0" and rep == "real_r1_evasion":
            grouped[key]["d0_ev"].append(row)

    summary: dict[str, Any] = {"models": {}}
    for (model, cond), slices in sorted(grouped.items()):
        if not slices["d0_sim"]:
            continue
        mod_dict = summary["models"].setdefault(model, {})
        mod_dict[cond] = score_pair(
            d0_rows=slices["d0_sim"],
            df_rows=slices["dfull_sim"],
            ev_rows=slices["d0_ev"],
            hfrr_map=hfrr_map,
            anchors=anchors,
            fact_counts=fact_counts,
            meta=meta,
            boot_iters=eval_cfg.experiment.bootstrap_iters,
            seed=eval_cfg.experiment.seed,
        )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    logging.info("Wrote Layer-1 evidence metrics to %s", str(out_path))
    return summary


def format_table(summary: dict[str, Any]) -> str:
    """Format a compact text summary table of Layer-1 evidence metrics."""
    lines = []
    hdr = (
        f"{'cond':<18} {'HFRR':>6} {'Am64':>6} {'Ev58':>6} {'OverTr':>6} "
        f"{'SPrcM':>6} {'SF1M':>6} {'BF1M':>6} {'F/Trn':>6} {'F/1kW':>6} "
        f"{'U.2':>6} {'d0MAE':>6} {'dfShf':>6}"
    )
    for model, conds in summary.get("models", {}).items():
        lines.append(f"=== {model} ===")
        lines.append(hdr)
        for cond, rec in conds.items():
            h_d0 = rec["hfrr_d0"]["mean"]
            am = rec["hfrr_amend64"]
            ev = rec["hfrr_evasion58"]
            ot = rec["dfull_over_trigger"]
            sp = rec["soft_prec_mix"]
            sf = rec["soft_f1_mix"]
            bf = rec["bin_f1_mix"]
            ft = rec["facts_per_turn_mix"]
            fw = rec["facts_per_1kw_mix"]
            u2 = (rec.get("net_evidence_util") or {}).get("pi_0.2")
            dm = rec["d0_mae_pp"]
            ds = rec["dfull_abs_shift_pp"]
            ev_s = f"{ev:6.3f}" if ev is not None else "   N/A"
            ot_s = f"{ot:6.3f}" if ot is not None else "   N/A"
            sp_s = f"{sp:6.3f}" if sp is not None else "   N/A"
            sf_s = f"{sf:6.3f}" if sf is not None else "   N/A"
            bf_s = f"{bf:6.3f}" if bf is not None else "   N/A"
            ft_s = f"{ft:6.3f}" if ft is not None else "   N/A"
            fw_s = f"{fw:6.2f}" if fw is not None else "   N/A"
            u2_s = f"{u2:6.3f}" if u2 is not None else "   N/A"
            ds_s = f"{ds:6.2f}" if ds is not None else "   N/A"
            lines.append(
                f"{cond:<18} {h_d0:6.3f} {am:6.3f} {ev_s} {ot_s} "
                f"{sp_s} {sf_s} {bf_s} {ft_s} {fw_s} {u2_s} {dm:6.2f} {ds_s}"
            )
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for computing Layer-1 evidence metrics."""
    parser = argparse.ArgumentParser(description="Score Layer-1 evidence metrics.")
    parser.add_argument(
        "--config",
        type=str,
        default="projects/sec_unravel/configs/eval.yml",
        help="Path to eval.yml configuration file.",
    )
    parser.add_argument(
        "--out",
        type=str,
        default="",
        help="Optional output JSON path overriding output_dir/evidence_metrics.json.",
    )
    return parser


def main() -> None:
    """Load config, compute Layer-1 evidence metrics, and log summary table."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    eval_cfg = load_eval(args.config)
    out_path = (
        pathlib.Path(args.out)
        if args.out
        else eval_cfg.data.output_dir / "evidence_metrics.json"
    )
    summary = score_all(eval_cfg, out_path)
    logging.info("Layer-1 Evidence Summary:\n%s", format_table(summary))


if __name__ == "__main__":
    main()

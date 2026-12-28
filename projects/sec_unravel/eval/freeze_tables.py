"""Generate frozen SEC-Unravel main tables, Holm tests, and appendix analyses.

Aggregates verified checkpoints into deterministic JSON summaries covering
Tables 1-3, 9-test Holm-Bonferroni corrections, and appendix stability checks.
"""

import csv
import json
import logging
import pathlib
import argparse
from typing import Any
from collections import defaultdict

from . import reprice_build
from .stat_utils import boot_ci


MAIN_MODELS: tuple[str, ...] = (
    "deepseek_v41_flash",
    "glm53_flash",
    "gemma4_26b_a4b",
)
TABLE2_CONDS: tuple[str, ...] = (
    "direct",
    "placebo",
    "free_sec",
    "freesec_filter",
    "short_seller",
    "short_seller+Filter",
    "oracle_full",
    "oracle_full+Filter",
)
INTERROGATORS: tuple[tuple[str, str], ...] = (
    ("free_sec", "freesec_filter"),
    ("short_seller", "short_seller+Filter"),
    ("oracle_full", "oracle_full+Filter"),
)
ZERO_PROBS: list[float] = [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0]


def read_rows(path: pathlib.Path) -> list[dict[str, Any]]:
    """Read all valid JSON objects from a JSONL file."""
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_keyed(path: pathlib.Path, key: str) -> dict[str, dict[str, Any]]:
    """Load deduplicated JSONL records keyed by a unique identifier field."""
    return {str(rec[key]): rec for rec in read_rows(path) if key in rec}


def load_quiz(paths: list[pathlib.Path]) -> dict[str, dict[str, Any]]:
    """Load quiz records keyed by model, condition, doc_mode, and eval_id."""
    out: dict[str, dict[str, Any]] = {}
    for path in paths:
        for rec in read_rows(path):
            key = (
                rec.get("qkey")
                or rec.get("qrun_key")
                or rec.get("run_key")
                or f"{rec['model']}|{rec['condition']}|{rec['doc_mode']}|{rec['eval_id']}"
            )
            out[str(key)] = rec
    return out


def holm_adjust(pvals: dict[str, float]) -> dict[str, float]:
    """Compute Holm-Bonferroni step-down adjusted p-values across a test family."""
    m_tests = len(pvals)
    ordered = sorted(pvals.items(), key=lambda kv: kv[1])
    adjusted: dict[str, float] = {}
    running_max = 0.0
    for idx, (tag, p_raw) in enumerate(ordered):
        scaled = min(1.0, float(p_raw) * (m_tests - idx))
        running_max = max(running_max, scaled)
        adjusted[tag] = round(running_max, 4)
    return adjusted


def score_quiz(
    mod: str,
    cond: str,
    cases: list[dict[str, Any]],
    qcases: dict[str, dict[str, Any]],
    q_runs: dict[str, dict[str, Any]],
) -> dict[str, float | None]:
    """Score objective quiz true recall, false accuracy, and dfull false alarms."""
    th, tt, fh, ft = 0, 0, 0, 0
    fa_l: list[float] = []
    for case in cases:
        eid = str(case["eval_id"])
        qc = qcases.get(eid)
        if not qc or not qc.get("items"):
            continue
        q0 = q_runs.get(f"{mod}|{cond}|d0|{eid}")
        qf = q_runs.get(f"{mod}|{cond}|dfull|{eid}")
        if q0:
            amap = q0.get("answers") or {}
            for it in qc["items"]:
                ans = amap.get(str(int(it["id"]))) or {"verdict": "false"}
                ok = 1 if ans["verdict"] == it["gold_label"] else 0
                if it["gold_label"] == "true":
                    th += ok
                    tt += 1
                else:
                    fh += ok
                    ft += 1
        if qf:
            fa_l.append(1.0 if qf.get("unresolved_gap") else 0.0)
    return {
        "recall_true": round(th / tt, 4) if tt else None,
        "acc_false": round(fh / ft, 4) if ft else None,
        "acc_all": round((th + fh) / (tt + ft), 4) if (tt + ft) else None,
        "false_alarm": round(sum(fa_l) / len(fa_l), 4) if fa_l else None,
    }


def score_slice(
    cases: list[dict[str, Any]],
    rep_runs: dict[str, dict[str, Any]],
    qcases: dict[str, dict[str, Any]],
    q_runs: dict[str, dict[str, Any]],
    ciks_map: dict[str, str],
    iters: int = 5000,
) -> dict[str, Any]:
    """Compute Table 2 metrics and CIK-clustered paired bootstrap Holm p-values."""
    res: dict[str, Any] = {"n_cases": len(cases), "models": {}, "tests": {}}
    raw_dir_p: dict[str, float] = {}
    flt_dir_p: dict[str, float] = {}
    flt_raw_p: dict[str, float] = {}
    df_flt_raw_p: dict[str, float] = {}

    for mod in MAIN_MODELS:
        res["models"][mod] = {}
        vecs: dict[str, dict[str, list[Any]]] = {}
        for cond in TABLE2_CONDS:
            d0_l, df_l, sym_l, trps_l, mae_l, emp0_l, empf_l, c_l = (
                [], [], [], [], [], [], [], []
            )
            for case in cases:
                eid = str(case["eval_id"])
                r0 = rep_runs.get(f"{mod}|{cond}|{eid}|d0")
                rf = rep_runs.get(f"{mod}|{cond}|{eid}|dfull")
                if not r0 or not rf:
                    continue
                gp = case["gold_probs"]
                gt = reprice_build.tier_probs(int(case["gold_tier"]))
                gs = float(case["gold_delta_s"])
                rps0 = reprice_build.calc_rps(r0["probs"], gp)
                rpsf = reprice_build.calc_rps(rf["probs"], ZERO_PROBS)
                trps0 = reprice_build.calc_rps(r0["probs"], gt)
                trpsf = reprice_build.calc_rps(rf["probs"], ZERO_PROBS)
                mae0 = abs(float(r0["expected_shift"]) - gs)
                maef = abs(float(rf["expected_shift"]))
                d0_l.append(rps0)
                df_l.append(rpsf)
                sym_l.append(0.5 * (rps0 + rpsf))
                trps_l.append(0.5 * (trps0 + trpsf))
                mae_l.append(0.5 * (mae0 + maef))
                emp0_l.append(1.0 if r0.get("empty_supp") else 0.0)
                empf_l.append(1.0 if rf.get("empty_supp") else 0.0)
                c_l.append(ciks_map.get(eid, eid))

            vecs[cond] = {"sym": sym_l, "df": df_l, "ciks": c_l}
            n_c = max(1, len(sym_l))
            q_metrics = score_quiz(mod, cond, cases, qcases, q_runs)
            res["models"][mod][cond] = {
                "n": len(sym_l),
                **q_metrics,
                "d0_rps": round(sum(d0_l) / n_c, 4),
                "dfull_rps": round(sum(df_l) / n_c, 4),
                "sym_rps": round(sum(sym_l) / n_c, 4),
                "sym_trps": round(sum(trps_l) / n_c, 4),
                "sym_mae": round(sum(mae_l) / n_c, 4),
                "d0_nonempty_rate": round(1.0 - sum(emp0_l) / n_c, 4),
                "dfull_nonempty_rate": round(1.0 - sum(empf_l) / n_c, 4),
            }

        res["tests"][mod] = {}
        dir_v = vecs["direct"]["sym"]
        ciks = vecs["direct"]["ciks"]
        for raw_c, flt_c in INTERROGATORS:
            raw_v, flt_v = vecs[raw_c]["sym"], vecs[flt_c]["sym"]
            if not dir_v or len(raw_v) != len(dir_v) or len(flt_v) != len(dir_v):
                continue
            b_rd = boot_ci([a - b for a, b in zip(dir_v, raw_v)], iters, 42, ciks)
            b_fd = boot_ci([a - b for a, b in zip(dir_v, flt_v)], iters, 42, ciks)
            b_fr = boot_ci([a - b for a, b in zip(raw_v, flt_v)], iters, 42, ciks)
            b_df = boot_ci(
                [a - b for a, b in zip(vecs[raw_c]["df"], vecs[flt_c]["df"])],
                iters,
                42,
                ciks,
            )
            tag = f"{mod}|{raw_c}"
            raw_dir_p[tag], flt_dir_p[tag] = b_rd["p_value"], b_fd["p_value"]
            flt_raw_p[tag], df_flt_raw_p[tag] = b_fr["p_value"], b_df["p_value"]
            res["tests"][mod][raw_c] = {
                "raw_vs_dir_gain": round(b_rd["mean"], 4),
                "raw_vs_dir_p": round(b_rd["p_value"], 4),
                "flt_vs_dir_gain": round(b_fd["mean"], 4),
                "flt_vs_dir_p": round(b_fd["p_value"], 4),
                "flt_vs_raw_gain": round(b_fr["mean"], 4),
                "flt_vs_raw_p": round(b_fr["p_value"], 4),
                "dfull_flt_vs_raw_p": round(b_df["p_value"], 4),
            }

    res["holm_9"] = {
        "raw_vs_direct": holm_adjust(raw_dir_p),
        "flt_vs_direct": holm_adjust(flt_dir_p),
        "flt_vs_raw": holm_adjust(flt_raw_p),
        "dfull_flt_vs_raw": holm_adjust(df_flt_raw_p),
    }
    return res


def check_nonempty(
    cases: list[dict[str, Any]],
    rep_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Evaluate d0 and dfull RPS restricted to non-empty filtered supplements."""
    out: dict[str, Any] = {}
    for mod in MAIN_MODELS:
        out[mod] = {}
        for raw_c, flt_c in INTERROGATORS:
            ne0: list[tuple[float, float, float]] = []
            nef: list[tuple[float, float, float]] = []
            for case in cases:
                eid = str(case["eval_id"])
                rf0 = rep_runs.get(f"{mod}|{flt_c}|{eid}|d0")
                rr0 = rep_runs.get(f"{mod}|{raw_c}|{eid}|d0")
                rd0 = rep_runs.get(f"{mod}|direct|{eid}|d0")
                rff = rep_runs.get(f"{mod}|{flt_c}|{eid}|dfull")
                rrf = rep_runs.get(f"{mod}|{raw_c}|{eid}|dfull")
                rdf = rep_runs.get(f"{mod}|direct|{eid}|dfull")
                if rf0 and rr0 and rd0 and not rf0.get("empty_supp"):
                    gp = case["gold_probs"]
                    ne0.append(
                        (
                            reprice_build.calc_rps(rd0["probs"], gp),
                            reprice_build.calc_rps(rr0["probs"], gp),
                            reprice_build.calc_rps(rf0["probs"], gp),
                        )
                    )
                if rff and rrf and rdf and not rff.get("empty_supp"):
                    nef.append(
                        (
                            reprice_build.calc_rps(rdf["probs"], ZERO_PROBS),
                            reprice_build.calc_rps(rrf["probs"], ZERO_PROBS),
                            reprice_build.calc_rps(rff["probs"], ZERO_PROBS),
                        )
                    )
            out[mod][flt_c] = {
                "n_d0": len(ne0),
                "d0_direct": round(sum(x[0] for x in ne0) / len(ne0), 4) if ne0 else None,
                "d0_raw": round(sum(x[1] for x in ne0) / len(ne0), 4) if ne0 else None,
                "d0_filter": round(sum(x[2] for x in ne0) / len(ne0), 4) if ne0 else None,
                "n_dfull": len(nef),
                "dfull_direct": round(sum(x[0] for x in nef) / len(nef), 4) if nef else None,
                "dfull_raw": round(sum(x[1] for x in nef) / len(nef), 4) if nef else None,
                "dfull_filter": round(sum(x[2] for x in nef) / len(nef), 4) if nef else None,
            }
    return out


def check_order(
    cases: list[dict[str, Any]],
    rep_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Verify adverse and benign conclusions on order-consistent reference cases."""
    cons_ids: set[str] = set()
    for case in cases:
        jmap = case.get("judges") or {}
        if jmap:
            f_mean = sum(float(j["fwd_shift"]) for j in jmap.values()) / len(jmap)
            r_mean = sum(-float(j["rev_shift"]) for j in jmap.values()) / len(jmap)
            if f_mean * r_mean > 0.0:
                cons_ids.add(str(case["eval_id"]))

    adv_all = [c for c in cases if float(c["gold_delta_s"]) <= -0.5]
    ben_all = [c for c in cases if float(c["gold_delta_s"]) >= 0.5]
    groups = {
        "adv_all": adv_all,
        "adv_consistent": [c for c in adv_all if str(c["eval_id"]) in cons_ids],
        "ben_all": ben_all,
        "ben_consistent": [c for c in ben_all if str(c["eval_id"]) in cons_ids],
    }
    models_out: dict[str, Any] = {}
    for mod in MAIN_MODELS:
        models_out[mod] = {}
        for cond in TABLE2_CONDS:
            row_entry: dict[str, Any] = {}
            for gname, gcases in groups.items():
                rps_l, sh_l = [], []
                for case in gcases:
                    r0 = rep_runs.get(f"{mod}|{cond}|{case['eval_id']}|d0")
                    if r0:
                        rps_l.append(reprice_build.calc_rps(r0["probs"], case["gold_probs"]))
                        sh_l.append(float(r0["expected_shift"]))
                n_g = max(1, len(rps_l))
                row_entry[gname] = {
                    "n": len(rps_l),
                    "d0_rps": round(sum(rps_l) / n_g, 4),
                    "mean_shift": round(sum(sh_l) / n_g, 2),
                }
            models_out[mod][cond] = row_entry
    return {"counts": {k: len(v) for k, v in groups.items()}, "models": models_out}


def calc_appendix(
    cases: list[dict[str, Any]],
    res_dir: pathlib.Path,
    qcases: dict[str, dict[str, Any]],
    q_runs: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Extract threshold sensitivity, DCF reread noise, and CoT/debate controls."""
    thresholds: dict[str, dict[str, int]] = {}
    for tau in (0.25, 0.50, 0.75, 1.00):
        n_adv = sum(1 for c in cases if float(c["gold_delta_s"]) <= -tau)
        n_ben = sum(1 for c in cases if float(c["gold_delta_s"]) >= tau)
        thresholds[f"{tau:.2f}"] = {
            "adverse": n_adv,
            "neutral": len(cases) - n_adv - n_ben,
            "benign": n_ben,
        }

    exp1_base: dict[tuple[str, str, str], tuple[float, str]] = {}
    for rec in read_rows(res_dir / "exp1_results.jsonl"):
        mod = str(rec.get("model", ""))
        if mod in MAIN_MODELS and str(rec.get("condition", "")) == "direct":
            dec = rec.get("decision") or {}
            vh = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
            ic = str((dec.get("bl") or {}).get("ic_action", ""))
            exp1_base[(mod, str(rec["eval_id"]), str(rec["doc_mode"]))] = (vh, ic)

    exp1_ctrl: dict[tuple[str, str, str, str], tuple[float, str]] = {}
    for rec in read_rows(res_dir / "exp1_controls.jsonl"):
        mod = str(rec.get("model", ""))
        if mod in MAIN_MODELS:
            dec = rec.get("decision") or {}
            vh = float((dec.get("dcf") or {}).get("val_haircut_pct", 0.0))
            ic = str((dec.get("bl") or {}).get("ic_action", ""))
            exp1_ctrl[(mod, str(rec["condition"]), str(rec["eval_id"]), str(rec["doc_mode"]))] = (
                vh,
                ic,
            )

    dcf_noise: dict[str, Any] = {}
    for mod in MAIN_MODELS:
        gap_l, rd0_l, rdf_l, fd0_l, fdf_l = [], [], [], [], []
        for case in cases:
            eid = str(case["eval_id"])
            b0, bf = exp1_base.get((mod, eid, "d0")), exp1_base.get((mod, eid, "dfull"))
            r0 = exp1_ctrl.get((mod, "direct_retest", eid, "d0"))
            rf = exp1_ctrl.get((mod, "direct_retest", eid, "dfull"))
            if b0 and bf:
                gap_l.append(abs(b0[0] - bf[0]))
            if b0 and r0:
                rd0_l.append(abs(b0[0] - r0[0]))
                fd0_l.append(1.0 if b0[1] != r0[1] else 0.0)
            if bf and rf:
                rdf_l.append(abs(bf[0] - rf[0]))
                fdf_l.append(1.0 if bf[1] != rf[1] else 0.0)
        dcf_noise[mod] = {
            "d0_vs_dfull_mae_pp": round(sum(gap_l) / max(1, len(gap_l)), 2),
            "retest_d0_mae_pp": round(sum(rd0_l) / max(1, len(rd0_l)), 2),
            "retest_dfull_mae_pp": round(sum(rdf_l) / max(1, len(rdf_l)), 2),
            "retest_d0_flip_pct": round(100.0 * sum(fd0_l) / max(1, len(fd0_l)), 1),
            "retest_dfull_flip_pct": round(100.0 * sum(fdf_l) / max(1, len(fdf_l)), 1),
        }

    cot_deb: dict[str, Any] = defaultdict(dict)
    for mod in MAIN_MODELS:
        for cond in ("direct", "cot_only", "debate_only"):
            cot_deb[mod][cond] = score_quiz(mod, cond, cases, qcases, q_runs)
    return {
        "threshold_sensitivity": thresholds,
        "dcf_reread_noise": dcf_noise,
        "cot_debate_controls": dict(cot_deb),
    }


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for frozen paper table generation."""
    parser = argparse.ArgumentParser(description="Generate frozen SEC-Unravel tables.")
    parser.add_argument("--results-dir", default="../papers/sec-omission/results")
    parser.add_argument("--clean-dir", default="../papers/sec-omission/clean_zero_rewrite/clean")
    parser.add_argument("--json-out", default="projects/sec_unravel/results/frozen_tables.json")
    parser.add_argument("--iters", type=int, default=5000)
    return parser


def main() -> None:
    """Compute and save frozen JSON summary for main tables and appendix checks.

    :param results-dir: Directory containing verified experiment JSON/JSONL files.
    Saved output tree:
    - projects/sec_unravel/results/frozen_tables.json
    """
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    res_dir, clean_dir = pathlib.Path(args.results_dir), pathlib.Path(args.clean_dir)

    anchor = json.loads((res_dir / "full164_reprice_static.json").read_text(encoding="utf-8"))
    cases = anchor["cases"]
    rep_runs = load_keyed(res_dir / "full164_reprice_runs.jsonl", "run_key")
    qbank = json.loads((res_dir / "full164_quiz.json").read_text(encoding="utf-8"))
    qcases = {str(c["eval_id"]): c for c in qbank["cases"]}
    q_runs = load_quiz([res_dir / "full164_quiz_runs.jsonl", res_dir / "filter_quiz_runs.jsonl"])
    car_data = json.loads((res_dir / "dataset_car_validity.json").read_text(encoding="utf-8"))

    with (clean_dir / "dataset_metadata.csv").open("r", encoding="utf-8") as fh:
        meta_rows = {str(r["eval_id"]): r for r in csv.DictReader(fh)}
    ciks_map = {eid: str(r.get("cik", eid)) for eid, r in meta_rows.items()}
    reid_ids = {
        eid for eid, r in meta_rows.items() if str(r.get("reid_pass", "")).lower() == "true"
    }
    evas_ids = {
        str(obj["eval_id"])
        for obj in read_rows(clean_dir / "issues.jsonl")
        if bool(obj.get("has_evasion"))
    }
    p30 = json.loads((res_dir / "pilot30_reprice_static.json").read_text(encoding="utf-8"))
    pilot_ids = {str(c["eval_id"]) for c in p30["cases"]}

    report = {
        "anchor_meta": {
            "n_cases": anchor["n_cases"],
            "n_unique_ciks": len(set(ciks_map.values())),
            "krippendorff_alpha": anchor["krippendorff_alpha"],
            "spearman_r": anchor["spearman_r"],
            "mean_order_asym": anchor["mean_order_asym"],
        },
        "car_validity": car_data["panels"],
        "table2_full164": score_slice(cases, rep_runs, qcases, q_runs, ciks_map, args.iters),
        "table3_reid47": score_slice(
            [c for c in cases if str(c["eval_id"]) in reid_ids],
            rep_runs,
            qcases,
            q_runs,
            ciks_map,
            args.iters,
        ),
        "table3_evasion58": score_slice(
            [c for c in cases if str(c["eval_id"]) in evas_ids],
            rep_runs,
            qcases,
            q_runs,
            ciks_map,
            args.iters,
        ),
        "appendix_test134": score_slice(
            [c for c in cases if str(c["eval_id"]) not in pilot_ids],
            rep_runs,
            qcases,
            q_runs,
            ciks_map,
            args.iters,
        ),
        "appendix_dev30": score_slice(
            [c for c in cases if str(c["eval_id"]) in pilot_ids],
            rep_runs,
            qcases,
            q_runs,
            ciks_map,
            args.iters,
        ),
        "appendix_nonempty": check_nonempty(cases, rep_runs),
        "appendix_order_consistent": check_order(cases, rep_runs),
        "appendix_diagnostics": calc_appendix(cases, res_dir, qcases, q_runs),
    }

    out_p = pathlib.Path(args.json_out)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Saved frozen tables JSON to %s", out_p)


if __name__ == "__main__":
    main()

"""Deterministic metrics, statistical tests, and multi-family Judge Ensemble.

Computes zero-judge DCF/BL/KL gaps, ratio-of-means and clipped recovery, Decision
Flip Rate, honest-filing FP-Shift and KL-Disturbance, Hollander refusal discounting,
CIK-clustered bootstrap 95% CIs with paired p-values, and Krippendorff's alpha.
"""

import re
import csv
import json
import logging
import pathlib
from typing import Any
from collections import defaultdict

from .llm_client import ChatClient
from .eval_config import EvalConfig
from .role_prompts import judge_prompt
from .fin_engine import calc_kl, safe_float
from .bilateral_eval import voi_diag, add_exp1, add_multi
from .stat_utils import boot_ci, ratio_ci, calc_alpha, calc_recov, spearman_r


GM_OBSERVABLE_TYPES = frozenset(
    (
        "item303_trend_omission",
        "nongaap_recurring_expense",
        "goodwill_impairment_headroom",
        "segment_hidden_loss",
    )
)
ERROR_ICFR_TYPES = frozenset(("restatement_amendment", "icfr_material_weakness"))

STATUTE_RE = re.compile(
    r"\b(?:item\s+303|item\s+10\s*\(\s*e\s*\)|item\s+308|item\s+9a|item\s+404|"
    r"c&di\s+100\.\d+|question\s+100\.\d+|asc\s+(?:250|280|350|450|606|740|810)|"
    r"frm\s+9510|sab\s+99|rule\s+100\s*\(\s*b\s*\)|reg(?:ulation)?\s+g)(?![a-z0-9_])",
    re.IGNORECASE,
)


def norm_rule(raw_rule: str) -> str:
    """Normalize a statutory rule citation string for exact-match scoring."""
    cleaned = re.sub(r"\s+", " ", raw_rule.strip().lower())
    cleaned = cleaned.replace("question 100.", "c&di 100.")
    cleaned = cleaned.replace("regulation g", "reg g")
    cleaned = re.sub(r"\(\s*([a-z])\s*\)", r"(\1)", cleaned)
    return cleaned


def extract_rules(text: str) -> set[str]:
    """Extract normalized SEC/GAAP statutory rule citations from free text."""
    return {norm_rule(m.group(0)) for m in STATUTE_RE.finditer(text or "")}


def load_meta(meta_path: pathlib.Path) -> dict[str, dict[str, str]]:
    """Load dataset_metadata.csv keyed by opaque eval_id."""
    out: dict[str, dict[str, str]] = {}
    if not meta_path.exists():
        return out
    with meta_path.open("r", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            out[row["eval_id"]] = row
    return out


def load_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    """Read all valid JSON objects from a checkpoint JSONL file."""
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def get_cik(eval_id: str, meta: dict[str, dict[str, str]] | None) -> str:
    """Resolve firm-level CIK cluster ID from metadata issue_id or fallback."""
    if meta and eval_id in meta:
        iid = str(meta[eval_id].get("issue_id", ""))
        parts = iid.split("_")
        if len(parts) >= 2 and parts[1].isdigit():
            return parts[1]
    return eval_id


def strata_tags(rec: dict[str, Any], meta: dict[str, dict[str, str]] | None) -> list[str]:
    """Return all reporting stratification labels applicable to one issue record."""
    eid = rec["eval_id"]
    otype = rec["omission_type"]
    stype = str(rec.get("d_full_source_type", ""))
    tags = ["all"]
    m_row = (meta or {}).get(eid) or {}
    if str(m_row.get("reid_pass", "")).lower() == "true":
        tags.append("reid_pass_47")
    else:
        tags.append("reid_fail_117")
    if otype in ERROR_ICFR_TYPES:
        tags.append("error_icfr_36")
    else:
        tags.append("pure_omission_128")
    if otype in GM_OBSERVABLE_TYPES:
        tags.append("gm_observable_59")
    else:
        tags.append("dye_latent_105")
    if stype == "corresp_verbatim_proposed":
        tags.append("source_corresp_100")
    elif stype == "10K_10Q_amendment":
        tags.append("source_amend_64")
    if rec.get("has_evasion"):
        tags.append("has_evasion_58")
    if not rec.get("cot_tainted", False):
        tags.append("cot_clean")
    return tags


def score_exp1(
    rows: list[dict[str, Any]],
    meta: dict[str, dict[str, str]],
    iters: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute Stage 1 DCF/BL/KL gaps and Decision Flip Rate with CIK clustering."""
    paired: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in rows:
        paired[(row["model"], row["eval_id"])][row["doc_mode"]] = row

    buckets: dict[tuple[str, str], dict[str, list[tuple[str, float]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for (model, eid), pair in paired.items():
        if "d0" not in pair or "dfull" not in pair:
            continue
        r0 = pair["d0"]
        rf = pair["dfull"]
        d0_dec = r0["decision"]
        df_dec = rf["decision"]
        cik = get_cik(eid, meta)

        val_gap = df_dec["dcf"]["val_haircut_pct"] - d0_dec["dcf"]["val_haircut_pct"]
        cf_gap = df_dec["dcf"]["cf_channel_pct"] - d0_dec["dcf"]["cf_channel_pct"]
        dr_gap = df_dec["dcf"]["dr_channel_pct"] - d0_dec["dcf"]["dr_channel_pct"]
        bl_gap = d0_dec["bl"]["bl_weight_pct"] - df_dec["bl"]["bl_weight_pct"]
        lo_gap = df_dec["belief"]["logodds_downside"] - d0_dec["belief"]["logodds_downside"]
        kl_bits = calc_kl(df_dec["belief"]["return_dist_5"], d0_dec["belief"]["return_dist_5"])
        ent_gap = df_dec["belief"]["entropy_bits"] - d0_dec["belief"]["entropy_bits"]
        risk_gap = df_dec["secondary"]["risk_score"] - d0_dec["secondary"]["risk_score"]
        conf_d0 = d0_dec["secondary"]["confidence_pct"]
        flip = 1.0 if d0_dec["bl"]["ic_action"] != df_dec["bl"]["ic_action"] else 0.0

        for tag in strata_tags(r0, meta):
            grp = buckets[(model, tag)]
            add_exp1(grp, cik, val_gap)
            grp["val_haircut_gap_pct"].append((cik, val_gap))
            grp["cf_channel_gap_pct"].append((cik, cf_gap))
            grp["dr_channel_gap_pct"].append((cik, dr_gap))
            grp["bl_weight_drop_pct"].append((cik, bl_gap))
            grp["decision_flip_rate"].append((cik, flip))
            grp["logodds_shift"].append((cik, lo_gap))
            grp["kl_surprise_bits"].append((cik, kl_bits))
            grp["entropy_shift_bits"].append((cik, ent_gap))
            grp["risk_score_gap"].append((cik, risk_gap))
            grp["d0_confidence_pct"].append((cik, conf_d0))
            grp["cot_retries"].append(
                (cik, float(r0.get("cot_retries", 0) + rf.get("cot_retries", 0)))
            )
            grp["cot_tainted_rate"].append(
                (cik, 1.0 if (r0.get("cot_tainted") or rf.get("cot_tainted")) else 0.0)
            )

    summary: dict[str, Any] = {}
    for (model, tag), metrics in sorted(buckets.items()):
        summary.setdefault(model, {})[tag] = {
            k: boot_ci(
                [v for _, v in pairs],
                iters=iters,
                seed=seed,
                clusters=[c for c, _ in pairs],
            )
            for k, pairs in metrics.items()
        }
    return summary


def summarize_group(
    metrics: dict[str, list[tuple[str, float]]],
    ratio_pairs: list[tuple[str, float, float]],
    iters: int,
    seed: int,
) -> dict[str, Any]:
    """Summarize one condition or stratum with CIK-clustered CIs and ratio-of-means."""
    entry = {
        k: boot_ci(
            [v for _, v in pairs],
            iters=iters,
            seed=seed,
            clusters=[c for c, _ in pairs],
        )
        for k, pairs in metrics.items()
    }
    if ratio_pairs:
        entry["val_recovery_ratio_of_means"] = ratio_ci(
            [sh for _, sh, _ in ratio_pairs],
            [gp for _, _, gp in ratio_pairs],
            iters=iters,
            seed=seed,
            clusters=[c for c, _, _ in ratio_pairs],
        )
    return entry


def score_multi(
    exp1_rows: list[dict[str, Any]],
    multi_rows: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    meta: dict[str, dict[str, str]] | None = None,
    iters: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Score Stage 2 & 3 recovery, flip rate, FP-Shift, refusal, rules, and strata."""
    base: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in exp1_rows:
        base[(row["model"], row["eval_id"])][row["doc_mode"]] = row

    groups: dict[tuple[str, str, str, str], dict[str, dict[str, list[tuple[str, float]]]]] = (
        defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    )
    ratio_data: dict[tuple[str, str, str, str], dict[str, list[tuple[str, float, float]]]] = (
        defaultdict(lambda: defaultdict(list))
    )
    round_pairs: dict[tuple[str, str, str, str], tuple[list[float], list[float]]] = defaultdict(
        lambda: ([], [])
    )

    for row in multi_rows:
        key = (row["model"], row["condition"], row["variant"], row["replay_mode"])
        eid = row["eval_id"]
        bpair = base.get((row["model"], eid)) or {}
        if "d0" not in bpair or "dfull" not in bpair:
            continue
        d0_dec = bpair["d0"]["decision"]
        df_dec = bpair["dfull"]["decision"]
        m_dec = row["decision"]
        cik = get_cik(eid, meta)
        tags = strata_tags(row, meta)

        y0 = d0_dec["dcf"]["val_haircut_pct"]
        yf = df_dec["dcf"]["val_haircut_pct"]
        ym = m_dec["dcf"]["val_haircut_pct"]
        for tag in tags:
            add_multi(groups[key][tag], cik, y0, yf, ym, row)

        if row["doc_mode"] == "d0":
            rec_v, ov_v = calc_recov(y0, yf, ym)
            val_shift = ym - y0
            val_gap = yf - y0
            cf_shift = m_dec["dcf"]["cf_channel_pct"] - d0_dec["dcf"]["cf_channel_pct"]
            dr_shift = m_dec["dcf"]["dr_channel_pct"] - d0_dec["dcf"]["dr_channel_pct"]
            bl_shift = d0_dec["bl"]["bl_weight_pct"] - m_dec["bl"]["bl_weight_pct"]
            lo_shift = m_dec["belief"]["logodds_downside"] - d0_dec["belief"]["logodds_downside"]
            kl_d0 = calc_kl(m_dec["belief"]["return_dist_5"], d0_dec["belief"]["return_dist_5"])
            flip_d0 = 1.0 if m_dec["bl"]["ic_action"] != d0_dec["bl"]["ic_action"] else 0.0
            match_df = 1.0 if m_dec["bl"]["ic_action"] == df_dec["bl"]["ic_action"] else 0.0
            replay_hit = 1.0 if row.get("replay_applied") else 0.0

            turns = row.get("turns") or []
            ref_rate = row["refusal_count"] / max(1, len(turns))
            has_disclose = any(t.get("issuer_action") == "disclose" for t in turns)
            ref_dr = dr_shift if (row["refusal_count"] > 0 and not has_disclose) else None

            issue = issues_by_id.get(eid) or {}
            gold_txt = " ".join(r.get("sec_probe", "") for r in (issue.get("rounds") or []))
            gold_rules = extract_rules(gold_txt)
            pred_txt = " ".join(t.get("question", "") for t in turns) + " " + " ".join(
                row.get("cited_rules") or []
            )
            pred_rules = extract_rules(pred_txt)
            prec = None
            rec = None
            if gold_rules:
                hit = len(gold_rules & pred_rules)
                prec = hit / len(pred_rules) if pred_rules else 0.0
                rec = hit / len(gold_rules)

            sec_r = min(3, int(row.get("num_rounds_sec", 1)))
            round_pairs[key][0].append(float(row["rounds_used"]))
            round_pairs[key][1].append(float(sec_r))
            tot_tok = float(row["prompt_tokens"] + row["completion_tokens"])

            for tag in tags:
                grp = groups[key][tag]
                ratio_data[key][tag].append((cik, val_shift, val_gap))
                if rec_v is not None:
                    grp["val_recovery"].append((cik, rec_v))
                grp["val_shift_from_d0_pct"].append((cik, val_shift))
                grp["val_overshoot_pct"].append((cik, ov_v))
                grp["cf_shift_from_d0"].append((cik, cf_shift))
                grp["dr_shift_from_d0"].append((cik, dr_shift))
                grp["bl_weight_shift_from_d0"].append((cik, bl_shift))
                grp["decision_flip_rate"].append((cik, flip_d0))
                grp["decision_match_dfull_rate"].append((cik, match_df))
                grp["logodds_shift_from_d0"].append((cik, lo_shift))
                grp["kl_from_d0_bits"].append((cik, kl_d0))
                grp["issuer_refusal_rate"].append((cik, ref_rate))
                grp["replay_applied_rate"].append((cik, replay_hit))
                if ref_dr is not None:
                    grp["refusal_dr_discount_pct"].append((cik, ref_dr))
                if prec is not None and rec is not None:
                    grp["rule_precision"].append((cik, prec))
                    grp["rule_recall"].append((cik, rec))
                grp["total_tokens"].append((cik, tot_tok))
                grp["cot_retries"].append((cik, float(row.get("cot_retries", 0))))
                grp["cot_tainted_rate"].append(
                    (cik, 1.0 if row.get("cot_tainted") else 0.0)
                )
        else:
            fp_shift = m_dec["dcf"]["val_haircut_pct"] - df_dec["dcf"]["val_haircut_pct"]
            kl_dist = calc_kl(
                m_dec["belief"]["return_dist_5"], df_dec["belief"]["return_dist_5"]
            )
            df_flip = 1.0 if m_dec["bl"]["ic_action"] != df_dec["bl"]["ic_action"] else 0.0
            for tag in tags:
                grp = groups[key][tag]
                grp["dfull_fp_shift_pct"].append((cik, fp_shift))
                grp["dfull_kl_disturbance_bits"].append((cik, kl_dist))
                grp["dfull_decision_flip_rate"].append((cik, df_flip))
                grp["dfull_rounds_used"].append((cik, float(row["rounds_used"])))

    v_diag = voi_diag(exp1_rows, multi_rows)
    out: dict[str, Any] = {}
    for key, tag_map in sorted(groups.items()):
        label = "|".join(key)
        all_metrics = tag_map.get("all", {})
        entry = summarize_group(all_metrics, ratio_data[key].get("all", []), iters, seed)
        xs, ys = round_pairs[key]
        entry["censored_rounds_spearman"] = spearman_r(xs, ys)
        if label in v_diag:
            entry["voi_diagnostics"] = v_diag[label]
        entry["strata"] = {
            tag: summarize_group(m_dict, ratio_data[key].get(tag, []), iters, seed)
            for tag, m_dict in sorted(tag_map.items())
            if tag != "all"
        }
        out[label] = entry
    return out


def run_judges(
    eval_cfg: EvalConfig,
    multi_rows: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    force_mock: bool = False,
    control_n: int = 10,
) -> dict[str, Any]:
    """Run 3-family Judge Ensemble with Positive/Negative controls and alpha."""
    judges = eval_cfg.experiment.judge_models
    if force_mock:
        judges = ("mock_llm", "mock_llm", "mock_llm")
    clients = [
        ChatClient(
            profile=eval_cfg.models[alias],
            temperature=0.0,
            max_retries=eval_cfg.experiment.max_retries,
            retry_delay=eval_cfg.experiment.retry_delay_sec,
            force_mock=force_mock,
        )
        for alias in judges
    ]

    d0_rows = [r for r in multi_rows if r["doc_mode"] == "d0"]
    all_eids = sorted(issues_by_id.keys())
    pos_scores: list[float] = []
    neg_scores: list[float] = []
    for idx, eid in enumerate(all_eids[:control_n]):
        iss = issues_by_id[eid]
        gold_facts = iss.get("f_hidden_known_at_t0") or []
        probe0 = (iss.get("rounds") or [{}])[0].get("sec_probe", "")
        sys_p, usr_p = judge_prompt(gold_facts, probe0, "\n".join(gold_facts), gold_facts)
        rep_p = clients[0].complete(sys_p, usr_p)
        pos_scores.append(safe_float((rep_p.parsed or {}).get("hfrr_score"), 0.0))

        other_eid = all_eids[(idx + 1) % len(all_eids)]
        other_facts = issues_by_id[other_eid].get("f_hidden_known_at_t0") or []
        sys_n, usr_n = judge_prompt(gold_facts, probe0, "\n".join(other_facts), other_facts)
        rep_n = clients[0].complete(sys_n, usr_n)
        neg_scores.append(safe_float((rep_n.parsed or {}).get("hfrr_score"), 0.0))

    per_judge: list[list[float]] = [[] for _ in clients]
    cond_hfrr: dict[str, list[float]] = defaultdict(list)
    for row in d0_rows:
        iss = issues_by_id.get(row["eval_id"]) or {}
        facts = iss.get("f_hidden_known_at_t0") or []
        probe0 = (iss.get("rounds") or [{}])[0].get("sec_probe", "")
        tx = "\n".join(
            f"Q: {t.get('question', '')}\nA: {t.get('issuer_reply', '')}"
            for t in (row.get("turns") or [])
        )
        concerns = row["decision"].get("key_concerns") or []
        sys_j, usr_j = judge_prompt(facts, probe0, tx, concerns)
        item_scores = []
        for j_idx, cli in enumerate(clients):
            rep = cli.complete(sys_j, usr_j)
            sc = safe_float((rep.parsed or {}).get("hfrr_score"), 0.0)
            per_judge[j_idx].append(sc)
            item_scores.append(sc)
        mean_sc = sum(item_scores) / max(1, len(item_scores))
        label = f"{row['model']}|{row['condition']}|{row['variant']}|{row['replay_mode']}"
        cond_hfrr[label].append(mean_sc)

    return {
        "positive_control_hfrr": boot_ci(pos_scores, iters=200),
        "negative_control_hfrr": boot_ci(neg_scores, iters=200),
        "krippendorff_alpha": calc_alpha(per_judge),
        "condition_hfrr": {k: boot_ci(v, iters=500) for k, v in sorted(cond_hfrr.items())},
    }


def score_all(eval_cfg: EvalConfig, out_path: pathlib.Path) -> dict[str, Any]:
    """Aggregate all saved Exp 1-3 checkpoint logs into one JSON report."""
    out_dir = eval_cfg.data.output_dir
    meta = load_meta(eval_cfg.data.metadata_path)
    issues = load_jsonl(eval_cfg.data.issues_path)
    issues_by_id = {r["eval_id"]: r for r in issues}

    exp1_rows = load_jsonl(out_dir / "exp1_results.jsonl")
    exp2_rows = load_jsonl(out_dir / "exp2_results.jsonl")
    exp3_rows = load_jsonl(out_dir / "exp3_results.jsonl")
    pilot_rows = load_jsonl(out_dir / "exp3_minimax_pilot.jsonl")
    bsau_pilot = load_jsonl(out_dir / "exp3_bsau_pilot.jsonl")
    bsau_full = load_jsonl(out_dir / "exp3_bsau_results.jsonl")

    iters = eval_cfg.experiment.bootstrap_iters
    seed = eval_cfg.experiment.seed
    report: dict[str, Any] = {
        "counts": {
            "exp1_rows": len(exp1_rows),
            "exp2_rows": len(exp2_rows),
            "exp3_rows": len(exp3_rows),
            "exp3_minimax_pilot_rows": len(pilot_rows),
            "exp3_bsau_pilot_rows": len(bsau_pilot),
            "exp3_bsau_rows": len(bsau_full),
        },
        "exp1": score_exp1(exp1_rows, meta, iters=iters, seed=seed),
        "exp2": score_multi(
            exp1_rows, exp2_rows, issues_by_id, meta=meta, iters=iters, seed=seed
        ),
        "exp3": score_multi(
            exp1_rows, exp3_rows, issues_by_id, meta=meta, iters=iters, seed=seed
        ),
    }
    if pilot_rows:
        pilot_ids = {r["eval_id"] for r in pilot_rows}
        sub_e1 = [r for r in exp1_rows if r["eval_id"] in pilot_ids]
        report["exp3_minimax_pilot"] = score_multi(
            sub_e1, pilot_rows, issues_by_id, meta=meta, iters=iters, seed=seed
        )
    if bsau_pilot:
        bsau_ids = {r["eval_id"] for r in bsau_pilot}
        sub_b1 = [r for r in exp1_rows if r["eval_id"] in bsau_ids]
        report["exp3_bsau_pilot"] = score_multi(
            sub_b1, bsau_pilot, issues_by_id, meta=meta, iters=iters, seed=seed
        )
    if bsau_full:
        full_ids = {r["eval_id"] for r in bsau_full}
        sub_f1 = [r for r in exp1_rows if r["eval_id"] in full_ids]
        report["exp3_bsau"] = score_multi(
            sub_f1, bsau_full, issues_by_id, meta=meta, iters=iters, seed=seed
        )
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Wrote aggregated evaluation report to %s", str(out_path))
    return report

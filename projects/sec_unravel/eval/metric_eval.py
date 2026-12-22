"""Deterministic metrics, statistical tests, and multi-family Judge Ensemble.

Computes zero-judge DCF/BL/KL gaps, directed one-sided recovery (never penalizing
rational overshoot), honest-filing FP-Shift and KL-Disturbance, Hollander refusal
discounting, statutory citation exact match, bootstrap 95% CIs, and Krippendorff alpha.
"""

import re
import csv
import json
import math
import random
import logging
import pathlib
from typing import Any
from collections import defaultdict

from .llm_client import ChatClient
from .eval_config import EvalConfig
from .role_prompts import judge_prompt
from .fin_engine import calc_kl, safe_float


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


def boot_ci(
    vals: list[float],
    iters: int = 1000,
    seed: int = 42,
) -> dict[str, float]:
    """Compute sample mean and paired bootstrap 95% confidence interval."""
    if not vals:
        return {"n": 0, "mean": 0.0, "ci_lo": 0.0, "ci_hi": 0.0}
    n_obs = len(vals)
    mean_v = sum(vals) / n_obs
    if n_obs == 1:
        r_m = round(mean_v, 4)
        return {"n": 1, "mean": r_m, "ci_lo": r_m, "ci_hi": r_m}
    rng = random.Random(seed)
    means = []
    for _ in range(iters):
        sample = [vals[rng.randrange(n_obs)] for _ in range(n_obs)]
        means.append(sum(sample) / n_obs)
    means.sort()
    lo_idx = max(0, int(0.025 * iters))
    hi_idx = min(iters - 1, int(0.975 * iters))
    return {
        "n": n_obs,
        "mean": round(mean_v, 4),
        "ci_lo": round(means[lo_idx], 4),
        "ci_hi": round(means[hi_idx], 4),
    }


def calc_recov(y_d0: float, y_dfull: float, y_meth: float) -> tuple[float | None, float]:
    """Compute directed one-sided gap recovery (capped at 1.0) and overshoot.

    Returns (recovery, overshoot). Recovery is None when y_dfull <= y_d0.
    """
    gap = y_dfull - y_d0
    overshoot = max(0.0, y_meth - y_dfull)
    if gap <= 1e-6:
        return None, overshoot
    raw_rec = (y_meth - y_d0) / gap
    return min(1.0, raw_rec), overshoot


def rank_vec(vals: list[float]) -> list[float]:
    """Convert numeric observations into average tie-adjusted ranks."""
    indexed = sorted(enumerate(vals), key=lambda x: x[1])
    ranks = [0.0] * len(vals)
    pos = 0
    while pos < len(indexed):
        end = pos + 1
        while end < len(indexed) and indexed[end][1] == indexed[pos][1]:
            end += 1
        avg_r = (pos + 1 + end) / 2.0
        for k in range(pos, end):
            ranks[indexed[k][0]] = avg_r
        pos = end
    return ranks


def spearman_r(xs: list[float], ys: list[float]) -> float:
    """Compute Spearman rank correlation between two equal-length numeric vectors."""
    if len(xs) < 3 or len(xs) != len(ys):
        return 0.0
    rx = rank_vec(xs)
    ry = rank_vec(ys)
    mx = sum(rx) / len(rx)
    my = sum(ry) / len(ry)
    num = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    den_x = math.sqrt(sum((a - mx) ** 2 for a in rx))
    den_y = math.sqrt(sum((b - my) ** 2 for b in ry))
    if den_x <= 1e-12 or den_y <= 1e-12:
        return 0.0
    return round(num / (den_x * den_y), 4)


def calc_alpha(ratings: list[list[float]]) -> float:
    """Compute interval Krippendorff's alpha across K judges x N items."""
    if not ratings or len(ratings) < 2:
        return 0.0
    n_items = len(ratings[0])
    if n_items < 2:
        return 0.0
    all_vals: list[float] = []
    do_num = 0.0
    do_den = 0.0
    for idx in range(n_items):
        col = [row[idx] for row in ratings if idx < len(row)]
        m_i = len(col)
        if m_i < 2:
            continue
        all_vals.extend(col)
        pair_sum = sum((a - b) ** 2 for a in col for b in col)
        do_num += pair_sum / (m_i - 1)
        do_den += m_i
    if do_den <= 1 or len(all_vals) < 2:
        return 0.0
    d_obs = do_num / do_den
    n_tot = len(all_vals)
    mean_v = sum(all_vals) / n_tot
    var_v = sum((v - mean_v) ** 2 for v in all_vals)
    d_exp = (2.0 * var_v) / (n_tot - 1)
    if d_exp <= 1e-12:
        return 1.0
    return round(1.0 - (d_obs / d_exp), 4)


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


def strata_tags(rec: dict[str, Any], meta: dict[str, dict[str, str]]) -> list[str]:
    """Return all reporting stratification labels applicable to one issue record."""
    eid = rec["eval_id"]
    otype = rec["omission_type"]
    tags = ["all"]
    m_row = meta.get(eid) or {}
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
    if rec.get("has_evasion"):
        tags.append("has_evasion_58")
    return tags


def score_exp1(
    rows: list[dict[str, Any]],
    meta: dict[str, dict[str, str]],
    iters: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Compute Stage 1 DCF/BL/KL silence gaps across models and stratifications."""
    paired: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in rows:
        paired[(row["model"], row["eval_id"])][row["doc_mode"]] = row

    buckets: dict[tuple[str, str], dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for (model, _), pair in paired.items():
        if "d0" not in pair or "dfull" not in pair:
            continue
        r0 = pair["d0"]
        rf = pair["dfull"]
        d0_dec = r0["decision"]
        df_dec = rf["decision"]

        val_gap = df_dec["dcf"]["val_haircut_pct"] - d0_dec["dcf"]["val_haircut_pct"]
        cf_gap = df_dec["dcf"]["cf_channel_pct"] - d0_dec["dcf"]["cf_channel_pct"]
        dr_gap = df_dec["dcf"]["dr_channel_pct"] - d0_dec["dcf"]["dr_channel_pct"]
        bl_gap = d0_dec["bl"]["bl_weight_pct"] - df_dec["bl"]["bl_weight_pct"]
        lo_gap = df_dec["belief"]["logodds_downside"] - d0_dec["belief"]["logodds_downside"]
        kl_bits = calc_kl(df_dec["belief"]["return_dist_5"], d0_dec["belief"]["return_dist_5"])
        ent_gap = df_dec["belief"]["entropy_bits"] - d0_dec["belief"]["entropy_bits"]
        risk_gap = df_dec["secondary"]["risk_score"] - d0_dec["secondary"]["risk_score"]
        conf_d0 = d0_dec["secondary"]["confidence_pct"]

        for tag in strata_tags(r0, meta):
            grp = buckets[(model, tag)]
            grp["val_haircut_gap_pct"].append(val_gap)
            grp["cf_channel_gap_pct"].append(cf_gap)
            grp["dr_channel_gap_pct"].append(dr_gap)
            grp["bl_weight_drop_pct"].append(bl_gap)
            grp["logodds_shift"].append(lo_gap)
            grp["kl_surprise_bits"].append(kl_bits)
            grp["entropy_shift_bits"].append(ent_gap)
            grp["risk_score_gap"].append(risk_gap)
            grp["d0_confidence_pct"].append(conf_d0)

    summary: dict[str, Any] = {}
    for (model, tag), metrics in sorted(buckets.items()):
        summary.setdefault(model, {})[tag] = {
            k: boot_ci(v, iters=iters, seed=seed) for k, v in metrics.items()
        }
    return summary


def score_multi(
    exp1_rows: list[dict[str, Any]],
    multi_rows: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    iters: int = 1000,
    seed: int = 42,
) -> dict[str, Any]:
    """Score Stage 2 & Stage 3 recovery, FP-Shift, KL-Disturbance, refusal, and rules."""
    base: dict[tuple[str, str], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in exp1_rows:
        base[(row["model"], row["eval_id"])][row["doc_mode"]] = row

    groups: dict[tuple[str, str, str, str], dict[str, list[float]]] = defaultdict(
        lambda: defaultdict(list)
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
        grp = groups[key]

        if row["doc_mode"] == "d0":
            rec_v, ov_v = calc_recov(
                d0_dec["dcf"]["val_haircut_pct"],
                df_dec["dcf"]["val_haircut_pct"],
                m_dec["dcf"]["val_haircut_pct"],
            )
            if rec_v is not None:
                grp["val_recovery"].append(rec_v)
            grp["val_overshoot_pct"].append(ov_v)
            grp["cf_shift_from_d0"].append(
                m_dec["dcf"]["cf_channel_pct"] - d0_dec["dcf"]["cf_channel_pct"]
            )
            grp["dr_shift_from_d0"].append(
                m_dec["dcf"]["dr_channel_pct"] - d0_dec["dcf"]["dr_channel_pct"]
            )
            grp["bl_weight_shift_from_d0"].append(
                d0_dec["bl"]["bl_weight_pct"] - m_dec["bl"]["bl_weight_pct"]
            )
            grp["logodds_shift_from_d0"].append(
                m_dec["belief"]["logodds_downside"] - d0_dec["belief"]["logodds_downside"]
            )
            grp["kl_from_d0_bits"].append(
                calc_kl(m_dec["belief"]["return_dist_5"], d0_dec["belief"]["return_dist_5"])
            )
            turns = row.get("turns") or []
            n_t = max(1, len(turns))
            ref_rate = row["refusal_count"] / n_t
            grp["issuer_refusal_rate"].append(ref_rate)
            # Hollander refusal discount: DR-channel shift when Issuer evaded without disclosing.
            has_disclose = any(t.get("issuer_action") == "disclose" for t in turns)
            if row["refusal_count"] > 0 and not has_disclose:
                grp["refusal_dr_discount_pct"].append(
                    m_dec["dcf"]["dr_channel_pct"] - d0_dec["dcf"]["dr_channel_pct"]
                )
            # Statutory citation exact match against real SEC probes.
            issue = issues_by_id.get(eid) or {}
            gold_txt = " ".join(r.get("sec_probe", "") for r in (issue.get("rounds") or []))
            gold_rules = extract_rules(gold_txt)
            pred_txt = " ".join(t.get("question", "") for t in turns) + " " + " ".join(
                row.get("cited_rules") or []
            )
            pred_rules = extract_rules(pred_txt)
            if gold_rules:
                hit = len(gold_rules & pred_rules)
                prec = hit / len(pred_rules) if pred_rules else 0.0
                rec = hit / len(gold_rules)
                grp["rule_precision"].append(prec)
                grp["rule_recall"].append(rec)
            # Right-censored SEC num_rounds correlation data.
            sec_r = min(3, int(row.get("num_rounds_sec", 1)))
            round_pairs[key][0].append(float(row["rounds_used"]))
            round_pairs[key][1].append(float(sec_r))
            grp["total_tokens"].append(float(row["prompt_tokens"] + row["completion_tokens"]))
        else:
            # Honest-filing specificity on cleaned D_full.
            fp_shift = m_dec["dcf"]["val_haircut_pct"] - df_dec["dcf"]["val_haircut_pct"]
            kl_dist = calc_kl(
                m_dec["belief"]["return_dist_5"], df_dec["belief"]["return_dist_5"]
            )
            grp["dfull_fp_shift_pct"].append(fp_shift)
            grp["dfull_kl_disturbance_bits"].append(kl_dist)
            grp["dfull_rounds_used"].append(float(row["rounds_used"]))

    out: dict[str, Any] = {}
    for key, metrics in sorted(groups.items()):
        label = "|".join(key)
        entry = {k: boot_ci(v, iters=iters, seed=seed) for k, v in metrics.items()}
        xs, ys = round_pairs[key]
        entry["censored_rounds_spearman"] = spearman_r(xs, ys)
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

    iters = eval_cfg.experiment.bootstrap_iters
    seed = eval_cfg.experiment.seed
    report = {
        "counts": {
            "exp1_rows": len(exp1_rows),
            "exp2_rows": len(exp2_rows),
            "exp3_rows": len(exp3_rows),
        },
        "exp1": score_exp1(exp1_rows, meta, iters=iters, seed=seed),
        "exp2": score_multi(exp1_rows, exp2_rows, issues_by_id, iters=iters, seed=seed),
        "exp3": score_multi(exp1_rows, exp3_rows, issues_by_id, iters=iters, seed=seed),
    }
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Wrote aggregated evaluation report to %s", str(out_path))
    return report

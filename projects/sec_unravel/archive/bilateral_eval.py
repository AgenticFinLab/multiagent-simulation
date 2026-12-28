"""Bilateral valuation error, subset recovery, ex-ante VoI diagnostics, and sampling.

Supplements metric_eval with overall absolute valuation error (MAE), bad-news and
benign-clarification subset recovery, complete-filing false-evasion rates, Round-1
Minimax VoI ROC-AUC / Spearman diagnostics, and deterministic 4x5 pilot sampling.
"""

from typing import Any
from collections import defaultdict

from .stat_utils import spearman_r


def roc_auc(pos_vals: list[float], neg_vals: list[float]) -> float:
    """Compute tie-adjusted Mann-Whitney U ROC-AUC between positive and negative sets."""
    if not pos_vals or not neg_vals:
        return 0.5
    wins = 0.0
    for pos in pos_vals:
        for neg in neg_vals:
            if pos > neg:
                wins += 1.0
            elif pos == neg:
                wins += 0.5
    return round(wins / (len(pos_vals) * len(neg_vals)), 4)


def calc_birecov(
    y_d0: float,
    y_dfull: float,
    y_meth: float,
    min_gap: float = 5.0,
) -> tuple[str, float | None]:
    """Compute clipped bilateral subset recovery on bad-news and benign subsets."""
    gap = y_dfull - y_d0
    if gap >= min_gap:
        rec = max(-1.0, min(1.0, (y_meth - y_d0) / gap))
        return "bad_news", rec
    if gap <= -min_gap:
        rec = max(-1.0, min(1.0, (y_meth - y_d0) / gap))
        return "benign_clarif", rec
    return "neutral_mid", None


def add_exp1(
    grp: dict[str, list[tuple[str, float]]],
    cik: str,
    val_gap: float,
) -> None:
    """Record bilateral MAE and bad-news/benign-clarification rates in Stage 1."""
    abs_gap = abs(val_gap)
    grp["abs_val_error_pct"].append((cik, abs_gap))
    grp["bad_news_5pp_rate"].append((cik, 1.0 if val_gap >= 5.0 else 0.0))
    grp["benign_clarif_5pp_rate"].append((cik, 1.0 if val_gap <= -5.0 else 0.0))
    if val_gap >= 5.0:
        grp["bad_news_abs_gap_pct"].append((cik, abs_gap))
    elif val_gap <= -5.0:
        grp["benign_clarif_abs_gap_pct"].append((cik, abs_gap))


def add_multi(
    grp: dict[str, list[tuple[str, float]]],
    cik: str,
    y0: float,
    yf: float,
    ym: float,
    row: dict[str, Any],
) -> None:
    """Record bilateral MAE, subset recovery, false-evasion rate, and VoI/rho stats."""
    led = row.get("ledger") or {}
    ev_flag = 1.0 if int(led.get("num_evaded_final", 0)) > 0 else 0.0

    if row["doc_mode"] == "d0":
        abs_err = abs(ym - yf)
        base_err = abs(y0 - yf)
        has_nov = 1.0 if any(
            bool(t.get("has_novel_fact")) for t in (row.get("turns") or [])
        ) else 0.0
        reused = 1.0 if bool(led.get("reused_r0_anchor")) else 0.0
        grp["abs_val_error_pct"].append((cik, abs_err))
        grp["d0_baseline_mae_pct"].append((cik, base_err))
        grp["abs_val_error_reduction_pct"].append((cik, base_err - abs_err))
        grp["verified_evasion_rate"].append((cik, ev_flag))
        grp["novel_fact_rate"].append((cik, has_nov))
        grp["anchor_reuse_rate"].append((cik, reused))

        kind, b_rec = calc_birecov(y0, yf, ym, min_gap=5.0)
        if kind == "bad_news" and b_rec is not None:
            grp["bad_news_recovery"].append((cik, b_rec))
            grp["bad_news_mae_pct"].append((cik, abs_err))
            grp["bad_news_d0_mae_pct"].append((cik, base_err))
        elif kind == "benign_clarif" and b_rec is not None:
            grp["benign_clarif_recovery"].append((cik, b_rec))
            grp["benign_clarif_mae_pct"].append((cik, abs_err))
            grp["benign_clarif_d0_mae_pct"].append((cik, base_err))

        if "r1_max_voi" in led:
            grp["d0_r1_max_voi"].append((cik, float(led["r1_max_voi"])))
        rhos = [float(t["rho"]) for t in (row.get("turns") or []) if "rho" in t]
        if rhos:
            grp["mean_turn_rho"].append((cik, sum(rhos) / len(rhos)))
    else:
        fp_shift = ym - yf
        early_st = 1.0 if int(row.get("rounds_used", 0)) == 0 else 0.0
        has_nov = 1.0 if any(
            bool(t.get("has_novel_fact")) for t in (row.get("turns") or [])
        ) else 0.0
        reused = 1.0 if bool(led.get("reused_r0_anchor")) else 0.0
        zero_sh = 1.0 if abs(fp_shift) < 1e-6 else 0.0
        grp["dfull_abs_shift_pct"].append((cik, abs(fp_shift)))
        grp["dfull_false_evasion_rate"].append((cik, ev_flag))
        grp["dfull_early_stop_rate"].append((cik, early_st))
        grp["dfull_false_novel_rate"].append((cik, has_nov))
        grp["dfull_anchor_reuse_rate"].append((cik, reused))
        grp["dfull_zero_shift_rate"].append((cik, zero_sh))
        if "r1_max_voi" in led:
            grp["dfull_r1_max_voi"].append((cik, float(led["r1_max_voi"])))


def voi_diag(
    exp1_rows: list[dict[str, Any]],
    multi_rows: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Compute Round-1 VoI ROC-AUC (d0 vs dfull) and Spearman r vs true distortion."""
    base: dict[tuple[str, str], dict[str, float]] = defaultdict(dict)
    for row in exp1_rows:
        key = (row["model"], row["eval_id"])
        base[key][row["doc_mode"]] = float(row["decision"]["dcf"]["val_haircut_pct"])

    voi_by_mode: dict[tuple[str, str, str], dict[str, dict[str, float]]] = defaultdict(
        lambda: defaultdict(dict)
    )
    for row in multi_rows:
        if row.get("replay_mode") != "sim":
            continue
        led = row.get("ledger") or {}
        if "r1_max_voi" not in led:
            continue
        gkey = (row["model"], row["condition"], row["variant"])
        voi_by_mode[gkey][row["eval_id"]][row["doc_mode"]] = float(led["r1_max_voi"])

    out: dict[str, dict[str, Any]] = {}
    for (model, cond, var), eid_map in voi_by_mode.items():
        d0_vois: list[float] = []
        df_vois: list[float] = []
        distortions: list[float] = []
        for eid, m_dict in sorted(eid_map.items()):
            bpair = base.get((model, eid)) or {}
            if "d0" in m_dict and "dfull" in m_dict:
                d0_vois.append(m_dict["d0"])
                df_vois.append(m_dict["dfull"])
                if "d0" in bpair and "dfull" in bpair:
                    distortions.append(abs(bpair["dfull"] - bpair["d0"]))
        if d0_vois and df_vois:
            label = f"{model}|{cond}|{var}|sim"
            out[label] = {
                "n_paired": len(d0_vois),
                "d0_voi_mean": round(sum(d0_vois) / len(d0_vois), 5),
                "dfull_voi_mean": round(sum(df_vois) / len(df_vois), 5),
                "voi_d0_vs_dfull_roc_auc": roc_auc(d0_vois, df_vois),
                "voi_vs_distortion_spearman": (
                    spearman_r(d0_vois, distortions)
                    if len(distortions) == len(d0_vois)
                    else 0.0
                ),
            }
    return out


def pick_quant(cands: list[tuple[float, str]], count: int = 5) -> list[str]:
    """Pick evenly spaced quantile-median items from a sorted (metric, eval_id) list."""
    if len(cands) <= count:
        return [eid for _, eid in cands]
    total = len(cands)
    return [cands[int((2 * idx + 1) * total / (2 * count))][1] for idx in range(count)]


def select_pilot(
    issues: list[dict[str, Any]],
    exp1_rows: list[dict[str, Any]],
    exp3_rows: list[dict[str, Any]],
    model_alias: str = "deepseek_v41_flash",
) -> dict[str, list[str]]:
    """Select 20 disjoint stratified pilot cases (4 categories x 5 issues each)."""
    e1: dict[tuple[str, str], float] = {}
    for row in exp1_rows:
        if row["model"] == model_alias:
            e1[(row["eval_id"], row["doc_mode"])] = float(
                row["decision"]["dcf"]["val_haircut_pct"]
            )

    u3: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in exp3_rows:
        if row["model"] == model_alias and row["condition"] == "unravel_full":
            u3[(row["eval_id"], row["doc_mode"], row["replay_mode"])] = row

    all_ids = sorted(r["eval_id"] for r in issues)

    # Category 3: Top 5 worst complete-filing false-evasion FP cases from old Stage 3.
    fp_cands: list[tuple[float, str]] = []
    for eid in all_ids:
        r_df = u3.get((eid, "dfull", "sim"))
        if r_df and (eid, "dfull") in e1:
            n_ev = int((r_df.get("ledger") or {}).get("num_evaded_final", 0))
            if n_ev > 0:
                ym = float(r_df["decision"]["dcf"]["val_haircut_pct"])
                fp_cands.append((ym - e1[(eid, "dfull")], eid))
    fp_cands.sort(reverse=True)
    s3_fp = [eid for _, eid in fp_cands[:5]]
    used = set(s3_fp)

    # Category 4: 5 quantile-spaced verified Round-1 historical evasion replay cases.
    ev_cands: list[tuple[float, str]] = []
    for eid in all_ids:
        if eid in used or (eid, "d0") not in e1 or (eid, "dfull") not in e1:
            continue
        r_ev = u3.get((eid, "d0", "real_r1_evasion"))
        if r_ev and r_ev.get("replay_applied"):
            ev_cands.append((e1[(eid, "dfull")] - e1[(eid, "d0")], eid))
    ev_cands.sort()
    s4_ev = pick_quant(ev_cands, 5)
    used.update(s4_ev)

    # Category 1: 5 quantile-spaced substantive bad-news omissions (gap >= +5.0 pp).
    bad_cands: list[tuple[float, str]] = []
    for eid in all_ids:
        if eid in used or (eid, "d0") not in e1 or (eid, "dfull") not in e1:
            continue
        gap = e1[(eid, "dfull")] - e1[(eid, "d0")]
        if gap >= 5.0:
            bad_cands.append((gap, eid))
    bad_cands.sort()
    s1_bad = pick_quant(bad_cands, 5)
    used.update(s1_bad)

    # Category 2: 5 quantile-spaced benign boundary clarifications (gap <= -5.0 pp).
    ben_cands: list[tuple[float, str]] = []
    for eid in all_ids:
        if eid in used or (eid, "d0") not in e1 or (eid, "dfull") not in e1:
            continue
        gap = e1[(eid, "dfull")] - e1[(eid, "d0")]
        if gap <= -5.0:
            ben_cands.append((gap, eid))
    ben_cands.sort()
    s2_ben = pick_quant(ben_cands, 5)
    used.update(s2_ben)

    return {
        "s1_bad_news": s1_bad,
        "s2_benign_clarif": s2_ben,
        "s3_dfull_fp": s3_fp,
        "s4_real_evasion": s4_ev,
        "all_20": s1_bad + s2_ben + s3_fp + s4_ev,
    }

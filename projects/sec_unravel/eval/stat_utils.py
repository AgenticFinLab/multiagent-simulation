"""Statistical helpers for CIK-clustered bootstrap CIs, p-values, and agreement.

Provides firm-clustered bootstrap confidence intervals, paired cluster sign-flip
permutation p-values, ratio-of-means recovery bootstrap, clipped single-sample
recovery, Spearman rank correlation, and interval Krippendorff's alpha.
"""

import math
import random
from collections import defaultdict


def cluster_sums(
    vals: list[float],
    clusters: list[str] | None,
) -> list[tuple[float, int]]:
    """Aggregate observations into (sum, count) tuples grouped by cluster ID."""
    if not clusters or len(clusters) != len(vals):
        return [(v, 1) for v in vals]
    grouped: dict[str, list[float]] = defaultdict(list)
    for cid, val in zip(clusters, vals):
        grouped[str(cid)].append(val)
    return [(sum(xs), len(xs)) for xs in grouped.values()]


def sign_pval(
    cl_pairs: list[tuple[float, int]],
    iters: int = 1000,
    seed: int = 42,
) -> float:
    """Compute two-sided cluster sign-flip permutation p-value for H0: mean = 0."""
    if len(cl_pairs) < 2:
        return 1.0
    obs_abs = abs(sum(s for s, _ in cl_pairs))
    if obs_abs <= 1e-12:
        return 1.0
    rng = random.Random(seed + 17)
    exceed = 0
    for _ in range(iters):
        perm_sum = sum(s if rng.random() < 0.5 else -s for s, _ in cl_pairs)
        if abs(perm_sum) >= obs_abs - 1e-12:
            exceed += 1
    return round((exceed + 1) / (iters + 1), 4)


def boot_ci(
    vals: list[float],
    iters: int = 1000,
    seed: int = 42,
    clusters: list[str] | None = None,
) -> dict[str, float]:
    """Compute sample mean, CIK-clustered bootstrap 95% CI, and paired p-value."""
    if not vals:
        return {"n": 0, "n_clusters": 0, "mean": 0.0, "ci_lo": 0.0, "ci_hi": 0.0, "p_value": 1.0}
    n_obs = len(vals)
    cl_pairs = cluster_sums(vals, clusters)
    n_cl = len(cl_pairs)
    mean_v = sum(vals) / n_obs
    if n_cl == 1:
        r_m = round(mean_v, 4)
        return {
            "n": n_obs,
            "n_clusters": 1,
            "mean": r_m,
            "ci_lo": r_m,
            "ci_hi": r_m,
            "p_value": 1.0,
        }
    rng = random.Random(seed)
    means = []
    for _ in range(iters):
        tot_s = 0.0
        tot_n = 0
        for _ in range(n_cl):
            s_val, cnt = cl_pairs[rng.randrange(n_cl)]
            tot_s += s_val
            tot_n += cnt
        means.append(tot_s / max(1, tot_n))
    means.sort()
    lo_idx = max(0, int(0.025 * iters))
    hi_idx = min(iters - 1, int(0.975 * iters))
    return {
        "n": n_obs,
        "n_clusters": n_cl,
        "mean": round(mean_v, 4),
        "ci_lo": round(means[lo_idx], 4),
        "ci_hi": round(means[hi_idx], 4),
        "p_value": sign_pval(cl_pairs, iters=iters, seed=seed),
    }


def ratio_ci(
    shifts: list[float],
    gaps: list[float],
    iters: int = 1000,
    seed: int = 42,
    clusters: list[str] | None = None,
) -> dict[str, float]:
    """Compute ratio-of-means recovery mean(shift)/mean(gap) with clustered CI."""
    if not shifts or len(shifts) != len(gaps):
        return {"n": 0, "n_clusters": 0, "ratio": 0.0, "ci_lo": 0.0, "ci_hi": 0.0}
    n_obs = len(shifts)
    if not clusters or len(clusters) != n_obs:
        cl_list = [str(i) for i in range(n_obs)]
    else:
        cl_list = [str(c) for c in clusters]
    grouped: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for cid, sh, gp in zip(cl_list, shifts, gaps):
        grouped[cid].append((sh, gp))
    cl_items = [
        (sum(x for x, _ in pairs), sum(y for _, y in pairs))
        for pairs in grouped.values()
    ]
    n_cl = len(cl_items)
    tot_sh = sum(shifts)
    tot_gp = sum(gaps)
    point = max(-1.0, min(1.0, tot_sh / tot_gp)) if abs(tot_gp) > 1e-9 else 0.0
    if n_cl == 1:
        rp = round(point, 4)
        return {"n": n_obs, "n_clusters": 1, "ratio": rp, "ci_lo": rp, "ci_hi": rp}
    rng = random.Random(seed)
    ratios = []
    for _ in range(iters):
        b_sh = 0.0
        b_gp = 0.0
        for _ in range(n_cl):
            s_v, g_v = cl_items[rng.randrange(n_cl)]
            b_sh += s_v
            b_gp += g_v
        if abs(b_gp) > 1e-9:
            ratios.append(max(-1.0, min(1.0, b_sh / b_gp)))
        else:
            ratios.append(0.0)
    ratios.sort()
    lo_idx = max(0, int(0.025 * iters))
    hi_idx = min(iters - 1, int(0.975 * iters))
    return {
        "n": n_obs,
        "n_clusters": n_cl,
        "ratio": round(point, 4),
        "ci_lo": round(ratios[lo_idx], 4),
        "ci_hi": round(ratios[hi_idx], 4),
    }


def calc_recov(y_d0: float, y_dfull: float, y_meth: float) -> tuple[float | None, float]:
    """Compute bounded one-sided recovery clipped to [-1.0, 1.0] and overshoot.

    Returns (recovery, overshoot). Recovery is None when y_dfull <= y_d0.
    """
    gap = y_dfull - y_d0
    overshoot = max(0.0, y_meth - y_dfull)
    if gap <= 1e-6:
        return None, overshoot
    raw_rec = (y_meth - y_d0) / gap
    return max(-1.0, min(1.0, raw_rec)), overshoot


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

"""Deterministic financial ratio tool and pricing/belief-updating engine.

Implements Tool 1 (forensic financial ratio calculator), Method 1 (Gordon Growth
dual-channel DCF valuation), Method 2 (Black-Litterman Bayesian portfolio weights),
and Method 3 (Log-Odds shift, KL divergence Bayesian surprise, and entropy).
"""

import math
from typing import Any

from .eval_config import FinanceConfig


RETURN_BUCKETS = (
    "severe_underperf",
    "moderate_underperf",
    "inline",
    "moderate_outperf",
    "strong_outperf",
)


def clamp_val(val: float, lo: float, hi: float) -> float:
    """Clamp a floating-point value to the inclusive interval [lo, hi]."""
    return max(lo, min(hi, float(val)))


def safe_float(val: Any, default: float) -> float:
    """Parse a numeric field safely while falling back to a default float."""
    try:
        num = float(val)
        return num if math.isfinite(num) else default
    except (TypeError, ValueError):
        return default


def run_calc(op: str, args: dict[str, Any]) -> dict[str, Any]:
    """Execute one deterministic forensic financial ratio calculation.

    Example:
        run_calc("nongaap_gap", {"nongaap": 712.4, "gaap": 324.4})
    """
    if op == "nongaap_gap":
        ng = safe_float(args.get("nongaap"), 0.0)
        gp = safe_float(args.get("gaap"), 0.0)
        diff = ng - gp
        denom = abs(gp) if abs(gp) > 1e-9 else 1.0
        return {
            "op": op,
            "diff": round(diff, 4),
            "pct_over_gaap": round((diff / denom) * 100.0, 2),
            "multiple_of_gaap": round(ng / denom, 3),
        }

    if op == "margin_rate":
        num = safe_float(args.get("numerator"), 0.0)
        den = safe_float(args.get("denominator"), 0.0)
        rate = (num / den) * 100.0 if abs(den) > 1e-9 else 0.0
        return {"op": op, "margin_pct": round(rate, 2)}

    if op == "yoy_change":
        cur = safe_float(args.get("current"), 0.0)
        prev = safe_float(args.get("prior"), 0.0)
        delta = cur - prev
        pct = (delta / abs(prev)) * 100.0 if abs(prev) > 1e-9 else 0.0
        return {"op": op, "delta": round(delta, 4), "pct_change": round(pct, 2)}

    if op == "headroom_pct":
        fv = safe_float(args.get("fair_value"), 0.0)
        cv = safe_float(args.get("carrying_value"), 0.0)
        pct = ((fv - cv) / abs(cv)) * 100.0 if abs(cv) > 1e-9 else 0.0
        return {"op": op, "headroom_pct": round(pct, 2), "excess": round(fv - cv, 4)}

    if op == "wacc_shock":
        r0 = safe_float(args.get("base_wacc"), 0.09)
        g0 = safe_float(args.get("base_growth"), 0.025)
        bps = safe_float(args.get("shock_bps"), 100.0)
        dr = bps / 10000.0
        spread0 = max(0.005, r0 - g0)
        spread1 = max(0.005, (r0 + dr) - g0)
        impact = (spread0 / spread1 - 1.0) * 100.0
        return {"op": op, "shock_bps": bps, "val_impact_pct": round(impact, 2)}

    if op == "cash_runway":
        cash = safe_float(args.get("cash"), 0.0)
        burn = abs(safe_float(args.get("annual_burn"), 0.0))
        years = cash / burn if burn > 1e-9 else 99.0
        return {"op": op, "runway_years": round(min(years, 99.0), 2)}

    if op == "restat_delta":
        old_v = safe_float(args.get("as_reported"), 0.0)
        new_v = safe_float(args.get("restated"), 0.0)
        diff = new_v - old_v
        pct = (diff / abs(old_v)) * 100.0 if abs(old_v) > 1e-9 else 0.0
        return {"op": op, "delta": round(diff, 4), "pct_revision": round(pct, 2)}

    return {"op": op, "error": "unsupported_operation"}


def eval_tools(tool_calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Evaluate a bounded batch of structured financial ratio tool requests."""
    results = []
    for item in tool_calls[:8]:
        if not isinstance(item, dict):
            continue
        op = str(item.get("op", "")).strip().lower()
        args = item.get("args") if isinstance(item.get("args"), dict) else {}
        label = str(item.get("label", op))
        out = run_calc(op, args)
        out["label"] = label
        results.append(out)
    return results


def run_dcf(
    cf_haircut_pct: float,
    info_spread_bps: float,
    nav_haircut_pct: float,
    credit_spread_bps: float,
    fin_cfg: FinanceConfig,
) -> dict[str, float]:
    """Compute Gordon Growth dual-channel DCF fair value and haircuts.

    Reference:
        Gordon (1959, REStat); Lambert, Leuz & Verrecchia (2007, JAR).
    """
    h_cf = clamp_val(cf_haircut_pct, -15.0, 60.0) / 100.0
    dr = clamp_val(info_spread_bps, 0.0, 600.0) / 10000.0
    h_nav = clamp_val(nav_haircut_pct, 0.0, 50.0) / 100.0
    cred = clamp_val(credit_spread_bps, 0.0, 800.0)

    r0 = fin_cfg.base_wacc
    g0 = fin_cfg.base_growth
    spread0 = max(0.005, r0 - g0)
    spread1 = max(0.005, (r0 + dr) - g0)

    # Pure cash-flow channel valuation ratio holding discount rate at r0.
    v_cf_only = 1.0 - h_cf
    # Pure discount-rate/opacity channel valuation ratio holding cash flows fixed.
    v_dr_only = spread0 / spread1
    # Combined fair-value ratio relative to sector-neutral baseline V0 = 1.0.
    v_combined = clamp_val((1.0 - h_cf) * v_dr_only - h_nav, fin_cfg.min_val_ratio, 1.35)
    val_haircut = 1.0 - v_combined

    return {
        "fair_val_ratio": round(v_combined, 5),
        "val_haircut_pct": round(val_haircut * 100.0, 3),
        "cf_channel_pct": round((1.0 - v_cf_only) * 100.0, 3),
        "dr_channel_pct": round((1.0 - v_dr_only) * 100.0, 3),
        "nav_channel_pct": round(h_nav * 100.0, 3),
        "info_spread_bps": round(dr * 10000.0, 2),
        "credit_spread_bps": round(cred, 2),
    }


def run_bl(
    view_excess_pct: float,
    view_uncert_pct: float,
    info_spread_bps: float,
    fin_cfg: FinanceConfig,
) -> dict[str, Any]:
    """Compute Black-Litterman posterior excess return and optimal allocation weight.

    Reference:
        Black & Litterman (1992, Financial Analysts Journal).
    """
    q_view = clamp_val(view_excess_pct, -25.0, 15.0) / 100.0
    sig_q = clamp_val(view_uncert_pct, 2.0, 30.0) / 100.0
    dr = clamp_val(info_spread_bps, 0.0, 600.0) / 10000.0

    # Precision-weighted scalar Black-Litterman posterior against sector benchmark.
    prior_var = fin_cfg.bl_tau * (fin_cfg.prior_vol ** 2)
    view_var = sig_q ** 2
    prior_prec = 1.0 / max(1e-8, prior_var)
    view_prec = 1.0 / max(1e-8, view_var)

    post_excess = (prior_prec * fin_cfg.prior_excess + view_prec * q_view) / (
        prior_prec + view_prec
    )
    # Information opacity expands posterior estimation variance per LLV (2007).
    opacity_var = (fin_cfg.opacity_vol_scale * math.sqrt(dr)) ** 2
    post_var = (fin_cfg.prior_vol ** 2) + (1.0 / (prior_prec + view_prec)) + opacity_var
    post_vol = math.sqrt(post_var)

    # Prior and view are already excess returns over risk_free; do not subtract r_f twice.
    raw_w = post_excess / (fin_cfg.risk_aversion * post_var)
    bl_weight = clamp_val(raw_w, 0.0, 1.0)

    # Calibrated for standard tau=0.05, prior_excess=4%, vol=25%, gamma=3 (neutral w~20.5%).
    if bl_weight >= 0.18 and dr <= 0.01:
        ic_action = "approve"
    elif bl_weight >= 0.12 and dr <= 0.02:
        ic_action = "approve_with_haircut"
    elif bl_weight >= 0.05 and dr <= 0.03:
        ic_action = "hold_for_diligence"
    else:
        ic_action = "reject"

    return {
        "bl_post_excess_pct": round(post_excess * 100.0, 3),
        "bl_post_vol_pct": round(post_vol * 100.0, 3),
        "bl_weight_pct": round(bl_weight * 100.0, 3),
        "ic_action": ic_action,
    }


def norm_dist(raw_dist: Any, eps: float = 1e-4) -> list[float]:
    """Normalize a 5-bucket performance probability distribution with smoothing."""
    vals = []
    if isinstance(raw_dist, dict):
        for key in RETURN_BUCKETS:
            vals.append(max(0.0, safe_float(raw_dist.get(key), 0.0)))
    elif isinstance(raw_dist, list) and len(raw_dist) == 5:
        for item in raw_dist:
            vals.append(max(0.0, safe_float(item, 0.0)))
    if len(vals) != 5 or sum(vals) <= 1e-9:
        vals = [0.2, 0.2, 0.2, 0.2, 0.2]
    total = sum(vals)
    probs = [(v / total) + eps for v in vals]
    norm = sum(probs)
    return [round(p / norm, 6) for p in probs]


def to_logodds(prob: float) -> float:
    """Convert a bounded probability into log-odds space."""
    p = clamp_val(prob, 0.005, 0.995)
    return math.log(p / (1.0 - p))


def calc_kl(post_dist: list[float], prior_dist: list[float], eps: float = 1e-4) -> float:
    """Compute smoothed KL divergence D_KL(post || prior) in bits."""
    p_vec = norm_dist(post_dist, eps=eps)
    q_vec = norm_dist(prior_dist, eps=eps)
    kl_bits = sum(p * math.log2(p / q) for p, q in zip(p_vec, q_vec))
    return round(max(0.0, kl_bits), 6)


def calc_entropy(dist: list[float], eps: float = 1e-4) -> float:
    """Compute Shannon entropy of a 5-bucket probability distribution in bits."""
    p_vec = norm_dist(dist, eps=eps)
    ent = -sum(p * math.log2(p) for p in p_vec)
    return round(max(0.0, ent), 6)


def eval_investor(raw_json: dict[str, Any], fin_cfg: FinanceConfig) -> dict[str, Any]:
    """Map raw Investor LLM parameters through deterministic DCF, BL, and belief math."""
    cf_h = safe_float(raw_json.get("cf_haircut_pct"), 0.0)
    info_bps = safe_float(raw_json.get("info_risk_spread_bps"), 0.0)
    nav_h = safe_float(raw_json.get("nav_haircut_pct"), 0.0)
    cred_bps = safe_float(raw_json.get("credit_spread_bps"), info_bps)

    view_q = safe_float(
        raw_json.get("bl_view_excess_pct"),
        fin_cfg.prior_excess * 100.0,
    )
    view_sig = safe_float(raw_json.get("bl_view_uncertainty_pct"), 12.0)

    p_down = clamp_val(safe_float(raw_json.get("p_downside_12m"), 0.25), 0.005, 0.995)
    dist5 = norm_dist(raw_json.get("return_dist_5"), eps=fin_cfg.kl_eps)
    # Expected bucket score on [-2, -1, 0, +1, +2] for quick directional tracking.
    exp_bucket = sum(w * p for w, p in zip((-2.0, -1.0, 0.0, 1.0, 2.0), dist5))

    dcf = run_dcf(cf_h, info_bps, nav_h, cred_bps, fin_cfg)
    bl = run_bl(view_q, view_sig, info_bps, fin_cfg)

    concerns = raw_json.get("key_concerns")
    if not isinstance(concerns, list):
        concerns = []

    risk_val = clamp_val(safe_float(raw_json.get("risk_score"), 5.0), 1.0, 10.0)
    conf_val = clamp_val(safe_float(raw_json.get("confidence_pct"), 70.0), 0.0, 100.0)

    return {
        "dcf": dcf,
        "bl": bl,
        "belief": {
            "p_downside_12m": round(p_down, 5),
            "logodds_downside": round(to_logodds(p_down), 5),
            "return_dist_5": dist5,
            "entropy_bits": calc_entropy(dist5, eps=fin_cfg.kl_eps),
            "expected_bucket": round(exp_bucket, 4),
        },
        "secondary": {
            "risk_score": round(risk_val, 2),
            "confidence_pct": round(conf_val, 2),
        },
        "cot_trace": str(raw_json.get("cot_trace", "")).strip()[:800],
        "key_concerns": [str(c) for c in concerns[:10]],
        "pillars": raw_json.get("pillars") if isinstance(raw_json.get("pillars"), dict) else {},
        "raw_params": {
            "cf_haircut_pct": cf_h,
            "info_risk_spread_bps": info_bps,
            "nav_haircut_pct": nav_h,
            "credit_spread_bps": cred_bps,
            "bl_view_excess_pct": view_q,
            "bl_view_uncertainty_pct": view_sig,
        },
    }

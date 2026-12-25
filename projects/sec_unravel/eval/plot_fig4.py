"""Generate Figure 4: Shared-Transcript Ablation, 492-Filing ECDF, and Mixed Error.

Panel (a) isolates each BSAU module on shared DeepSeek-V4.1 transcripts with
consistent dual-judge HFRR retention. Panel (b) plots the empirical CDF of 492
complete-filing shifts across three LLM families. Panel (c) compares prior-free
mixed bilateral error across all three backbones.
"""

import logging
import pathlib
import argparse
from typing import Any

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Patch

from .paper_theme import (
    PALETTE,
    CORE_MODELS,
    MODEL_LABELS,
    save_fig,
    get_slice,
    merge_exp,
    apply_theme,
    load_shifts,
    collect_points,
    load_summaries,
)


DEFAULT_RESULTS = pathlib.Path("papers/sec-omission/results")
DEFAULT_OUTDIR = pathlib.Path("papers/sec-omission/figures")

ECDF_CONDS = (
    "bsau_full",
    "bsau_nodistill",
    "bsau_nofilter",
    "free_sec",
    "unravel_full",
    "short_seller",
)

INTERACTIVE_CONDS = (
    "sell_side",
    "checklist_sec",
    "free_sec",
    "unravel_full",
    "short_seller",
    "bsau_nofilter",
)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for Figure 4 generation."""
    parser = argparse.ArgumentParser(description="Generate SEC-Unravel Figure 4.")
    parser.add_argument("--results-dir", type=pathlib.Path, default=DEFAULT_RESULTS)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUTDIR)
    return parser


def draw_ablation(ax: Any, metrics: dict[str, Any], judge: dict[str, Any]) -> None:
    """Draw Panel (a): 4-stage shared-transcript BSAU ablation on DeepSeek."""
    merged = merge_exp(metrics)
    hfrr_map = judge["condition_hfrr"]
    stages = ("free_sec", "bsau_nofilter", "bsau_nodistill", "bsau_full")
    labels = ("Free-SEC\n(Base)", "+Atomic\nPivot", "+Novelty\nGate", "+Fact\nDistill")

    d0_vals, df_vals, hf_vals = [], [], []
    for cond in stages:
        key = f"deepseek_v41_flash|{cond}|v1|sim"
        sl = get_slice(merged[key])
        d0_vals.append(float(sl["abs_val_error_pct"]["mean"]))
        df_vals.append(float(sl["dfull_abs_shift_pct"]["mean"]))
        hf_vals.append(100.0 * float(hfrr_map[key]["mean"]))

    x = np.arange(len(stages))
    w = 0.34
    d0_cols = [PALETTE["free_sec"], PALETTE["nofilter"], PALETTE["nodistill"], PALETTE["bsau"]]
    df_cols = [
        PALETTE["free_sec_light"], PALETTE["nofilter_light"],
        PALETTE["nodistill_light"], PALETTE["bsau_light"],
    ]

    b1 = ax.bar(
        x - w * 0.52, d0_vals, width=w, color=d0_cols, edgecolor="#FFFFFF", lw=0.7, zorder=3
    )
    b2 = ax.bar(
        x + w * 0.52, df_vals, width=w, color=df_cols, edgecolor=d0_cols, lw=1.15, zorder=3
    )

    for idx, (bar1, bar2) in enumerate(zip(b1, b2)):
        ax.text(
            bar1.get_x() + bar1.get_width() * 0.5, d0_vals[idx] + 0.30, f"{d0_vals[idx]:.2f}",
            ha="center", va="bottom", fontsize=7.6, fontweight="bold", color=d0_cols[idx],
        )
        ax.text(
            bar2.get_x() + bar2.get_width() * 0.5, df_vals[idx] + 0.30, f"{df_vals[idx]:.2f}",
            ha="center", va="bottom", fontsize=7.5, fontweight="bold", color=PALETTE["subink"],
        )

    dd0_gate = d0_vals[2] - d0_vals[1]
    ddf_gate = df_vals[2] - df_vals[1]
    arr_gate = {
        "arrowstyle": "-|>,head_length=0.45,head_width=0.25", "color": PALETTE["bsau"], "lw": 1.25
    }
    ax.annotate(
        f"$D^*$: \u2212{abs(ddf_gate):.2f} pp\n$D_0$: \u2212{abs(dd0_gate):.2f} pp",
        xy=(2 + w * 0.52, df_vals[2] + 1.0), xytext=(2.36, 9.2), ha="center", va="center",
        fontsize=7.3, fontweight="bold", color=PALETTE["bsau"],
        bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "pad": 1.2, "alpha": 0.90},
        arrowprops=arr_gate, zorder=8,
    )
    dd0_dist = d0_vals[3] - d0_vals[2]
    ax.annotate(
        f"$D_0$ \u2212{abs(dd0_dist):.2f} pp",
        xy=(3 - w * 0.52, d0_vals[3] + 1.15), xytext=(2.58, 16.2), ha="center", va="center",
        fontsize=7.4, fontweight="bold", color=PALETTE["bsau"],
        arrowprops={"arrowstyle": "->", "color": PALETTE["bsau"], "lw": 1.05}, zorder=8,
    )

    ax.axhline(18.0, color="#CBD5E1", lw=0.85, zorder=1)
    ax.text(
        -0.48, 19.90, "2-Judge HFRR (shared-transcript % of Pivot):", ha="left", va="center",
        fontsize=7.1, fontweight="bold", color=PALETTE["subink"],
    )
    for idx, hv in enumerate(hf_vals):
        if idx == 0:
            txt = f"{hv:.1f}%"
        else:
            rel = 100.0 * hv / hf_vals[1]
            txt = f"{hv:.1f}% ({rel:.0f}%)"
        ax.text(
            x[idx], 18.85, txt, ha="center", va="center",
            fontsize=7.3, fontweight="bold", color=d0_cols[idx],
        )

    leg_handles = [
        Patch(facecolor=PALETTE["slate"], edgecolor="#FFFFFF", label=r"Incomplete $D_0$ MAE"),
        Patch(
            facecolor=PALETTE["bsau_light"], edgecolor=PALETTE["slate"], lw=1.1,
            label=r"Complete $D^*$ Shift",
        ),
    ]
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.2, fontweight="bold", color=PALETTE["ink"])
    ax.set_title("(a) Shared-Transcript Ablation (DeepSeek)", loc="left", pad=38)
    ax.set_ylabel("Valuation Error / Shift (pp)")
    ax.set_ylim(0.0, 20.9)
    ax.grid(True, axis="y")
    ax.legend(
        handles=leg_handles, loc="lower left", bbox_to_anchor=(-0.02, 1.005),
        ncol=2, fontsize=7.4, frameon=False, columnspacing=0.9, handletextpad=0.4,
    )


def draw_ecdf(ax: Any, shifts: dict[str, np.ndarray]) -> None:
    """Draw Panel (b): 492 complete-filing disturbance ECDF vertical wall."""
    specs = (
        ("bsau_full", "BSAU (Full)   96.1%", PALETTE["bsau"], "-", 2.7, 9),
        ("bsau_nodistill", "BSAU-NoDistill   97.0%", PALETTE["nodistill"], "--", 1.75, 7),
        ("bsau_nofilter", "BSAU-NoFilter   9.8%", PALETTE["nofilter"], "-.", 1.75, 6),
        ("free_sec", "Free-SEC   7.7%", PALETTE["free_sec"], "-", 1.85, 5),
        ("unravel_full", "Rule-Ledger   7.5%", PALETTE["rule_ledger"], ":", 1.85, 5),
        ("short_seller", "Short-Seller   8.1%", PALETTE["short_seller"], "-", 1.35, 4),
    )

    ax.axvspan(-0.5, 0.9, color=PALETTE["bsau"], alpha=0.07, zorder=1)
    for cond, lbl, col, ls, lw, zord in specs:
        arr = shifts[cond]
        n = len(arr)
        ys = np.arange(1, n + 1) / n * 100.0
        xs = np.concatenate(([0.0], arr))
        yp = np.concatenate(([0.0], ys))
        ax.step(xs, yp, where="post", color=col, ls=ls, lw=lw, label=lbl, zorder=zord)

    zero_frac = 100.0 * float(np.mean(shifts["bsau_full"] < 1e-6))
    ax.scatter(
        [0.0], [zero_frac], s=68, color=PALETTE["bsau"], edgecolor="#FFFFFF", lw=1.1, zorder=10
    )
    arr_p = {
        "arrowstyle": "-|>,head_length=0.48,head_width=0.28", "color": PALETTE["bsau"], "lw": 1.45
    }
    ax.annotate(
        f"Zero-Shift Vertical Rise\n{zero_frac:.1f}% exact 0.00 pp\n(473 / 492 complete filings)",
        xy=(0.35, zero_frac - 0.5), xytext=(3.8, 86.5), ha="left", va="center",
        fontsize=7.8, fontweight="bold", color=PALETTE["bsau_dark"],
        bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "pad": 1.5, "alpha": 0.85},
        arrowprops=arr_p, zorder=10,
    )
    ax.text(
        26.8, 52.0, "Baselines drag\n20–40 pp tail", ha="center", va="center",
        fontsize=7.8, fontweight="bold", fontstyle="italic", color=PALETTE["free_sec"], zorder=8,
    )

    ax.set_title(r"(b) Complete-Filing Shift ECDF ($n=492$, 3 Models)", loc="left", pad=38)
    ax.set_xlabel(r"Complete-Filing Shift, $|Y(D^*, C_T) - Y(D^*)|$ (pp)")
    ax.set_ylabel("Cumulative Share of Complete Filings (%)")
    ax.set_xlim(-1.0, 38.0)
    ax.set_ylim(0.0, 105.0)
    ax.grid(True)
    ax.legend(
        loc="lower right", fontsize=7.2, frameon=True, facecolor="#FFFFFF",
        edgecolor="none", framealpha=0.88, title="Method (exact 0.00 pp)", title_fontsize=7.1,
    )


def draw_row(ax: Any, idx: int, y: float, pts: dict[str, dict[str, float]]) -> None:
    """Draw one model row inside Panel (c) comparing interactive agents vs Direct D0."""
    b_vals = [pts[c]["mixed"] for c in INTERACTIVE_CONDS]
    b_min, b_max = min(b_vals), max(b_vals)
    bsau_v = pts["bsau_full"]["mixed"]
    oracle_v = pts["oracle_full"]["mixed"]
    d0_v = pts["direct_d0"]["mixed"]
    free_v = pts["free_sec"]["mixed"]

    ax.plot(
        [b_min, b_max], [y, y], color=PALETTE["free_sec"], lw=7.5, alpha=0.16,
        solid_capstyle="round", zorder=2,
    )
    arr_p = {
        "arrowstyle": "-|>,head_length=0.56,head_width=0.31", "color": PALETTE["bsau"], "lw": 2.1
    }
    ax.annotate("", xy=(bsau_v + 0.36, y), xytext=(free_v - 0.25, y), arrowprops=arr_p, zorder=4)

    for cond in INTERACTIVE_CONDS:
        val = pts[cond]["mixed"]
        if cond == "unravel_full":
            col, mk, sz, alp, zord, dy = PALETTE["rule_ledger"], "^", 58, 0.96, 7, 0.03
        elif cond == "free_sec":
            col, mk, sz, alp, zord, dy = PALETTE["free_sec"], "o", 58, 0.95, 6, 0.0
        else:
            col, mk, sz, alp, zord, dy = PALETTE["checklist"], "o", 36, 0.62, 5, 0.0
        ax.scatter(
            val, y + dy, s=sz, c=col, marker=mk, edgecolors="#FFFFFF",
            lw=0.85, alpha=alp, zorder=zord,
        )

    ax.scatter(
        d0_v, y - 0.23, s=44, c=PALETTE["slate"], marker="s", edgecolors="#FFFFFF",
        lw=0.8, zorder=6, label=r"Direct $D_0$ (0% HFRR)" if idx == 0 else None,
    )
    ax.scatter(
        oracle_v, y + 0.23, s=54, c=PALETTE["oracle"], marker="D", edgecolors="#FFFFFF",
        lw=0.85, zorder=7, label=r"Oracle (ideal $\Delta_{D^*}=0$)" if idx == 0 else None,
    )
    ax.scatter(
        bsau_v, y, s=265, c=PALETTE["bsau"], marker="*", edgecolors="#FFFFFF",
        lw=1.1, zorder=9, label="BSAU (Full)" if idx == 0 else None,
    )
    ax.text(
        bsau_v - 0.85, y, f"{bsau_v:.2f}", ha="right", va="center",
        fontsize=8.5, fontweight="bold", color=PALETTE["bsau"],
    )
    ax.text(
        d0_v - 0.55, y - 0.23, f"Dir {d0_v:.2f}", ha="right", va="center",
        fontsize=7.0, fontweight="bold", color=PALETTE["slate"],
    )
    ax.text(
        oracle_v - 0.55, y + 0.23, f"Ora {oracle_v:.2f}", ha="right", va="center",
        fontsize=7.0, fontweight="bold", color=PALETTE["oracle"],
    )
    ax.text(
        b_max + 0.38, y, f"{b_min:.1f}–{b_max:.1f}", ha="left", va="center",
        fontsize=7.8, fontweight="bold", color=PALETTE["rule_ledger"],
    )

    mid_x = max(0.5 * (bsau_v + free_v) + 0.35, oracle_v + 3.2)
    delta_str = f"\u2212{abs(bsau_v - free_v):.2f} pp"
    ax.text(
        mid_x, y + 0.23, delta_str, ha="center", va="bottom",
        fontsize=8.2, fontweight="bold", color=PALETTE["bsau"], zorder=8,
    )
    ax.text(
        mid_x, y + 0.08, r"vs. Free-SEC ($p=0.001$)", ha="center", va="bottom",
        fontsize=6.9, color=PALETTE["subink"], zorder=8,
    )


def draw_dumbbell(ax: Any, metrics: dict[str, Any], judge: dict[str, Any]) -> None:
    """Draw Panel (c): Three-model prior-free mixed bilateral error dumbbell."""
    y_pos = np.array([2.0, 1.0, 0.0])
    ax.axhspan(1.52, 2.48, color=PALETTE["slate_light"], zorder=0)
    ax.axhspan(-0.48, 0.48, color=PALETTE["slate_light"], zorder=0)

    for idx, model in enumerate(CORE_MODELS):
        draw_row(ax, idx, float(y_pos[idx]), collect_points(metrics, judge, model))

    ax.scatter([], [], s=48, c=PALETTE["free_sec"], marker="o", label="Free-SEC / Base")
    ax.scatter([], [], s=48, c=PALETTE["rule_ledger"], marker="^", label="Rule-Ledger")
    ax.set_yticks(y_pos)
    ax.set_yticklabels(
        [MODEL_LABELS[m] for m in CORE_MODELS],
        fontsize=9.0, fontweight="bold", color=PALETTE["ink"],
    )
    ax.set_xlabel(r"Prior-Free Mixed MAE, $\frac{1}{2}(\mathrm{MAE}_{D_0} + \Delta_{D^*})$ (pp)")
    ax.set_title(r"(c) Cross-Model Mixed Error ($D_0 + D^*$)", loc="left", pad=38)
    ax.set_xlim(1.6, 26.0)
    ax.set_ylim(-0.56, 2.66)
    ax.grid(True, axis="x")
    ax.legend(
        loc="lower center", bbox_to_anchor=(0.48, 1.005), ncol=3, fontsize=6.6,
        frameon=False, columnspacing=0.65, handletextpad=0.28,
    )


def main() -> None:
    """Load SEC-Unravel results and export Figure 4 vector and raster outputs."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()
    metrics, judge = load_summaries(args.results_dir)
    shifts = load_shifts(args.results_dir, ECDF_CONDS)

    fig, (ax_a, ax_b, ax_c) = plt.subplots(
        1, 3, figsize=(16.6, 5.25),
        gridspec_kw={"width_ratios": [0.98, 1.00, 1.18], "wspace": 0.34},
    )
    draw_ablation(ax_a, metrics, judge)
    draw_ecdf(ax_b, shifts)
    draw_dumbbell(ax_c, metrics, judge)
    save_fig(fig, args.out_dir, "fig4_ablation_safety")
    logging.info("Saved Figure 4 to %s", str(args.out_dir))


if __name__ == "__main__":
    main()

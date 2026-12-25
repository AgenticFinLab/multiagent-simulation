"""Generate Figure 3: The Interrogation Paradox and Blind Pessimism Trap.

Panel (a) maps complete-filing disturbance against incomplete-filing D0 MAE
with dual-judge HFRR bubble encoding on DeepSeek-V4.1. Panel (b) maps
Bad-News vs. Benign-Clarification recovery across quadrants (3-model mean).
"""

import logging
import pathlib
import argparse
from typing import Any

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon

from .paper_theme import (
    PALETTE,
    CORE_MODELS,
    save_fig,
    get_slice,
    merge_exp,
    apply_theme,
    collect_points,
    load_summaries,
)


DEFAULT_RESULTS = pathlib.Path("papers/sec-omission/results")
DEFAULT_OUTDIR = pathlib.Path("papers/sec-omission/figures")


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for Figure 3 generation."""
    parser = argparse.ArgumentParser(description="Generate SEC-Unravel Figure 3.")
    parser.add_argument("--results-dir", type=pathlib.Path, default=DEFAULT_RESULTS)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUTDIR)
    return parser


def bubble_size(hfrr: float) -> float:
    """Map HFRR percentage to scatter marker area."""
    return 46.0 + 6.4 * hfrr


def draw_zones(ax: Any, oracle_y: float, bsau_pt: dict[str, float]) -> None:
    """Draw Interrogation Paradox zone, Human Oracle reference, and BSAU halo."""
    # Tight polygon enclosing interactive agents while excluding static CoT & Debate
    hull_pts = [
        (8.90, 14.62), (8.88, 15.08), (9.44, 15.32), (9.52, 16.58),
        (13.85, 16.58), (13.85, 14.04), (10.15, 14.04),
    ]
    p_zone = Polygon(
        hull_pts, closed=True, facecolor=PALETTE["free_sec"], edgecolor="none",
        alpha=0.06, zorder=0,
    )
    ax.add_patch(p_zone)
    ax.text(
        11.75, 16.48, "Interrogation Paradox Zone", ha="center", va="top",
        fontsize=8.8, fontweight="bold", fontstyle="italic",
        color=PALETTE["rule_ledger"], zorder=2,
    )
    ax.text(
        11.75, 16.22,
        r"Interactive HFRR 31–39% · worse $D_0$ MAE"
        + "\n"
        + r"& +2.3 to +7.1 pp signed pessimism on $D^*$",
        ha="center", va="top", fontsize=7.0, color=PALETTE["free_sec"], zorder=2,
    )
    ax.scatter(
        [bsau_pt["dfull"]], [bsau_pt["d0"]], s=1450,
        facecolor=PALETTE["bsau"], edgecolor=PALETTE["bsau"], alpha=0.11, lw=1.1, zorder=2,
    )
    ax.axvline(0.0, color=PALETTE["bsau"], lw=0.9, alpha=0.22, zorder=1)
    ax.axhline(oracle_y, color=PALETTE["oracle"], ls="--", lw=1.35, alpha=0.85, zorder=2)
    ax.text(
        13.85, oracle_y + 0.06, f"Human Oracle ({oracle_y:.2f} pp, HFRR 53.0%)",
        ha="right", va="bottom", fontsize=8.0, fontweight="bold",
        color=PALETTE["oracle"], zorder=5,
    )


def draw_pareto(ax: Any, pts: dict[str, dict[str, float]]) -> None:
    """Draw Panel (a): 2D error plane with BSAU ablation trajectory."""
    draw_zones(ax, pts["oracle_full"]["d0"], pts["bsau_full"])
    specs = {
        "direct_d0": (PALETTE["slate"], "s", 76.0, 5),
        "cot_only": (PALETTE["slate_muted"], "o", bubble_size(pts["cot_only"]["hfrr"]), 4),
        "debate_only": (PALETTE["slate_muted"], "o", bubble_size(pts["debate_only"]["hfrr"]), 4),
        "free_sec": (PALETTE["free_sec"], "o", bubble_size(pts["free_sec"]["hfrr"]), 6),
        "checklist_sec": (PALETTE["checklist"], "o", bubble_size(pts["checklist_sec"]["hfrr"]), 5),
        "sell_side": (PALETTE["sell_side"], "o", bubble_size(pts["sell_side"]["hfrr"]), 5),
        "short_seller": (
            PALETTE["short_seller"], "o", bubble_size(pts["short_seller"]["hfrr"]), 5
        ),
        "unravel_full": (PALETTE["rule_ledger"], "^", bubble_size(pts["unravel_full"]["hfrr"]), 6),
        "bsau_nofilter": (PALETTE["nofilter"], "D", bubble_size(pts["bsau_nofilter"]["hfrr"]), 6),
        "bsau_nodistill": (
            PALETTE["nodistill"], "D", bubble_size(pts["bsau_nodistill"]["hfrr"]), 7
        ),
        "bsau_full": (PALETTE["bsau"], "*", 390.0, 9),
    }
    for cond, (col, mk, sz, zord) in specs.items():
        pt = pts[cond]
        lw = 1.35 if cond == "bsau_full" else 0.95
        ax.scatter(
            pt["dfull"], pt["d0"], s=sz, c=col, marker=mk, edgecolors="#FFFFFF", lw=lw, zorder=zord
        )

    steps = (
        ("free_sec", "bsau_nofilter", "arc3,rad=-0.20", PALETTE["nofilter"], 8),
        ("bsau_nofilter", "bsau_nodistill", "arc3,rad=0.12", PALETTE["nodistill"], 8),
        ("bsau_nodistill", "bsau_full", "arc3,rad=-0.25", PALETTE["bsau"], 11),
    )
    for src, dst, rad, col, sb in steps:
        p0, p1 = pts[src], pts[dst]
        props = {
            "arrowstyle": "-|>,head_length=0.52,head_width=0.30",
            "connectionstyle": rad, "color": col, "lw": 1.9, "shrinkA": 9, "shrinkB": sb,
        }
        ax.annotate(
            "", xy=(p1["dfull"], p1["d0"]), xytext=(p0["dfull"], p0["d0"]),
            arrowprops=props, zorder=8,
        )

    ax.text(
        2.55, 14.92,
        "+Novelty Gate\n" + r"($-9.75$ pp $D^*$, 93% of NoFilter HFRR)",
        ha="center", va="center", fontsize=7.4, fontweight="bold",
        color=PALETTE["bsau_dark"],
        bbox={"facecolor": "#FFFFFF", "edgecolor": "none", "pad": 1.0, "alpha": 0.85},
        zorder=9,
    )
    ax.text(
        10.48, 15.27, "+Pivot", ha="left", va="bottom",
        fontsize=7.6, fontweight="bold", color=PALETTE["nofilter"], zorder=8,
    )
    ax.text(
        0.48, 13.24, "+Distill", ha="left", va="center",
        fontsize=7.6, fontweight="bold", color=PALETTE["bsau"], zorder=8,
    )

    annots = (
        ("direct_d0", (-0.28, 14.28), "left", "Direct $D_0$\n(13.83, 0% HFRR)",
         PALETTE["slate"], "bold", True),
        ("cot_only", (7.35, 15.64), "right", "CoT-Only (10.6%, jitter)",
         PALETTE["subink"], "normal", True),
        ("debate_only", (7.25, 14.70), "right", "Debate (16.1%)",
         PALETTE["subink"], "normal", True),
        ("sell_side", (9.05, 14.34), "right", "Sell-Side (38.3%)", "#B45309", "normal", True),
        ("checklist_sec", (7.45, 15.26), "right", "Checklist (36.4%)",
         PALETTE["checklist"], "normal", True),
        ("free_sec", (11.35, 14.95), "left", "Free-SEC (35.2%)",
         PALETTE["free_sec"], "bold", True),
        ("unravel_full", (11.20, 14.23), "left", "Rule-Ledger (31.8%)",
         PALETTE["rule_ledger"], "bold", True),
        ("short_seller", (11.75, 15.54), "left", "Short-Seller (38.9%)",
         PALETTE["short_seller"], "normal", True),
        ("bsau_nofilter", (9.12, 15.72), "center", "BSAU-NoFilter (30.7%)",
         PALETTE["nofilter"], "bold", True),
        ("bsau_nodistill", (0.62, 13.52), "left", "BSAU-NoDistill (28.6%)",
         PALETTE["nodistill"], "bold", False),
        ("bsau_full", (0.68, 12.70), "left", r"BSAU (Full): 13.00 pp, $\Delta_{D^*}$=0.08",
         PALETTE["bsau"], "bold", True),
    )
    for cond, xytext, ha, lbl, col, wt, use_arr in annots:
        pt = pts[cond]
        arr = {"arrowstyle": "-", "color": col, "lw": 0.75, "alpha": 0.55} if use_arr else None
        ax.annotate(
            lbl, xy=(pt["dfull"], pt["d0"]), xytext=xytext, ha=ha, va="center",
            fontsize=8.1 if cond == "bsau_full" else 7.5, fontweight=wt,
            color=col, arrowprops=arr, zorder=10,
        )

    ax.text(
        11.20, 12.78, "Bubble area = 2-Judge HFRR", ha="center", va="bottom",
        fontsize=7.5, fontweight="bold", color=PALETTE["subink"],
    )
    for lx, lh in ((9.95, 15.0), (11.20, 30.0), (12.45, 45.0)):
        ax.scatter(
            lx, 12.58, s=bubble_size(lh), facecolors="none",
            edgecolors=PALETTE["slate"], lw=0.95, zorder=5,
        )
        ax.text(
            lx, 12.34, f"{int(lh)}%", ha="center", va="top", fontsize=7.4, color=PALETTE["subink"]
        )

    ax.set_title("(a) DeepSeek-V4.1: Interrogation Paradox & Gate Shift", loc="left", pad=12)
    ax.set_xlabel(
        r"Complete-Filing Disturbance, $\Delta_{D^*}$ (pp)  ($\leftarrow$Lower is better)"
    )
    ax.set_ylabel(r"Incomplete-Filing $D_0$ MAE (pp)")
    ax.set_xlim(-0.85, 14.15)
    ax.set_ylim(12.22, 16.68)
    ax.grid(True)


def draw_quadrant(ax: Any, metrics: dict[str, Any]) -> None:
    """Draw Panel (b): Bad-News vs. Benign-Clarification recovery quadrants."""
    merged = merge_exp(metrics)
    conds = (
        "short_seller", "unravel_full", "checklist_sec", "free_sec",
        "sell_side", "bsau_nofilter", "bsau_nodistill", "bsau_full", "oracle_full",
    )

    ax.axhspan(0.0, 35.0, color=PALETTE["oracle"], alpha=0.055, zorder=0)
    ax.axhspan(-40.0, 0.0, color=PALETTE["free_sec"], alpha=0.055, zorder=0)
    ax.axhline(0.0, color=PALETTE["ink"], lw=1.15, zorder=2)

    ax.text(
        90.0, 32.5, "Q1: Bilateral Positive Recovery", ha="right", va="top",
        fontsize=8.3, fontweight="bold", fontstyle="italic", color=PALETTE["oracle"],
    )
    ax.text(
        90.0, -37.8, "Q4: Blind Pessimism Trap (Harms Benign Filings)", ha="right", va="bottom",
        fontsize=8.1, fontweight="bold", fontstyle="italic", color=PALETTE["rule_ledger"],
    )

    avg_pts: dict[str, tuple[float, float]] = {}
    for cond in conds:
        bads = [
            100.0 * float(get_slice(merged[f"{m}|{cond}|v1|sim"])["bad_news_recovery"]["mean"])
            for m in CORE_MODELS
        ]
        bens = [
            100.0
            * float(get_slice(merged[f"{m}|{cond}|v1|sim"])["benign_clarif_recovery"]["mean"])
            for m in CORE_MODELS
        ]
        avg_pts[cond] = (float(np.mean(bads)), float(np.mean(bens)))

    short_tags = {
        "deepseek_v41_flash": ("DS", (3.6, 2.2)),
        "glm53_flash": ("GLM", (-5.2, 4.2)),
        "gemma4_26b_a4b": ("Gem", (-3.2, 2.8)),
    }
    for mod in CORE_MODELS:
        sl = get_slice(merged[f"{mod}|bsau_full|v1|sim"])
        bx = 100.0 * float(sl["bad_news_recovery"]["mean"])
        by = 100.0 * float(sl["benign_clarif_recovery"]["mean"])
        ax.scatter(
            bx, by, s=44, c="#FFFFFF", marker="*", edgecolors=PALETTE["bsau"], lw=1.0, zorder=6
        )
        tag, (dx, dy) = short_tags[mod]
        ax.text(
            bx + dx, by + dy, tag, ha="center", va="center",
            fontsize=6.9, fontweight="bold", color=PALETTE["bsau_mid"], zorder=7,
        )

    styles = {
        "short_seller": (PALETTE["short_seller"], "o", 86, 5),
        "unravel_full": (PALETTE["rule_ledger"], "^", 92, 6),
        "checklist_sec": (PALETTE["checklist"], "o", 74, 5),
        "free_sec": (PALETTE["free_sec"], "o", 88, 6),
        "sell_side": (PALETTE["sell_side"], "o", 74, 5),
        "bsau_nofilter": (PALETTE["nofilter"], "D", 80, 6),
        "bsau_nodistill": (PALETTE["nodistill"], "D", 84, 7),
        "bsau_full": (PALETTE["bsau"], "*", 340, 9),
        "oracle_full": (PALETTE["oracle"], "D", 110, 8),
    }
    for cond, (col, mk, sz, zord) in styles.items():
        px, py = avg_pts[cond]
        ax.scatter(px, py, s=sz, c=col, marker=mk, edgecolors="#FFFFFF", lw=1.1, zorder=zord)

    for s_c, d_c, col in (
        ("free_sec", "bsau_nofilter", PALETTE["nofilter"]),
        ("bsau_nofilter", "bsau_nodistill", PALETTE["nodistill"]),
        ("bsau_nodistill", "bsau_full", PALETTE["bsau"]),
    ):
        p0, p1 = avg_pts[s_c], avg_pts[d_c]
        arr_p = {
            "arrowstyle": "-|>,head_length=0.48,head_width=0.28",
            "color": col, "lw": 1.8, "shrinkA": 8, "shrinkB": 10 if d_c == "bsau_full" else 7,
        }
        ax.annotate("", xy=p1, xytext=p0, arrowprops=arr_p, zorder=7)

    labels = (
        ("short_seller", (75.5, -33.5), "center", "Short-Seller (\u221229.5%)",
         PALETTE["short_seller"]),
        ("unravel_full", (71.5, -19.8), "left", "Rule-Ledger (\u221220.0%)",
         PALETTE["rule_ledger"]),
        ("checklist_sec", (57.0, -26.8), "right", "Checklist (\u221223.2%)",
         PALETTE["checklist"]),
        ("free_sec", (62.5, -12.6), "left", "Free-SEC (\u221216.0%)", PALETTE["free_sec"]),
        ("sell_side", (57.0, -4.5), "left", "Sell-Side (\u22128.2%)", "#B45309"),
        ("bsau_nofilter", (47.0, -17.5), "right", "BSAU-NoFilter", PALETTE["nofilter"]),
        ("bsau_nodistill", (25.5, 4.6), "left", "NoDistill (+1.9%)", "#2E6AB0"),
        ("bsau_full", (24.0, 23.5), "left", "BSAU (Full) [+6.1%]\n(3/3 backbones in Q1)",
         PALETTE["bsau"]),
        ("oracle_full", (49.5, 16.0), "left", "Human Oracle\n(+12.2%)", PALETTE["oracle"]),
    )
    bold_set = {"bsau_full", "oracle_full", "free_sec", "unravel_full"}
    for cond, pos, ha, txt, col in labels:
        px, py = avg_pts[cond]
        use_a = cond in ("bsau_full", "oracle_full")
        arr = (
            {
                "arrowstyle": "-",
                "connectionstyle": "arc3,rad=-0.18" if cond == "bsau_full" else "arc3,rad=0.0",
                "color": col, "lw": 0.85, "alpha": 0.65,
            }
            if use_a
            else None
        )
        ax.annotate(
            txt, xy=(px, py), xytext=pos, ha=ha, va="center",
            fontsize=8.1 if cond == "bsau_full" else 7.6,
            fontweight="bold" if cond in bold_set else "normal",
            color=col, arrowprops=arr, zorder=10,
        )

    ax.scatter([5.5], [31.5], s=85, c=PALETTE["bsau"], marker="*", edgecolors="#FFF", lw=0.7)
    ax.text(
        8.5, 31.5, "3-model mean", ha="left", va="center", fontsize=7.3, color=PALETTE["subink"]
    )
    ax.scatter([5.5], [27.0], s=46, c="#FFF", marker="*", edgecolors=PALETTE["bsau"], lw=0.95)
    ax.text(
        8.5, 27.0, "per backbone", ha="left", va="center", fontsize=7.3, color=PALETTE["subink"]
    )

    ax.set_title("(b) Bad-News vs. Benign Recovery (3-Model Mean)", loc="left", pad=12)
    ax.set_xlabel(r"Bad-News Subset Recovery (%)  (Higher$\rightarrow$)")
    ax.set_ylabel("Benign-Clarification Recovery (%)")
    ax.set_xlim(2.0, 92.5)
    ax.set_ylim(-40.0, 35.0)
    ax.grid(True)


def main() -> None:
    """Load SEC-Unravel results and export Figure 3 vector and raster outputs."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()
    metrics, judge = load_summaries(args.results_dir)

    fig, (ax_l, ax_r) = plt.subplots(
        1, 2, figsize=(14.2, 5.10), gridspec_kw={"width_ratios": [1.12, 1.0], "wspace": 0.22}
    )
    draw_pareto(ax_l, collect_points(metrics, judge, "deepseek_v41_flash"))
    draw_quadrant(ax_r, metrics)
    save_fig(fig, args.out_dir, "fig3_paradox")
    logging.info("Saved Figure 3 to %s", str(args.out_dir))


if __name__ == "__main__":
    main()

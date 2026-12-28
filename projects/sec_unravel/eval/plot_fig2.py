"""Render Figure 2: Real-Market CAR External Validity and Reference Anchor Distribution.

Combines (a) cumulative abnormal returns for hard omissions versus soft
wording and (b) the 164-case cross-family reference repricing distribution.
"""

import json
import logging
import pathlib
import argparse
from typing import Any

import numpy as np
import matplotlib.pyplot as plt

from .paper_theme import PALETTE, save_fig, apply_theme


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for Figure 2 external validity plot."""
    parser = argparse.ArgumentParser(description="Render Figure 2 external validity.")
    parser.add_argument("--results-dir", default="../papers/sec-omission/results")
    parser.add_argument("--out-dir", default="projects/sec_unravel/docs/figures")
    return parser


def draw_car(ax: Any, panels: dict[str, Any]) -> None:
    """Plot Panel (a) comparing hard disclosure CAR against soft prospective wording."""
    rows = [
        (
            "Hard: Liquid Inst.\n(ADV ≥ $1M/d, n=11)",
            panels["Hard (NYSE/Nasdaq, ADV >= $1M/d)"]["carff6_m1p3"],
            PALETTE["free_sec"],
        ),
        (
            "Hard: All NYSE/Nasdaq\n(FF6 [-1,+3], n=25)",
            panels["Hard (NYSE/Nasdaq, All)"]["carff6_m1p3"],
            PALETTE["free_sec"],
        ),
        (
            "Hard: All NYSE/Nasdaq\n(3F [-1,+1], n=25)",
            panels["Hard (NYSE/Nasdaq, All)"]["car3f_m1p1"],
            PALETTE["short_seller"],
        ),
        (
            "Hard: No ±4d Earnings\n(FF6 [-1,+3], n=19)",
            panels["Hard (NYSE/Nasdaq, No +/-4d Earnings)"]["carff6_m1p3"],
            PALETTE["free_sec"],
        ),
        (
            "Soft Wording: All\n(FF6 [-1,+3], n=69)",
            panels["Soft EDGAR Dissem (NYSE/Nasdaq, All)"]["carff6_m1p3"],
            PALETTE["slate"],
        ),
        (
            "Soft Wording: Liquid\n(ADV ≥ $1M/d, n=63)",
            panels["Soft EDGAR Dissem (NYSE/Nasdaq, ADV >= $1M/d)"]["carff6_m1p3"],
            PALETTE["slate"],
        ),
    ]

    # Reverse order so top cohort renders at top of horizontal forest plot
    rows = list(reversed(rows))
    y_pos = np.arange(len(rows), dtype=float)

    ax.axvline(0.0, color=PALETTE["ink"], linestyle="--", linewidth=1.0, alpha=0.65, zorder=1)
    ax.axhspan(1.5, 5.5, color="#FCEBE9", alpha=0.32, zorder=0)
    ax.grid(axis="x", zorder=0)

    for idx, (_, stat, color) in enumerate(rows):
        mean_v = float(stat["mean_pct"])
        t_val = abs(float(stat["t_stat"]))
        se_v = abs(mean_v) / t_val if t_val > 1e-6 else 1.0
        ci_half = 1.96 * se_v
        p_val = float(stat["p_val"])

        ax.errorbar(
            mean_v,
            y_pos[idx],
            xerr=ci_half,
            fmt="o",
            color=color,
            ecolor=color,
            elinewidth=2.0,
            capsize=4.0,
            markersize=7.5,
            markeredgecolor="#FFFFFF",
            markeredgewidth=1.0,
            zorder=4,
        )
        label_txt = f"{mean_v:+.2f}% (p={p_val:.3f})"
        x_txt = mean_v + ci_half + 0.25 if mean_v >= -1.0 else 0.25
        ax.text(
            x_txt,
            y_pos[idx],
            label_txt,
            va="center",
            ha="left",
            fontsize=8.9,
            fontweight="bold" if p_val < 0.05 else "normal",
            color=color if p_val < 0.05 else PALETTE["subink"],
        )

    ax.set_yticks(y_pos)
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.0, color=PALETTE["ink"])
    ax.set_xlim(-11.2, 4.8)
    ax.set_ylim(-0.6, len(rows) - 0.35)
    ax.set_xlabel("Cumulative Abnormal Return, CAR (%, Mean ± 95% CI)")
    ax.set_title("(a) Stock Event Study: Hard Omissions vs. Soft Wording", loc="left", pad=10)


def draw_anchor(ax: Any, anchor: dict[str, Any]) -> None:
    """Plot Panel (b) distribution of cross-family reference repricing shifts."""
    # Array with shape: [164] containing debiased reference shifts in [-3, +3]
    shifts = np.array([float(c["gold_delta_s"]) for c in anchor["cases"]], dtype=float)
    bins = np.linspace(-2.75, 2.25, 21)

    adv_mask = shifts <= -0.5
    neu_mask = (shifts > -0.5) & (shifts < 0.5)
    ben_mask = shifts >= 0.5

    ax.hist(
        [shifts[adv_mask], shifts[neu_mask], shifts[ben_mask]],
        bins=bins,
        stacked=True,
        color=[PALETTE["free_sec"], "#CBD5E1", PALETTE["oracle"]],
        edgecolor="#FFFFFF",
        linewidth=0.8,
        label=[
            f"Adverse (≤ -0.5, n={int(adv_mask.sum())})",
            f"Neutral (|ΔS*| < 0.5, n={int(neu_mask.sum())})",
            f"Benign (≥ +0.5, n={int(ben_mask.sum())})",
        ],
        zorder=3,
    )
    ax.axvline(-0.5, color=PALETTE["free_sec"], linestyle="--", linewidth=1.1, zorder=4)
    ax.axvline(0.5, color=PALETTE["oracle"], linestyle="--", linewidth=1.1, zorder=4)
    ax.axvline(0.0, color=PALETTE["ink"], linestyle=":", linewidth=0.9, alpha=0.6, zorder=4)
    ax.grid(axis="y", zorder=0)

    alpha_v = float(anchor["krippendorff_alpha"])
    rho_v = float(anchor["spearman_r"])
    ax.text(
        0.025,
        0.965,
        f"Cross-family anchor (n=164)\nα = {alpha_v:.3f}, ρ = {rho_v:.3f}",
        transform=ax.transAxes,
        va="top",
        ha="left",
        fontsize=8.2,
        color=PALETTE["ink"],
        bbox={
            "boxstyle": "round,pad=0.30",
            "facecolor": "#F8FAFC",
            "edgecolor": "#CBD5E1",
            "linewidth": 0.8,
        },
    )
    ax.legend(
        loc="upper right",
        frameon=True,
        facecolor="#FFFFFF",
        edgecolor="#CBD5E1",
        fontsize=8.1,
    )
    ax.set_xlim(-2.85, 2.35)
    ax.set_ylim(0.0, 56.0)
    ax.set_xlabel("Reference Repricing Score ΔS* (7-Level Ordinal Scale, -3 to +3)")
    ax.set_ylabel("Number of Filing Pairs")
    ax.set_title("(b) Cross-Family Reference Repricing Distribution", loc="left", pad=10)


def main() -> None:
    """Load CAR and anchor JSONs and export Figure 2 in PDF, SVG, and PNG."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()
    res_dir = pathlib.Path(args.results_dir)
    car_data = json.loads((res_dir / "dataset_car_validity.json").read_text(encoding="utf-8"))
    anchor = json.loads((res_dir / "full164_reprice_static.json").read_text(encoding="utf-8"))

    fig, (ax_l, ax_r) = plt.subplots(
        1, 2, figsize=(11.8, 4.4), gridspec_kw={"width_ratios": [1.12, 1.0], "wspace": 0.24}
    )
    draw_car(ax_l, car_data["panels"])
    draw_anchor(ax_r, anchor)
    save_fig(fig, pathlib.Path(args.out_dir), "fig2_validity")
    logging.info("Saved Figure 2 to %s", args.out_dir)


if __name__ == "__main__":
    main()

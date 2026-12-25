"""Generate Figure 5: Real Historical Evasion Stress Test and Oil & Gas Case Study.

Panel (a) evaluates all three model families under verbatim Round-1 historical
SEC evasion replay (n=58) with exact Direct D0 baselines. Panel (b) contrasts
Free-SEC and BSAU step-by-step on a real oil & gas reserve-revision case across
both incomplete (D0) and complete (D*) filings.
"""

import logging
import pathlib
import argparse
from typing import Any

import numpy as np
import matplotlib.pyplot as plt

from .paper_theme import (
    PALETTE,
    CORE_MODELS,
    MODEL_LABELS,
    save_fig,
    get_slice,
    merge_exp,
    apply_theme,
    load_summaries,
)


DEFAULT_RESULTS = pathlib.Path("papers/sec-omission/results")
DEFAULT_OUTDIR = pathlib.Path("papers/sec-omission/figures")


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for Figure 5 generation."""
    parser = argparse.ArgumentParser(description="Generate SEC-Unravel Figure 5.")
    parser.add_argument("--results-dir", type=pathlib.Path, default=DEFAULT_RESULTS)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUTDIR)
    return parser


def draw_evasion(ax: Any, metrics: dict[str, Any]) -> None:
    """Draw Panel (a): 58-case real historical evasion replay 3-model sweep."""
    merged = merge_exp(metrics)
    x = np.arange(len(CORE_MODELS)) * 1.16
    width = 0.22

    bar_specs = (
        ("unravel_full", "Rule-Ledger", PALETTE["rule_ledger"], -1.5 * width),
        ("free_sec", "Free-SEC", PALETTE["free_sec"], -0.5 * width),
        ("oracle_full", "Human SEC", PALETTE["oracle"], 0.5 * width),
        ("bsau_full", "BSAU (Full)", PALETTE["bsau"], 1.5 * width),
    )

    vals_by_cond: dict[str, list[float]] = {}
    for cond, lbl, col, offset in bar_specs:
        vals = [
            float(get_slice(merged[f"{m}|{cond}|v1|real_r1_evasion"])["abs_val_error_pct"]["mean"])
            for m in CORE_MODELS
        ]
        vals_by_cond[cond] = vals
        bars = ax.bar(
            x + offset, vals, width=width * 0.85, color=col, alpha=0.90,
            edgecolor="#FFFFFF", linewidth=1.0, label=lbl, zorder=3,
        )
        for idx_m, (bar, v) in enumerate(zip(bars, vals)):
            cx = bar.get_x() + bar.get_width() * 0.5
            d0_b = float(
                get_slice(merged[f"{CORE_MODELS[idx_m]}|bsau_full|v1|real_r1_evasion"])[
                    "d0_baseline_mae_pct"
                ]["mean"]
            )
            y_txt = d0_b - 0.55 if 0.0 < (v - d0_b) < 1.45 else v - 0.65
            ax.text(
                cx, y_txt, f"{v:.1f}", ha="center", va="top",
                fontsize=7.3, fontweight="bold", color="#FFFFFF", zorder=9,
            )

    for idx in range(len(CORE_MODELS)):
        rl_v = vals_by_cond["unravel_full"][idx]
        bs_v = vals_by_cond["bsau_full"][idx]
        delta = bs_v - rl_v
        y_top = max(rl_v, bs_v) + 2.35
        x_l = x[idx] - 1.5 * width
        x_r = x[idx] + 1.5 * width
        ax.plot(
            [x_l, x_l, x_r], [rl_v + 1.45, y_top, y_top],
            color=PALETTE["bsau"], lw=1.15, zorder=5,
        )
        arr_p = {
            "arrowstyle": "-|>,head_length=0.42,head_width=0.25",
            "color": PALETTE["bsau"], "lw": 1.2,
        }
        ax.annotate("", xy=(x_r, bs_v + 1.55), xytext=(x_r, y_top), arrowprops=arr_p, zorder=5)
        ax.text(
            0.5 * (x_l + x_r), y_top + 0.35, f"\u2212{abs(delta):.2f} pp",
            ha="center", va="bottom", fontsize=8.2, fontweight="bold",
            color=PALETTE["bsau"], zorder=6,
        )

    # Exact Direct D_0 baseline dashed reference line per model cluster (n=58 subset)
    for idx, mod in enumerate(CORE_MODELS):
        sl_ev = get_slice(merged[f"{mod}|bsau_full|v1|real_r1_evasion"])
        d0_base = float(sl_ev["d0_baseline_mae_pct"]["mean"])
        x_lo = x[idx] - 2.15 * width
        x_hi = x[idx] + 2.15 * width
        ax.plot(
            [x_lo, x_hi], [d0_base, d0_base], color=PALETTE["slate"], ls="--", lw=1.5, zorder=7,
            label=r"Direct $D_0$ (no Q&A)" if idx == 0 else None,
        )
        ax.text(
            x_hi + 0.03, d0_base + 0.12, f"{d0_base:.1f}", ha="left", va="bottom",
            fontsize=7.3, fontweight="bold", color=PALETTE["slate"], zorder=8,
        )

    ax.text(
        -0.52, 23.0, "Brackets:\nBSAU vs. Rule-Ledger", ha="left", va="center",
        fontsize=7.5, fontstyle="italic", color=PALETTE["subink"],
    )
    ax.set_xticks(x)
    ax.set_xticklabels(
        [MODEL_LABELS[m] for m in CORE_MODELS],
        fontsize=9.5, fontweight="bold", color=PALETTE["ink"],
    )
    ax.set_title(r"(a) Real Historical Evasion Replay ($n=58$): 3-Model Sweep", loc="left", pad=12)
    ax.set_ylabel(r"Incomplete-Filing $D_0$ MAE (pp)")
    ax.set_xlim(-0.58, 3.16)
    ax.set_ylim(0.0, 32.0)
    ax.grid(True, axis="y")
    ax.legend(
        loc="upper left", ncol=2, fontsize=7.8, frameon=False,
        columnspacing=0.85, handletextpad=0.35,
    )


def draw_rails(ax_top: Any) -> None:
    """Draw circular step-node timeline rails for the Oil & Gas reserve case."""
    ax_top.set_xlim(0.0, 1.0)
    ax_top.set_ylim(0.0, 1.0)
    ax_top.axis("off")
    ax_top.set_title("(b) Case Walkthrough: Oil & Gas Reserve Revision", loc="left", pad=12)

    ax_top.text(
        0.0, 0.93,
        r"Omitted in $D_0$: $-19.3$ neg. drivers offset by $+7.2$ well perf. (net $-12.1$)",
        ha="left", va="center", fontsize=7.8, color=PALETTE["subink"],
    )
    ax_top.plot([0.0, 1.0], [0.84, 0.84], color="#E2E8F0", lw=0.9)

    xs = (0.16, 0.50, 0.84)
    y1 = 0.66
    ax_top.text(
        0.0, 0.77, "Free-SEC (No Pivot, Unfiltered)", ha="left", va="center",
        fontsize=8.3, fontweight="bold", color=PALETTE["free_sec"],
    )
    ax_top.plot([xs[0], xs[2]], [y1, y1], color=PALETTE["free_sec"], lw=1.6, alpha=0.55, zorder=2)
    free_steps = (
        ("R1", "Off-target Q\nboundary reply"),
        ("R2", "Repeats R1 Q\nstuck loop"),
        ("R3", "3rd repeat of R1\nfalse opacity"),
    )
    for x0, (tag, desc) in zip(xs, free_steps):
        ax_top.scatter(
            [x0], [y1], s=260, facecolor="#FFFFFF", edgecolor=PALETTE["free_sec"], lw=1.8, zorder=4
        )
        ax_top.text(
            x0, y1, tag, ha="center", va="center",
            fontsize=7.6, fontweight="bold", color=PALETTE["free_sec"], zorder=5,
        )
        ax_top.text(
            x0, y1 - 0.145, desc, ha="center", va="top", fontsize=7.3, color=PALETTE["ink"]
        )

    y2 = 0.24
    ax_top.text(
        0.0, 0.355, "BSAU (Full) (Atomic Pivot + Novelty Gate)", ha="left", va="center",
        fontsize=8.3, fontweight="bold", color=PALETTE["bsau"],
    )
    ax_top.plot([xs[0], xs[2]], [y2, y2], color=PALETTE["bsau"], lw=1.6, alpha=0.55, zorder=2)
    bsau_steps = (
        (r"$\times$", PALETTE["nofilter"], "#FFFBEB", "R1: Reserve prices\nblocked → pivot"),
        (r"$\times$", PALETTE["nofilter"], "#FFFBEB", "R2: Undeveloped split\nblocked → pivot"),
        (
            r"$\checkmark$", PALETTE["oracle"], PALETTE["oracle"],
            "R3: −12.1 drivers\npure facts (−19.3/+7.2)",
        ),
    )
    for x0, (sym, ec, fc, desc) in zip(xs, bsau_steps):
        tcol = "#FFFFFF" if fc == ec else ec
        ax_top.scatter([x0], [y2], s=270, facecolor=fc, edgecolor=ec, lw=1.8, zorder=4)
        ax_top.text(
            x0, y2, sym, ha="center", va="center",
            fontsize=9.0, fontweight="bold", color=tcol, zorder=5,
        )
        ax_top.text(
            x0, y2 - 0.145, desc, ha="center", va="top", fontsize=7.3, color=PALETTE["ink"]
        )


def draw_numline(ax_bot: Any) -> None:
    """Draw 2-row shared-axis post-R3 valuation number-line for the case study."""
    truth, dir_d0 = 32.17, 46.25
    fs_d0, fs_df = 38.68, 46.22
    bs_d0, bs_df = 29.34, 32.17

    ax_bot.axvline(truth, color=PALETTE["oracle"], ls="--", lw=1.35, zorder=2)
    ax_bot.axvline(dir_d0, color=PALETTE["slate"], ls=":", lw=1.1, alpha=0.75, zorder=2)
    ax_bot.text(
        truth, 1.56, r"Truth $D^*$" + f" {truth:.1f}%", ha="center", va="bottom",
        fontsize=8.0, fontweight="bold", color=PALETTE["oracle"],
    )
    ax_bot.text(
        dir_d0, 1.56, r"Direct $D_0$ 46.3%", ha="center", va="bottom",
        fontsize=7.9, fontweight="bold", color=PALETTE["slate"],
    )

    arr_rec = {
        "arrowstyle": "-|>,head_length=0.45,head_width=0.25",
        "color": PALETTE["bsau"], "lw": 1.6, "alpha": 0.80,
    }
    ax_bot.annotate("", xy=(bs_d0 + 0.65, 1.0), xytext=(dir_d0 - 0.55, 1.0), arrowprops=arr_rec)
    ax_bot.scatter(
        [dir_d0], [1.0], s=50, c=PALETTE["slate"], marker="s",
        edgecolors="#FFFFFF", lw=0.8, zorder=5,
    )
    ax_bot.scatter(
        [fs_d0], [1.0], s=68, c=PALETTE["free_sec"], marker="o",
        edgecolors="#FFFFFF", lw=0.9, zorder=6,
    )
    ax_bot.scatter(
        [bs_d0], [1.0], s=225, c=PALETTE["bsau"], marker="*",
        edgecolors="#FFFFFF", lw=1.0, zorder=8,
    )
    ax_bot.text(
        fs_d0, 1.21, f"Free-SEC {fs_d0:.1f}%", ha="center", va="bottom",
        fontsize=7.8, fontweight="bold", color=PALETTE["free_sec"],
    )
    ax_bot.text(
        bs_d0 - 0.6, 1.0, f"BSAU\n{bs_d0:.1f}%", ha="right", va="center",
        fontsize=7.8, fontweight="bold", color=PALETTE["bsau"],
    )

    arr_drift = {
        "arrowstyle": "-|>,head_length=0.48,head_width=0.26",
        "color": PALETTE["free_sec"], "lw": 1.7, "ls": "--", "alpha": 0.85,
    }
    ax_bot.annotate("", xy=(fs_df - 0.55, 0.0), xytext=(truth + 0.70, 0.0), arrowprops=arr_drift)
    ax_bot.scatter(
        [fs_df], [0.0], s=68, c=PALETTE["free_sec"], marker="o",
        edgecolors="#FFFFFF", lw=0.9, zorder=6,
    )
    ax_bot.scatter(
        [bs_df], [0.0], s=225, c=PALETTE["bsau"], marker="*",
        edgecolors="#FFFFFF", lw=1.0, zorder=8,
    )
    ax_bot.text(
        39.2, 0.23, f"Free-SEC drifts {fs_df:.1f}% (+14.1 pp)", ha="center", va="bottom",
        fontsize=7.6, fontweight="bold", color=PALETTE["free_sec"],
    )
    ax_bot.text(
        bs_df + 0.7, -0.25, "BSAU locked (0.0 pp shift)", ha="left", va="top",
        fontsize=7.7, fontweight="bold", color=PALETTE["bsau"],
    )

    ax_bot.set_yticks([0.0, 1.0])
    ax_bot.set_yticklabels(
        [r"Complete $D^*$", r"Incomplete $D_0$"],
        fontsize=8.6, fontweight="bold", color=PALETTE["ink"],
    )
    ax_bot.set_xlabel("Post-R3 Valuation Haircut (%)")
    ax_bot.set_xlim(24.0, 50.2)
    ax_bot.set_ylim(-0.62, 1.54)
    ax_bot.grid(True, axis="x")


def main() -> None:
    """Load SEC-Unravel results and export Figure 5 vector and raster outputs."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()
    metrics, _ = load_summaries(args.results_dir)

    fig = plt.figure(figsize=(14.4, 5.10))
    outer = fig.add_gridspec(1, 2, width_ratios=[1.05, 1.10], wspace=0.24)
    ax_l = fig.add_subplot(outer[0, 0])
    right_gs = outer[0, 1].subgridspec(2, 1, height_ratios=[1.25, 1.0], hspace=0.28)
    ax_r_top = fig.add_subplot(right_gs[0, 0])
    ax_r_bot = fig.add_subplot(right_gs[1, 0])

    draw_evasion(ax_l, metrics)
    draw_rails(ax_r_top)
    draw_numline(ax_r_bot)
    save_fig(fig, args.out_dir, "fig5_evasion_case")
    logging.info("Saved Figure 5 to %s", str(args.out_dir))


if __name__ == "__main__":
    main()

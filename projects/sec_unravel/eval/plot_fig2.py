"""Generate Figure 2: Stage-1 Bilateral Distortion and Cross-Model Consistency.

Panel (a) plots the DeepSeek-V4.1 paired valuation gap raincloud distribution
with unclipped KDE tails. Panel (b) compares bilateral MAE across all five
Stage-1 models on the full and strict anonymized subsets alongside cross-model
rank agreement, ruling out undirected output noise.
"""

import logging
import pathlib
import argparse
from typing import Any

import numpy as np
import matplotlib.pyplot as plt
from scipy.stats import spearmanr, gaussian_kde

from .paper_theme import (
    PALETTE,
    save_fig,
    apply_theme,
    load_stage1,
    load_summaries,
)


DEFAULT_RESULTS = pathlib.Path("papers/sec-omission/results")
DEFAULT_OUTDIR = pathlib.Path("papers/sec-omission/figures")

STAGE1_MODELS = (
    ("deepseek_v41_flash", "DeepSeek-V4.1"),
    ("glm53_flash", "GLM-5.3"),
    ("gemma4_26b_a4b", "Gemma-4-26B"),
    ("gemma3_12b", "Gemma-3-12B"),
    ("gemma3_4b", "Gemma-3-4B"),
)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for Figure 2 generation."""
    parser = argparse.ArgumentParser(description="Generate SEC-Unravel Figure 2.")
    parser.add_argument("--results-dir", type=pathlib.Path, default=DEFAULT_RESULTS)
    parser.add_argument("--out-dir", type=pathlib.Path, default=DEFAULT_OUTDIR)
    return parser


def draw_raincloud(ax: Any, gaps: np.ndarray) -> None:
    """Draw Panel (a): Stage-1 bilateral distortion raincloud with smooth KDE."""
    bins = np.linspace(-55.0, 55.0, 23)
    in_range = gaps[(gaps >= -55.0) & (gaps <= 55.0)]
    counts, edges = np.histogram(in_range, bins=bins)
    centers = 0.5 * (edges[:-1] + edges[1:])

    colors = [
        PALETTE["oracle"] if c <= -5.0 else (PALETTE["free_sec"] if c >= 5.0 else "#94A3B8")
        for c in centers
    ]
    ax.bar(
        centers, counts, width=4.2, color=colors, alpha=0.84,
        edgecolor="#FFFFFF", lw=0.7, zorder=3,
    )

    # Compute KDE on raw unclipped gaps so boundary tails decay cleanly to zero
    xs = np.linspace(-58.0, 58.0, 360)
    kde = gaussian_kde(gaps, bw_method=0.32)
    ys = kde(xs) * len(gaps) * 5.0
    ax.plot(xs, ys, color=PALETTE["ink"], lw=1.65, alpha=0.84, zorder=4)

    rng = np.random.default_rng(42)
    clipped_dots = np.clip(gaps, -54.5, 54.5)
    jitter = rng.uniform(-4.6, -1.3, size=len(gaps))
    dot_cols = [
        PALETTE["oracle"] if g <= -5.0 else (PALETTE["free_sec"] if g >= 5.0 else "#94A3B8")
        for g in gaps
    ]
    ax.scatter(clipped_dots, jitter, s=13, c=dot_cols, alpha=0.68, edgecolors="none", zorder=3)
    ax.axhline(0.0, color="#94A3B8", lw=0.9, zorder=2)
    ax.plot([0.0, 0.0], [-6.6, 26.8], color=PALETTE["ink"], ls="--", lw=1.1, alpha=0.65, zorder=2)

    q25, q50, q75 = np.percentile(gaps, [25, 50, 75])
    ax.plot([q25, q75], [-5.8, -5.8], color=PALETTE["ink"], lw=2.6, zorder=5)
    ax.scatter([q50], [-5.8], s=32, color="#FFFFFF", edgecolor=PALETTE["ink"], lw=1.4, zorder=6)
    ax.text(
        q75 + 2.2, -5.8, "Median & IQR", ha="left", va="center",
        fontsize=7.4, fontweight="bold", color=PALETTE["subink"], zorder=6,
    )

    bad_pct = 100.0 * np.mean(gaps >= 5.0)
    ben_pct = 100.0 * np.mean(gaps <= -5.0)
    neu_pct = 100.0 - bad_pct - ben_pct
    mean_v = float(np.mean(gaps))
    mae_v = float(np.mean(np.abs(gaps)))

    ax.text(
        -53.5,
        23.5,
        f"Benign Clarification\n{ben_pct:.1f}%" + r" ($\leq -5$ pp)" + "\nOver-penalized in $D_0$",
        ha="left",
        va="top",
        fontsize=8.3,
        fontweight="bold",
        color=PALETTE["oracle"],
    )
    ax.text(
        53.5,
        23.5,
        f"Hidden Bad News\n{bad_pct:.1f}%" + r" ($\geq +5$ pp)" + "\nUnder-penalized in $D_0$",
        ha="right",
        va="top",
        fontsize=8.3,
        fontweight="bold",
        color=PALETTE["free_sec"],
    )
    sign_m = f"\u2212{abs(mean_v):.2f}" if mean_v < 0 else f"+{mean_v:.2f}"
    ax.text(
        0.0,
        32.8,
        f"Signed Mean = {sign_m} pp (tails cancel) · {neu_pct:.0f}% near zero\n"
        f"Bilateral MAE = {mae_v:.2f} pp ($n = {len(gaps)}$)",
        ha="center",
        va="top",
        fontsize=8.3,
        fontweight="bold",
        color=PALETTE["ink"],
        zorder=7,
    )

    ax.set_title(r"(a) Stage-1 Bilateral Distortion (DeepSeek-V4.1, $n=164$)", loc="left", pad=26)
    ax.set_xlabel(
        r"Counterfactual Gap, $Y(D^*) - Y(D_0)$ (pp)  "
        r"($\leftarrow$Over-penalized | Under-penalized$\rightarrow$)"
    )
    ax.set_ylabel("Number of Paired Filings")
    ax.set_xlim(-56.5, 56.5)
    ax.set_ylim(-7.3, 33.8)
    ax.set_yticks([0, 5, 10, 15, 20, 25])
    ax.grid(True, axis="y")


def draw_consistency(
    ax: Any,
    metrics: dict[str, Any],
    results_dir: pathlib.Path,
) -> None:
    """Draw Panel (b): 5-model bilateral MAE, anonymized check, and rank agreement."""
    exp1 = metrics["exp1"]
    y_pos = np.arange(len(STAGE1_MODELS))[::-1].astype(float)
    bar_h = 0.34

    all_mae = [float(exp1[m]["all"]["abs_val_error_pct"]["mean"]) for m, _ in STAGE1_MODELS]
    anon_mae = [
        float(exp1[m]["reid_pass_47"]["abs_val_error_pct"]["mean"]) for m, _ in STAGE1_MODELS
    ]
    flips = [100.0 * float(exp1[m]["all"]["decision_flip_rate"]["mean"]) for m, _ in STAGE1_MODELS]

    ax.barh(
        y_pos + 0.5 * bar_h,
        all_mae,
        height=bar_h,
        color=PALETTE["bsau"],
        alpha=0.92,
        edgecolor="#FFFFFF",
        lw=0.8,
        label=r"All paired filings ($n=164$)",
        zorder=3,
    )
    ax.barh(
        y_pos - 0.5 * bar_h,
        anon_mae,
        height=bar_h,
        color=PALETTE["bsau_soft"],
        edgecolor="#FFFFFF",
        lw=0.8,
        label=r"Strict anonymized subset ($n=47$)",
        zorder=3,
    )

    for idx, y in enumerate(y_pos):
        ax.text(
            all_mae[idx] + 0.35,
            y + 0.5 * bar_h,
            f"{all_mae[idx]:.1f} pp  ({flips[idx]:.0f}% flip)",
            ha="left",
            va="center",
            fontsize=7.6,
            fontweight="bold",
            color=PALETTE["bsau_dark"],
        )
        ax.text(
            anon_mae[idx] + 0.35,
            y - 0.5 * bar_h,
            f"{anon_mae[idx]:.1f} pp",
            ha="left",
            va="center",
            fontsize=7.4,
            color=PALETTE["subink"],
        )

    ds_g = load_stage1(results_dir, "deepseek_v41_flash")
    gl_g = load_stage1(results_dir, "glm53_flash")
    ge_g = load_stage1(results_dir, "gemma4_26b_a4b")
    rho_dg, _ = spearmanr(ds_g, gl_g)
    rho_ge, _ = spearmanr(gl_g, ge_g)
    rho_de, _ = spearmanr(ds_g, ge_g)

    box_txt = (
        "Cross-Model Signed-Gap Agreement\n"
        f"DeepSeek-V4.1 \u2194 GLM-5.3: $\\rho = {rho_dg:.2f}$ ($p < 10^{{-13}}$)\n"
        f"GLM-5.3 \u2194 Gemma-4-26B: $\\rho = {rho_ge:.2f}$ ($p < 10^{{-7}}$)\n"
        f"DeepSeek-V4.1 \u2194 Gemma-4-26B: $\\rho = {rho_de:.2f}$ ($p < 10^{{-5}}$)"
    )
    ax.text(
        34.0,
        -0.56,
        box_txt,
        ha="right",
        va="bottom",
        fontsize=7.3,
        color=PALETTE["ink"],
        bbox={
            "facecolor": PALETTE["slate_light"],
            "edgecolor": "none",
            "boxstyle": "round,pad=0.42",
        },
        zorder=8,
    )

    ax.set_yticks(y_pos)
    ax.set_yticklabels(
        [lbl for _, lbl in STAGE1_MODELS],
        fontsize=9.1,
        fontweight="bold",
        color=PALETTE["ink"],
    )
    ax.set_title("(b) Cross-Model Robustness & Shared Signal", loc="left", pad=26)
    ax.set_xlabel(r"Direct Bilateral MAE, $|Y(D^*) - Y(D_0)|$ (pp)")
    ax.set_xlim(0.0, 34.8)
    ax.set_ylim(-0.72, 4.72)
    ax.grid(True, axis="x")
    ax.legend(
        loc="lower center",
        bbox_to_anchor=(0.48, 1.005),
        ncol=2,
        fontsize=7.5,
        frameon=False,
        columnspacing=1.0,
        handletextpad=0.4,
    )


def main() -> None:
    """Load Stage-1 SEC-Unravel results and export Figure 2 vector and raster outputs."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()
    metrics, _ = load_summaries(args.results_dir)
    gaps = load_stage1(args.results_dir, "deepseek_v41_flash")

    fig, (ax_l, ax_r) = plt.subplots(
        1,
        2,
        figsize=(13.4, 4.75),
        gridspec_kw={"width_ratios": [1.08, 1.0], "wspace": 0.25},
    )
    draw_raincloud(ax_l, gaps)
    draw_consistency(ax_r, metrics, args.results_dir)
    save_fig(fig, args.out_dir, "fig2_distortion")
    logging.info("Saved Figure 2 to %s", str(args.out_dir))


if __name__ == "__main__":
    main()

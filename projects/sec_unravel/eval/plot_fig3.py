"""Render Figure 3: Three-Model Recall vs. Complete-Filing False Alarm Arrow Plot.

Plots incomplete-filing true-fact recall (x-axis) against complete-filing false
alarm rate (y-axis) with Raw -> +Filter arrows across DeepSeek, GLM, and Gemma.
"""

import json
import logging
import pathlib
import argparse
from typing import Any

import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch

from .paper_theme import PALETTE, save_fig, apply_theme


MODEL_PANELS: tuple[tuple[str, str], ...] = (
    ("deepseek_v41_flash", "(a) DeepSeek-V4.1-Flash"),
    ("glm53_flash", "(b) GLM-5.3-Flash"),
    ("gemma4_26b_a4b", "(c) Gemma-4-26B-A4B"),
)
ROLE_STYLE: dict[str, tuple[str, str, str]] = {
    "free_sec": ("free_sec", "#B83227", "o"),
    "short_seller": ("short_seller", "#C96A16", "^"),
    "oracle_full": ("oracle_full", "#0F766E", "D"),
}
FILTER_MAP: dict[str, str] = {
    "free_sec": "freesec_filter",
    "short_seller": "short_seller+Filter",
    "oracle_full": "oracle_full+Filter",
}
DIRECT_POS: dict[str, tuple[float, float]] = {
    "deepseek_v41_flash": (3.0, 27.5),
    "glm53_flash": (3.0, 19.5),
    "gemma4_26b_a4b": (2.5, 3.8),
}
CALLOUT_POS: dict[tuple[str, str], tuple[float, float, float]] = {
    ("deepseek_v41_flash", "free_sec"): (21.0, 72.0, 0.52),
    ("deepseek_v41_flash", "short_seller"): (23.0, 91.0, 0.30),
    ("deepseek_v41_flash", "oracle_full"): (73.5, 63.0, 0.45),
    ("glm53_flash", "free_sec"): (25.0, 62.0, 0.48),
    ("glm53_flash", "short_seller"): (29.0, 88.0, 0.24),
    ("glm53_flash", "oracle_full"): (72.0, 5.2, 0.96),
    ("gemma4_26b_a4b", "free_sec"): (55.0, 78.0, 0.35),
    ("gemma4_26b_a4b", "short_seller"): (14.5, 73.5, 0.02),
    ("gemma4_26b_a4b", "oracle_full"): (61.0, 34.0, 0.48),
}


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for Figure 3 core arrow plot."""
    parser = argparse.ArgumentParser(description="Render Figure 3 core arrow plot.")
    parser.add_argument(
        "--tables", default="projects/sec_unravel/results/frozen_tables.json"
    )
    parser.add_argument("--out-dir", default="projects/sec_unravel/docs/figures")
    return parser


def draw_panel(ax: Any, mod: str, title: str, m_data: dict[str, Any], show_ylabel: bool) -> None:
    """Render one model subplot showing Direct noise floor and Raw -> +Filter arrows."""
    dir_x = 100.0 * float(m_data["direct"]["recall_true"])
    dir_y = 100.0 * float(m_data["direct"]["false_alarm"])
    pla_x = 100.0 * float(m_data["placebo"]["recall_true"])
    pla_y = 100.0 * float(m_data["placebo"]["false_alarm"])

    ax.axhspan(0.0, dir_y + 4.5, color="#ECFDF5", alpha=0.65, zorder=0)
    ax.axhline(
        dir_y,
        color=PALETTE["slate"],
        linestyle="--",
        linewidth=1.15,
        alpha=0.85,
        zorder=1,
    )
    ax.grid(True, zorder=0)

    ax.scatter(
        [pla_x],
        [pla_y],
        s=58,
        marker="s",
        facecolor="#FFFFFF",
        edgecolor=PALETTE["slate_muted"],
        linewidth=1.4,
        zorder=3,
    )
    ax.scatter(
        [dir_x],
        [dir_y],
        s=74,
        marker="s",
        facecolor=PALETTE["slate"],
        edgecolor="#FFFFFF",
        linewidth=1.0,
        zorder=4,
    )
    dx_d, dy_d = DIRECT_POS[mod]
    ax.text(
        dx_d,
        dy_d,
        f"Direct ({dir_y:.1f}%)",
        fontsize=8.4,
        color=PALETTE["slate"],
        fontweight="bold",
        ha="left",
        va="center",
    )

    for raw_c, (label, color, marker) in ROLE_STYLE.items():
        flt_c = FILTER_MAP[raw_c]
        x0 = 100.0 * float(m_data[raw_c]["recall_true"])
        y0 = 100.0 * float(m_data[raw_c]["false_alarm"])
        x1 = 100.0 * float(m_data[flt_c]["recall_true"])
        y1 = 100.0 * float(m_data[flt_c]["false_alarm"])

        arrow = FancyArrowPatch(
            (x0, y0),
            (x1, y1),
            arrowstyle="-|>,head_length=6.5,head_width=4.0",
            color=color,
            linewidth=2.1,
            alpha=0.88,
            shrinkA=6.5,
            shrinkB=6.5,
            zorder=4,
        )
        ax.add_patch(arrow)

        ax.scatter(
            [x0],
            [y0],
            s=92,
            marker=marker,
            facecolor="#FFFFFF",
            edgecolor=color,
            linewidth=2.1,
            zorder=5,
        )
        ax.scatter(
            [x1],
            [y1],
            s=105,
            marker=marker,
            facecolor=color,
            edgecolor="#FFFFFF",
            linewidth=1.2,
            zorder=6,
        )

        tx, ty, frac = CALLOUT_POS[(mod, raw_c)]
        ax_x = x0 + frac * (x1 - x0)
        ax_y = y0 + frac * (y1 - y0)
        ax.annotate(
            label,
            xy=(ax_x, ax_y),
            xytext=(tx, ty),
            fontsize=8.5,
            fontweight="bold",
            color=color,
            ha="center",
            va="center",
            arrowprops={
                "arrowstyle": "-",
                "color": color,
                "lw": 0.85,
                "alpha": 0.55,
                "shrinkA": 2.0,
                "shrinkB": 3.0,
            },
            zorder=7,
        )

    ax.set_xlim(0.0, 86.0)
    ax.set_ylim(0.0, 102.0)
    ax.set_title(title, loc="left", pad=9)
    ax.set_xlabel("Incomplete-Filing Recall (D₀, %) →")
    if show_ylabel:
        ax.set_ylabel("← Complete-Filing False Alarm (D_full, %)")


def main() -> None:
    """Render Figure 3 across all three evaluated model families."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = build_parser().parse_args()
    apply_theme()

    tables = json.loads(pathlib.Path(args.tables).read_text(encoding="utf-8"))
    t2_models = tables["table2_full164"]["models"]

    fig, axes = plt.subplots(1, 3, figsize=(12.2, 4.35), sharey=True)
    fig.subplots_adjust(wspace=0.10, top=0.80)

    for idx, (mod, title) in enumerate(MODEL_PANELS):
        draw_panel(axes[idx], mod, title, t2_models[mod], show_ylabel=(idx == 0))

    legend_handles = [
        Line2D([0], [0], marker="o", color="none", label="Raw Interrogation (Unfiltered)",
               markerfacecolor="#FFFFFF", markeredgecolor="#334155", markeredgewidth=1.9,
               markersize=7.5),
        Line2D([0], [0], marker="o", color="none", label="+ Sufficiency Filter",
               markerfacecolor="#334155", markeredgecolor="#FFFFFF", markersize=8.5),
        Line2D([0], [0], marker="o", color="#B83227", linewidth=2.0, label="free_sec",
               markerfacecolor="#B83227", markersize=6.5),
        Line2D([0], [0], marker="^", color="#C96A16", linewidth=2.0, label="short_seller",
               markerfacecolor="#C96A16", markersize=7.0),
        Line2D([0], [0], marker="D", color="#0F766E", linewidth=2.0, label="oracle_full",
               markerfacecolor="#0F766E", markersize=6.2),
        Line2D([0], [0], marker="s", color=PALETTE["slate"], linestyle="--", linewidth=1.1,
               label="Direct & Noise Floor", markerfacecolor=PALETTE["slate"], markersize=6.5),
    ]
    fig.legend(
        handles=legend_handles,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.99),
        ncol=6,
        frameon=True,
        facecolor="#F8FAFC",
        edgecolor="#CBD5E1",
        fontsize=8.7,
    )

    save_fig(fig, pathlib.Path(args.out_dir), "fig3_core")
    logging.info("Saved Figure 3 to %s", args.out_dir)


if __name__ == "__main__":
    main()

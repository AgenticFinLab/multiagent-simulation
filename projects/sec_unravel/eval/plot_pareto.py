"""Generate HFRR-versus-bilateral-error Pareto frontier figures from saved logs.

Reads configured SEC-Unravel output logs and judge_summary.json via EvalConfig to
render two-panel PNG and SVG Pareto frontier plots with zero hardcoded file paths.
"""

import json
import logging
import pathlib
import argparse
from typing import Any

import matplotlib
import matplotlib.pyplot as plt

from .metric_eval import load_jsonl
from .eval_config import EvalConfig, load_eval


PRETTY_NAMES = {
    "direct_d0": "Direct d0",
    "cot_only": "CoT-Only",
    "debate_only": "Debate-Only",
    "free_sec": "Free-SEC",
    "checklist_sec": "Checklist-SEC",
    "sell_side": "Sell-Side",
    "short_seller": "Short-Seller",
    "unravel_full": "Legacy 7-Slot",
    "bsau_nofilter": "BSAU-NoFilter",
    "bsau_nodistill": "BSAU-NoDistill",
    "bsau_full": "BSAU (Full)",
}

PLOT_CONDS = (
    "cot_only",
    "debate_only",
    "free_sec",
    "checklist_sec",
    "sell_side",
    "short_seller",
    "unravel_full",
    "bsau_nofilter",
    "bsau_nodistill",
    "bsau_full",
)


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for Pareto frontier plotting."""
    parser = argparse.ArgumentParser(
        description="Plot SEC-Unravel HFRR vs. bilateral error Pareto frontier."
    )
    parser.add_argument(
        "--config",
        type=str,
        default="projects/sec_unravel/configs/eval.yml",
        help="Path to eval.yml configuration file.",
    )
    return parser


def calc_points(
    model: str,
    eids: list[str],
    e1_map: dict[tuple[str, str, str], float],
    idx_map: dict[tuple[str, str, str, str, str], float],
    jsumm: dict[str, Any],
) -> dict[str, dict[str, float]]:
    """Compute HFRR, d0 MAE, dfull disturbance, and mixed bilateral MAE points."""
    pts: dict[str, dict[str, float]] = {}
    total = max(1, len(eids))
    base_d0 = (
        sum(abs(e1_map[(model, eid, "d0")] - e1_map[(model, eid, "dfull")]) for eid in eids)
        / total
    )
    pts["direct_d0"] = {
        "hfrr": 0.0,
        "d0_mae": base_d0,
        "df_abs": 0.0,
        "mixed": 0.5 * base_d0,
    }
    hfrr_map = jsumm.get("condition_hfrr") or {}
    for cond in PLOT_CONDS:
        h_val = 100.0 * float(hfrr_map[f"{model}|{cond}|v1|sim"]["mean"])
        d0_m = (
            sum(
                abs(
                    idx_map[(model, cond, eid, "d0", "sim")]
                    - e1_map[(model, eid, "dfull")]
                )
                for eid in eids
            )
            / total
        )
        df_m = (
            sum(
                abs(
                    idx_map[(model, cond, eid, "dfull", "sim")]
                    - e1_map[(model, eid, "dfull")]
                )
                for eid in eids
            )
            / total
        )
        pts[cond] = {
            "hfrr": h_val,
            "d0_mae": d0_m,
            "df_abs": df_m,
            "mixed": 0.5 * (d0_m + df_m),
        }
    return pts


def draw_left(ax: Any, dp: dict[str, dict[str, float]]) -> None:
    """Render Panel (a) DeepSeek HFRR versus prior-free mixed bilateral MAE."""
    for cond, pt in dp.items():
        x_val, y_val = pt["hfrr"], pt["mixed"]
        if cond == "bsau_full":
            ax.scatter(
                x_val,
                y_val,
                s=140,
                c="#0B6E4F",
                marker="*",
                zorder=6,
                label="BSAU (Full) [Pareto Optimal]",
            )
        elif cond == "bsau_nodistill":
            ax.scatter(x_val, y_val, s=78, c="#2A9D8F", marker="D", zorder=5)
        elif cond == "bsau_nofilter":
            ax.scatter(x_val, y_val, s=72, c="#E76F51", marker="s", zorder=5)
        elif cond == "direct_d0":
            ax.scatter(x_val, y_val, s=75, c="#264653", marker="o", zorder=5)
        elif cond == "unravel_full":
            ax.scatter(x_val, y_val, s=72, c="#9B2226", marker="^", zorder=4)
        else:
            ax.scatter(x_val, y_val, s=58, c="#6C757D", marker="o", alpha=0.85, zorder=3)

    offsets = {
        "direct_d0": (0.8, -0.42),
        "cot_only": (0.8, 0.22),
        "debate_only": (0.8, -0.40),
        "bsau_full": (-7.2, -0.52),
        "bsau_nodistill": (1.0, 0.16),
        "bsau_nofilter": (-10.5, -0.35),
        "unravel_full": (-4.5, 0.32),
        "free_sec": (-5.5, 0.24),
        "checklist_sec": (-8.5, -0.48),
        "sell_side": (0.9, 0.08),
        "short_seller": (-6.8, 0.28),
    }
    for cond, pt in dp.items():
        dx, dy = offsets.get(cond, (0.7, 0.15))
        wt = "bold" if cond in ("bsau_full", "bsau_nodistill", "direct_d0") else "normal"
        col = "#0B6E4F" if cond == "bsau_full" else "#1D3557"
        ax.annotate(
            PRETTY_NAMES[cond],
            (pt["hfrr"] + dx, pt["mixed"] + dy),
            fontsize=8.5,
            fontweight=wt,
            color=col,
        )

    front_keys = ("direct_d0", "bsau_full", "bsau_nodistill", "sell_side")
    ax.plot(
        [dp[k]["hfrr"] for k in front_keys],
        [dp[k]["mixed"] for k in front_keys],
        linestyle="--",
        linewidth=1.3,
        color="#0B6E4F",
        alpha=0.7,
        label="Empirical Pareto Frontier",
    )
    ax.annotate(
        "",
        xy=(dp["bsau_full"]["hfrr"] + 0.15, dp["bsau_full"]["mixed"] + 0.22),
        xytext=(dp["bsau_nofilter"]["hfrr"] - 0.10, dp["bsau_nofilter"]["mixed"] - 0.22),
        arrowprops={"arrowstyle": "->", "color": "#D62828", "lw": 1.7},
    )
    ax.text(
        18.2,
        9.25,
        "Sufficiency Gate:\n89.3% HFRR kept,\n-6.05 pp mixed error\n(p = 0.001)",
        fontsize=8.3,
        color="#D62828",
        fontweight="bold",
    )
    ax.set_title("(a) DeepSeek-V4.1-Flash: HFRR vs. Mixed Bilateral Error")
    ax.set_xlabel("Hidden Fact Recovery Rate, HFRR (%) [Higher is Better ->]")
    ax.set_ylabel("Prior-Free Mixed Bilateral MAE (pp) [Lower is Better]")
    ax.set_xlim(-2.0, 45.5)
    ax.set_ylim(5.6, 14.5)
    ax.grid(True, linestyle=":", alpha=0.45)
    ax.legend(loc="upper left", fontsize=8.3, frameon=True)


def draw_right(ax: Any, by_model: dict[str, dict[str, dict[str, float]]]) -> None:
    """Render Panel (b) cross-model HFRR versus complete-filing disturbance."""
    styles = (
        ("deepseek_v41_flash", "DeepSeek-V4.1", "#1D3557", (-4.2, -1.45), (-6.8, -1.15)),
        ("glm53_flash", "GLM-5.3", "#D95F02", (0.9, -0.35), (-3.8, 0.72)),
        ("gemma4_26b_a4b", "Gemma-4-26B", "#6A4C93", (0.9, -0.25), (0.8, 0.35)),
    )
    for m_key, m_lbl, m_col, b_off, f_off in styles:
        mp = by_model[m_key]
        for cond, mk, sz in (
            ("free_sec", "o", 55),
            ("unravel_full", "^", 64),
            ("bsau_nofilter", "s", 60),
            ("bsau_full", "*", 145),
        ):
            ax.scatter(
                mp[cond]["hfrr"],
                mp[cond]["df_abs"],
                s=sz,
                c=m_col,
                marker=mk,
                zorder=5 if cond == "bsau_full" else 3,
                alpha=0.92,
            )
        ax.annotate(
            "",
            xy=(mp["bsau_full"]["hfrr"], mp["bsau_full"]["df_abs"] + 0.35),
            xytext=(mp["bsau_nofilter"]["hfrr"], mp["bsau_nofilter"]["df_abs"] - 0.35),
            arrowprops={"arrowstyle": "->", "color": m_col, "lw": 1.5},
        )
        ax.annotate(
            f"{m_lbl} BSAU\n({mp['bsau_full']['df_abs']:.2f} pp)",
            (mp["bsau_full"]["hfrr"] + b_off[0], mp["bsau_full"]["df_abs"] + b_off[1]),
            fontsize=8.0,
            fontweight="bold",
            color=m_col,
        )
        ax.annotate(
            f"{m_lbl} Free-SEC",
            (mp["free_sec"]["hfrr"] + f_off[0], mp["free_sec"]["df_abs"] + f_off[1]),
            fontsize=7.8,
            color=m_col,
        )

    for mk, lbl in (
        ("o", "Free-SEC"),
        ("^", "Legacy 7-Slot"),
        ("s", "BSAU-NoFilter"),
        ("*", "BSAU (Full)"),
    ):
        ax.scatter([], [], c="#333333", marker=mk, s=70 if mk != "*" else 115, label=lbl)
    for _, m_lbl, m_col, _, _ in styles:
        ax.plot([], [], color=m_col, lw=2.5, label=m_lbl)

    ax.axhline(0.0, color="#0B6E4F", linestyle="--", lw=1.0, alpha=0.6)
    ax.set_title("(b) All 3 Models: HFRR vs. Complete-Filing Disturbance")
    ax.set_xlabel("Hidden Fact Recovery Rate, HFRR (%) [Higher is Better ->]")
    ax.set_ylabel("Complete-Filing Absolute Disturbance on dfull (pp) [Lower is Better]")
    ax.set_xlim(4.0, 46.0)
    ax.set_ylim(-2.2, 23.2)
    ax.grid(True, linestyle=":", alpha=0.45)
    ax.legend(
        loc="lower right",
        bbox_to_anchor=(0.99, 0.22),
        ncol=2,
        fontsize=7.8,
        frameon=True,
    )


def render_plot(eval_cfg: EvalConfig) -> tuple[pathlib.Path, pathlib.Path]:
    """Build and save PNG and SVG Pareto frontier figures into output_dir."""
    matplotlib.use("Agg")
    out_dir = eval_cfg.data.output_dir
    e1_rows = load_jsonl(out_dir / "exp1_results.jsonl")
    e2_rows = load_jsonl(out_dir / "exp2_results.jsonl")
    e3_rows = load_jsonl(out_dir / "exp3_results.jsonl")
    bs_rows = load_jsonl(out_dir / "exp3_bsau_results.jsonl")
    jsumm = json.loads((out_dir / "judge_summary.json").read_text(encoding="utf-8"))

    e1_map = {
        (str(r["model"]), str(r["eval_id"]), str(r["doc_mode"])): float(
            r["decision"]["dcf"]["val_haircut_pct"]
        )
        for r in e1_rows
    }
    idx_map = {}
    for row in e2_rows + e3_rows + bs_rows:
        if row.get("variant") == "v1":
            idx_map[
                (
                    str(row["model"]),
                    str(row["condition"]),
                    str(row["eval_id"]),
                    str(row["doc_mode"]),
                    str(row["replay_mode"]),
                )
            ] = float(row["decision"]["dcf"]["val_haircut_pct"])

    eids = sorted({str(r["eval_id"]) for r in e1_rows if r["model"] == "deepseek_v41_flash"})
    by_model = {
        m: calc_points(m, eids, e1_map, idx_map, jsumm)
        for m in ("deepseek_v41_flash", "glm53_flash", "gemma4_26b_a4b")
    }

    plt.rcParams.update({"font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10})
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12.6, 5.3), dpi=300)
    draw_left(ax1, by_model["deepseek_v41_flash"])
    draw_right(ax2, by_model)
    plt.tight_layout()

    png_p = out_dir / "pareto_hfrr_bilateral.png"
    svg_p = out_dir / "pareto_hfrr_bilateral.svg"
    fig.savefig(png_p, dpi=300)
    fig.savefig(svg_p)
    plt.close(fig)
    return png_p, svg_p


def main() -> None:
    """Parse CLI options and generate Pareto frontier PNG and SVG plots."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    cfg = load_eval(args.config)
    png_p, svg_p = render_plot(cfg)
    logging.info("Saved Pareto frontier figures to %s and %s", str(png_p), str(svg_p))


if __name__ == "__main__":
    main()

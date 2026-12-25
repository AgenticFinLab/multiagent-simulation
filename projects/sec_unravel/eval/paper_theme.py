"""Shared editorial color palette, Matplotlib styling, and result loaders.

Provides the unified print-safe editorial palette, STIX-sans mathematical
typography, vector export settings, and deterministic data loaders for
Figures 2 through 5.
"""

import json
import logging
import pathlib
from typing import Any

import numpy as np
import matplotlib as mpl
import matplotlib.pyplot as plt


PALETTE = {
    "bsau": "#1D4E89",
    "bsau_light": "#E8F0FA",
    "bsau_soft": "#B7D0EC",
    "bsau_mid": "#4A89C7",
    "bsau_dark": "#143763",
    "nodistill": "#4A89C7",
    "nodistill_light": "#DCEBFA",
    "nofilter": "#C97A16",
    "nofilter_light": "#FDEFD9",
    "oracle": "#0F766E",
    "oracle_light": "#E4F4F2",
    "free_sec": "#B83227",
    "free_sec_light": "#FCEBE9",
    "rule_ledger": "#7F1D1D",
    "short_seller": "#C44D40",
    "checklist": "#D66853",
    "sell_side": "#E08E79",
    "slate": "#475569",
    "slate_muted": "#94A3B8",
    "slate_light": "#F8FAFC",
    "ink": "#0F172A",
    "subink": "#475569",
    "grid": "#E2E8F0",
}

MODEL_LABELS = {
    "deepseek_v41_flash": "DeepSeek-V4.1",
    "glm53_flash": "GLM-5.3",
    "gemma4_26b_a4b": "Gemma-4-26B",
}

CORE_MODELS = (
    "deepseek_v41_flash",
    "glm53_flash",
    "gemma4_26b_a4b",
)


def apply_theme() -> None:
    """Apply unified Nature/Economist typography and vector export defaults."""
    logging.getLogger("fontTools").setLevel(logging.WARNING)
    mpl.use("Agg")
    plt.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": ["Segoe UI", "Helvetica Neue", "DejaVu Sans", "Arial"],
            "mathtext.fontset": "stixsans",
            "axes.edgecolor": "#94A3B8",
            "axes.linewidth": 0.85,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.titleweight": "bold",
            "axes.titlesize": 11.4,
            "axes.labelsize": 10.2,
            "axes.labelcolor": PALETTE["ink"],
            "xtick.color": PALETTE["subink"],
            "ytick.color": PALETTE["subink"],
            "xtick.labelsize": 9.2,
            "ytick.labelsize": 9.2,
            "grid.linestyle": "-",
            "grid.alpha": 0.65,
            "grid.color": PALETTE["grid"],
            "grid.linewidth": 0.65,
            "figure.facecolor": "#FFFFFF",
            "axes.facecolor": "#FFFFFF",
            "savefig.facecolor": "#FFFFFF",
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
        }
    )


def load_summaries(results_dir: pathlib.Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load metrics_summary.json and judge_summary.json from results directory."""
    metrics = json.loads((results_dir / "metrics_summary.json").read_text(encoding="utf-8"))
    judge = json.loads((results_dir / "judge_summary.json").read_text(encoding="utf-8"))
    return metrics, judge


def merge_exp(metrics: dict[str, Any]) -> dict[str, Any]:
    """Merge exp2, exp3, and exp3_bsau dictionaries into one lookup map."""
    merged: dict[str, Any] = {}
    for bucket in ("exp2", "exp3", "exp3_bsau"):
        merged.update(metrics.get(bucket, {}))
    return merged


def get_slice(entry: dict[str, Any]) -> dict[str, Any]:
    """Return the 'all' metric slice from an experiment summary entry."""
    return entry.get("all", entry)


def collect_points(
    metrics: dict[str, Any],
    judge: dict[str, Any],
    model: str,
) -> dict[str, dict[str, float]]:
    """Extract D0 MAE, D* shift, mixed error, and HFRR for one model."""
    merged = merge_exp(metrics)
    hfrr_map = judge["condition_hfrr"]
    d0_dir = float(metrics["exp1"][model]["all"]["abs_val_error_pct"]["mean"])
    pts: dict[str, dict[str, float]] = {
        "direct_d0": {"d0": d0_dir, "dfull": 0.0, "mixed": 0.5 * d0_dir, "hfrr": 0.0}
    }
    conds = (
        "oracle_full",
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
    for cond in conds:
        key = f"{model}|{cond}|v1|sim"
        sl = get_slice(merged[key])
        d0_v = float(sl["abs_val_error_pct"]["mean"])
        df_v = float(sl["dfull_abs_shift_pct"]["mean"]) if "dfull_abs_shift_pct" in sl else 0.0
        hf_v = 100.0 * float(hfrr_map[key]["mean"]) if key in hfrr_map else 0.0
        pts[cond] = {"d0": d0_v, "dfull": df_v, "mixed": 0.5 * (d0_v + df_v), "hfrr": hf_v}
    return pts


def load_stage1(results_dir: pathlib.Path, model: str) -> np.ndarray:
    """Load paired Y(D_full) - Y(D_0) valuation gaps for one Stage 1 model."""
    vals: dict[tuple[str, str], float] = {}
    with (results_dir / "exp1_results.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("model") == model:
                vals[(row["eval_id"], row["doc_mode"])] = float(
                    row["decision"]["dcf"]["val_haircut_pct"]
                )
    eids = sorted({eid for (eid, mode) in vals if mode == "d0"})
    # with shape: [num_paired_filings]
    gaps = np.array(
        [vals[(eid, "dfull")] - vals[(eid, "d0")] for eid in eids if (eid, "dfull") in vals],
        dtype=float,
    )
    return gaps


def load_shifts(results_dir: pathlib.Path, conds: tuple[str, ...]) -> dict[str, np.ndarray]:
    """Load pooled complete-filing absolute valuation shifts across 3 core models."""
    anchor: dict[tuple[str, str], float] = {}
    with (results_dir / "exp1_results.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            row = json.loads(line)
            if row.get("doc_mode") == "dfull" and row.get("model") in CORE_MODELS:
                anchor[(row["model"], row["eval_id"])] = float(
                    row["decision"]["dcf"]["val_haircut_pct"]
                )

    raw: dict[str, list[float]] = {cond: [] for cond in conds}
    for fname in ("exp2_results.jsonl", "exp3_results.jsonl", "exp3_bsau_results.jsonl"):
        with (results_dir / fname).open(encoding="utf-8") as handle:
            for line in handle:
                row = json.loads(line)
                cond = row.get("condition")
                if (
                    cond in raw
                    and row.get("doc_mode") == "dfull"
                    and row.get("replay_mode") == "sim"
                    and row.get("model") in CORE_MODELS
                ):
                    ref = anchor[(row["model"], row["eval_id"])]
                    cur = float(row["decision"]["dcf"]["val_haircut_pct"])
                    raw[cond].append(abs(cur - ref))

    # Each array has shape: [492] (3 models x 164 complete filings)
    return {cond: np.sort(np.array(vals, dtype=float)) for cond, vals in raw.items()}


def save_fig(fig: Any, out_dir: pathlib.Path, stem: str) -> None:
    """Save figure as vector PDF, SVG, and 300 DPI PNG in output directory.

    :param fig: Matplotlib Figure instance.
    :param out_dir: Destination figure directory.
    :param stem: Base filename without extension.

    Saved output layout:
        <out_dir>/
        |-- <stem>.pdf
        |-- <stem>.svg
        `-- <stem>.png
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_dir / f"{stem}.pdf", bbox_inches="tight", pad_inches=0.08)
    fig.savefig(out_dir / f"{stem}.svg", bbox_inches="tight", pad_inches=0.08)
    fig.savefig(out_dir / f"{stem}.png", dpi=300, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)

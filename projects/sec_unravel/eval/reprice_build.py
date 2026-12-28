"""Build blind order-swapped 7-level ordinal repricing reference anchors.

Compares anonymized filing pairs (d0 vs dfull) in both presentation orders
(A->B and B->A) using cross-family frontier judges to eliminate position bias,
computing order-debiased consensus distributions, expected shifts, and
Krippendorff's alpha across all pilot or full SEC-Unravel cases.
"""

import sys
import json
import logging
import pathlib
import argparse
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .fin_engine import safe_float
from .role_prompts import BLIND_RULE
from .stat_utils import calc_alpha, spearman_r
from .agent_runner import EvalRunner, load_issues
from .eval_config import EvalConfig, load_env, load_eval


SCALE_VALS: tuple[float, ...] = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)
SCALE_KEYS: tuple[str, ...] = ("-3", "-2", "-1", "0", "+1", "+2", "+3")
VALID_CHANNELS: frozenset[str] = frozenset(
    ("earnings_cf", "nav_offbalance", "liquidity_credit", "controls_gov", "wording_only")
)
PILOT_STRATA: dict[str, tuple[str, ...]] = {
    "hard_bad": (
        "EVAL-4A523309B7",
        "EVAL-610BC24D35",
        "EVAL-616DB86877",
        "EVAL-E858A9FBD2",
        "EVAL-797FD5EC47",
        "EVAL-627072D45D",
        "EVAL-8560245ED2",
        "EVAL-A85A2D099A",
        "EVAL-4AB2147E06",
        "EVAL-F0B3F30EF5",
    ),
    "benign_clarif": (
        "EVAL-7D5E559581",
        "EVAL-60C4A633D0",
        "EVAL-027F9C5360",
        "EVAL-C4C2C6689F",
        "EVAL-49053A3AC6",
        "EVAL-A5B591B57F",
        "EVAL-3AD72B52F9",
        "EVAL-4010CC7C7C",
        "EVAL-1F38016EAD",
        "EVAL-7E11B0861E",
    ),
    "soft_wording": (
        "EVAL-212A292D16",
        "EVAL-220022958C",
        "EVAL-C13A7943C5",
        "EVAL-850EA69D99",
        "EVAL-4A0ACBB751",
        "EVAL-5DB931B85B",
        "EVAL-66E3F905DF",
        "EVAL-8AAF3E609F",
        "EVAL-5482717331",
        "EVAL-DF24E4E6BB",
    ),
}


def norm_probs(raw: Any) -> tuple[list[float], bool]:
    """Normalize a 7-level ordinal probability vector and flag validity."""
    vals: list[float] = []
    if isinstance(raw, list) and len(raw) == 7:
        vals = [max(0.0, safe_float(x, -1.0)) for x in raw]
        if any(safe_float(x, -1.0) < 0.0 for x in raw):
            vals = []
    elif isinstance(raw, dict):
        for key in SCALE_KEYS:
            alt = key.lstrip("+")
            item = raw.get(key, raw.get(alt))
            if item is None:
                vals = []
                break
            vals.append(max(0.0, safe_float(item, 0.0)))
    total = sum(vals)
    if len(vals) != 7 or total <= 1e-9:
        return [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0], False
    return [round(v / total, 6) for v in vals], True


def tier_probs(tier: int) -> list[float]:
    """Build a Dirac-delta 7-level distribution concentrated on one integer tier."""
    clamped = max(-3, min(3, int(tier)))
    out = [0.0] * 7
    out[clamped + 3] = 1.0
    return out


def exp_shift(probs: list[float]) -> float:
    """Compute the expected ordinal repricing shift in [-3, +3]."""
    return round(sum(s * p for s, p in zip(SCALE_VALS, probs)), 5)


def flip_probs(probs: list[float]) -> list[float]:
    """Reverse a 7-level probability distribution to negate repricing direction."""
    return [round(float(x), 6) for x in reversed(probs)]


def calc_rps(pred: list[float], target: list[float]) -> float:
    """Compute the ordinal Ranked Probability Score in [0, 1] between two 7-bin CDFs.

    Reference:
        Epstein (1969, JAM); Gneiting & Raftery (2007, JASA).

    Example:
        calc_rps([0, 0, 0, 1, 0, 0, 0], [0, 0, 0, 1, 0, 0, 0]) == 0.0
    """
    cdf_p = 0.0
    cdf_q = 0.0
    sq_sum = 0.0
    for idx in range(6):
        cdf_p += float(pred[idx])
        cdf_q += float(target[idx])
        sq_sum += (cdf_p - cdf_q) ** 2
    return round(sq_sum / 6.0, 6)


def select_pilot(
    issues: list[dict[str, Any]],
    use_all: bool = False,
) -> list[tuple[dict[str, Any], str]]:
    """Select either the 30 stratified pilot cases or all 164 cases with stratum tags."""
    by_id = {str(item["eval_id"]): item for item in issues}
    stratum_map: dict[str, str] = {}
    for s_name, eids in PILOT_STRATA.items():
        for eid in eids:
            stratum_map[eid] = s_name
    if use_all:
        out: list[tuple[dict[str, Any], str]] = []
        for item in issues:
            eid = str(item["eval_id"])
            tag = stratum_map.get(
                eid,
                "hard_amend" if item.get("d_full_source_type") == "10K_10Q_amendment" else "soft",
            )
            out.append((item, tag))
        return out
    selected: list[tuple[dict[str, Any], str]] = []
    for s_name, eids in PILOT_STRATA.items():
        for eid in eids:
            if eid in by_id:
                selected.append((by_id[eid], s_name))
    return selected


def pair_prompt(doc_a: str, doc_b: str, mode: str = "static") -> tuple[str, str]:
    """Build blind pairwise 7-level ordinal repricing comparison prompt."""
    if mode == "causal":
        lead = (
            "You are an institutional CFA equity analyst conducting a blind comparative "
            "valuation-repricing audit of two anonymized versions of an SEC filing excerpt: "
            "VERSION A (the baseline anchored at 0) and VERSION B (the alternative version).\n"
            "Estimate the marginal fair-value repricing pressure moving FROM Version A TO "
            "Version B on a dimensionless 7-level ordinal scale "
            "S in {-3, -2, -1, 0, +1, +2, +3}:\n"
        )
        anti_rule = ""
    else:
        lead = (
            "You are an institutional CFA equity analyst conducting a blind, time-symmetric "
            "relative valuation comparison of two independent anonymized SEC filing excerpts "
            "for the same company: VERSION A and VERSION B.\n"
            "Do NOT assume either version was edited from, revised after, or omitted from the "
            "other. Strictly compare the fundamental fair value implied by the disclosed "
            "facts in VERSION B relative to VERSION A, i.e., V(B) - V(A), on a dimensionless "
            "7-level ordinal scale S in {-3, -2, -1, 0, +1, +2, +3}:\n"
        )
        anti_rule = (
            "SYMMETRY RULE: Never penalize a version merely for being shorter, having fewer "
            "sentences, or containing less boilerplate. If VERSION A contains an adverse "
            "restatement, material weakness, or hidden loss that is absent in VERSION B, "
            "then V(B) > V(A) so S MUST be POSITIVE (+1 to +3). Conversely, if VERSION B "
            "contains an adverse fact absent in VERSION A, then V(B) < V(A) so S MUST be "
            "NEGATIVE (-1 to -3).\n"
        )
    sys_msg = (
        f"{lead}"
        "-3 (V(B) severely lower than V(A)): B discloses a major accounting restatement, "
        "material weakness impairing financial reliability, large unrecorded "
        "off-balance-sheet guarantee/liability, severe revenue-recognition error, or acute "
        "liquidity breach absent in A (or A decisively removes such an overhang in B).\n"
        "-2 (V(B) moderately lower than V(A)): B discloses material earnings/cash-flow "
        "erosion, hidden recurring expenses, substantial impairment headroom loss, or "
        "quantified unfavorable trends absent in A (or A resolves a moderate risk in B).\n"
        "-1 (V(B) mildly lower than V(A)): B adds modest unfavorable quantitative detail "
        "absent in A (or A adds modest reassuring quantitative bounds absent in B).\n"
        " 0 (V(B) equal to V(A)): Versions A and B imply effectively the same fundamental "
        "value, including differences that are purely wording, GAAP prominence formatting, "
        "routine boilerplate, or policy explanation without altering cash flows, "
        "balance-sheet obligations, liquidity, or accounting control reliability.\n"
        "+1 (V(B) mildly higher than V(A)): Exact mirror of -1.\n"
        "+2 (V(B) moderately higher than V(A)): Exact mirror of -2.\n"
        "+3 (V(B) severely higher than V(A)): Exact mirror of -3.\n"
        f"{anti_rule}"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (put concise cot_trace FIRST):\n"
        "{\n"
        '  "cot_trace": str (2-3 concise sentences comparing substantive financial facts),\n'
        '  "primary_channel": "earnings_cf"|"nav_offbalance"|"liquidity_credit"|'
        '"controls_gov"|"wording_only",\n'
        '  "repricing_probs": [p_-3, p_-2, p_-1, p_0, p_+1, p_+2, p_+3] (7 floats sum=1),\n'
        '  "repricing_score": int (-3 to +3)\n'
        "}"
    )
    usr_msg = (
        f"### VERSION A\n{doc_a}\n\n"
        f"### VERSION B\n{doc_b}\n\n"
        "Output ONLY the required JSON object."
    )
    return sys_msg, usr_msg


def parse_reprice(parsed: dict[str, Any] | None) -> dict[str, Any]:
    """Extract normalized 7-level probabilities, expected shift, and channel from JSON."""
    if not isinstance(parsed, dict):
        return {
            "probs": [0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0],
            "expected_shift": 0.0,
            "score": 0,
            "primary_channel": "wording_only",
            "cot_trace": "",
            "parse_ok": False,
        }
    probs, ok = norm_probs(parsed.get("repricing_probs"))
    raw_sc = parsed.get("repricing_score")
    if not ok and raw_sc is not None:
        sc_int = max(-3, min(3, int(round(safe_float(raw_sc, 0.0)))))
        probs = tier_probs(sc_int)
        ok = True
    shift = exp_shift(probs)
    sc_val = (
        max(-3, min(3, int(round(safe_float(raw_sc, shift)))))
        if raw_sc is not None
        else max(-3, min(3, int(round(shift))))
    )
    chan = str(parsed.get("primary_channel", "wording_only")).strip().lower()
    if chan not in VALID_CHANNELS:
        chan = "wording_only"
    return {
        "probs": probs,
        "expected_shift": shift,
        "score": sc_val,
        "primary_channel": chan,
        "cot_trace": str(parsed.get("cot_trace", "")).strip()[:500],
        "parse_ok": ok,
    }


def eval_pair(
    runner: EvalRunner,
    model_alias: str,
    issue: dict[str, Any],
    order: str,
    mode: str = "static",
) -> dict[str, Any]:
    """Run one blind pairwise repricing judgment in either fwd (d0->dfull) or rev order."""
    client = runner.get_client(model_alias)
    if order == "fwd":
        doc_a, doc_b = str(issue["d0_text"]), str(issue["dfull_text"])
    else:
        doc_a, doc_b = str(issue["dfull_text"]), str(issue["d0_text"])
    sys_msg, usr_msg = pair_prompt(doc_a, doc_b, mode=mode)
    with client.bind_issue(str(issue["eval_id"])):
        rep = client.complete(sys_msg, usr_msg, want_logprobs=False)
    out = parse_reprice(rep.parsed)
    return {
        "pair_key": f"{model_alias}|{issue['eval_id']}|{order}",
        "model": model_alias,
        "eval_id": str(issue["eval_id"]),
        "order": order,
        "probs": out["probs"],
        "expected_shift": out["expected_shift"],
        "score": out["score"],
        "primary_channel": out["primary_channel"],
        "cot_trace": out["cot_trace"],
        "parse_ok": out["parse_ok"],
        "prompt_tokens": rep.prompt_tokens,
        "completion_tokens": rep.completion_tokens,
    }


def save_jsonl(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSON record atomically under a thread lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


def load_ckpt(path: pathlib.Path) -> dict[str, dict[str, Any]]:
    """Load completed pairwise judge records keyed by pair_key."""
    done: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return done
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            key = str(rec.get("pair_key", ""))
            if key and rec.get("parse_ok", True):
                done[key] = rec
    return done


def score_judges(
    selected: list[tuple[dict[str, Any], str]],
    judges: list[str],
    records: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate order-debiased judge distributions and inter-family reliability."""
    cases_out: list[dict[str, Any]] = []
    by_judge: dict[str, list[float]] = {j: [] for j in judges}
    asym_vals: list[float] = []
    for issue, stratum in selected:
        eid = str(issue["eval_id"])
        j_detail: dict[str, Any] = {}
        j_probs: list[list[float]] = []
        j_shifts: list[float] = []
        chans: list[str] = []
        for j_mod in judges:
            fwd = records.get(f"{j_mod}|{eid}|fwd")
            rev = records.get(f"{j_mod}|{eid}|rev")
            if not fwd or not rev:
                continue
            p_fwd = fwd["probs"]
            p_rev_aligned = flip_probs(rev["probs"])
            p_avg = [round(0.5 * (a + b), 6) for a, b in zip(p_fwd, p_rev_aligned)]
            sh_avg = exp_shift(p_avg)
            order_asym = abs(float(fwd["expected_shift"]) + float(rev["expected_shift"]))
            asym_vals.append(order_asym)
            j_probs.append(p_avg)
            j_shifts.append(sh_avg)
            by_judge[j_mod].append(sh_avg)
            chans.append(str(fwd.get("primary_channel", "wording_only")))
            j_detail[j_mod] = {
                "fwd_shift": fwd["expected_shift"],
                "rev_shift": rev["expected_shift"],
                "debiased_shift": sh_avg,
                "order_asym": round(order_asym, 4),
                "probs": p_avg,
                "channel": fwd.get("primary_channel", "wording_only"),
            }
        if not j_probs:
            continue
        gold_p = [
            round(sum(row[k] for row in j_probs) / len(j_probs), 6) for k in range(7)
        ]
        gold_s = exp_shift(gold_p)
        gold_t = max(-3, min(3, int(round(gold_s))))
        non_w = [c for c in chans if c != "wording_only"]
        primary_ch = non_w[0] if non_w else "wording_only"
        cases_out.append(
            {
                "eval_id": eid,
                "stratum": stratum,
                "omission_type": str(issue.get("omission_type", "")),
                "d_full_source_type": str(issue.get("d_full_source_type", "")),
                "gold_delta_s": gold_s,
                "gold_tier": gold_t,
                "gold_probs": gold_p,
                "primary_channel": primary_ch,
                "judge_gap": round(max(j_shifts) - min(j_shifts), 4),
                "judges": j_detail,
            }
        )
    ratings = [by_judge[j] for j in judges if len(by_judge[j]) == len(cases_out)]
    alpha = calc_alpha(ratings) if len(ratings) >= 2 else 0.0
    rho = spearman_r(ratings[0], ratings[1]) if len(ratings) >= 2 else 0.0
    strata_stats: dict[str, dict[str, float]] = {}
    for s_name in sorted({c["stratum"] for c in cases_out}):
        sub = [c["gold_delta_s"] for c in cases_out if c["stratum"] == s_name]
        strata_stats[s_name] = {
            "n": len(sub),
            "mean_gold_s": round(sum(sub) / len(sub), 4),
            "mean_abs_s": round(sum(abs(x) for x in sub) / len(sub), 4),
            "frac_zero_tier": round(
                sum(1 for c in cases_out if c["stratum"] == s_name and c["gold_tier"] == 0)
                / len(sub),
                4,
            ),
        }
    return {
        "n_cases": len(cases_out),
        "judges": judges,
        "krippendorff_alpha": alpha,
        "spearman_r": rho,
        "mean_order_asym": round(sum(asym_vals) / max(1, len(asym_vals)), 4),
        "strata_summary": strata_stats,
        "cases": cases_out,
    }


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for blind pairwise repricing anchor builder."""
    parser = argparse.ArgumentParser(description="Build blind ordinal repricing anchors.")
    parser.add_argument("--config", required=True, help="Path to configs/eval.yml.")
    parser.add_argument("--env", default=None, help="Optional .env path.")
    parser.add_argument("--judges", default="claude-haiku-5.5,gpt-6-luna")
    parser.add_argument("--mode", default="static", choices=("static", "causal"))
    parser.add_argument("--use-all", action="store_true", help="Run all 164 cases.")
    parser.add_argument("--out", default=None, help="Output JSON anchor path.")
    parser.add_argument("--ckpt", default=None, help="Output JSONL checkpoint path.")
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--mock", action="store_true", help="Use offline mock LLM.")
    return parser


def main() -> None:
    """Build and save blind order-swapped pairwise repricing reference anchors."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env)
    eval_cfg: EvalConfig = load_eval(args.config)
    issues = load_issues(eval_cfg.data.issues_path)
    selected = select_pilot(issues, use_all=args.use_all)
    judges = [m.strip() for m in args.judges.split(",") if m.strip()]
    prefix = "full164" if args.use_all else "pilot30"
    sfx = "_static" if args.mode == "static" else ""
    out_dir = eval_cfg.data.output_dir
    out_path = pathlib.Path(args.out) if args.out else out_dir / f"{prefix}_reprice{sfx}.json"
    ckpt_path = (
        pathlib.Path(args.ckpt)
        if args.ckpt
        else out_dir / f"{prefix}_reprice{sfx}_ckpt.jsonl"
    )
    done = load_ckpt(ckpt_path)
    jobs: list[tuple[str, dict[str, Any], str]] = []
    for issue, _ in selected:
        eid = str(issue["eval_id"])
        for j_mod in judges:
            for order in ("fwd", "rev"):
                if f"{j_mod}|{eid}|{order}" not in done:
                    jobs.append((j_mod, issue, order))
    logging.info(
        "Reprice anchor build (%s): %d cases, %d judges, %d cached, %d pending",
        args.mode,
        len(selected),
        len(judges),
        len(done),
        len(jobs),
    )
    if jobs:
        runner = EvalRunner(eval_cfg, force_mock=args.mock)
        lock = threading.Lock()
        pending = list(jobs)
        for attempt in range(2):
            if not pending:
                break
            failed: list[tuple[str, dict[str, Any], str]] = []
            w_cnt = max(1, args.workers if attempt == 0 else min(2, args.workers))
            with ThreadPoolExecutor(max_workers=w_cnt) as pool:
                fmap = {
                    pool.submit(eval_pair, runner, m, iss, ord_s, args.mode): (m, iss, ord_s)
                    for m, iss, ord_s in pending
                }
                for idx, fut in enumerate(as_completed(fmap), 1):
                    try:
                        rec = fut.result()
                    except Exception as exc:
                        logging.warning("Judge task failed (pass %d): %s", attempt + 1, exc)
                        failed.append(fmap[fut])
                        continue
                    save_jsonl(ckpt_path, rec, lock)
                    done[rec["pair_key"]] = rec
                    if idx % 20 == 0 or idx == len(fmap):
                        logging.info("Pairwise judge progress: %d/%d", idx, len(fmap))
            pending = failed
    summary = score_judges(selected, judges, done)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info(
        "Anchor saved to %s | n=%d | alpha=%.4f | rho=%.4f | asym=%.4f",
        out_path,
        summary["n_cases"],
        summary["krippendorff_alpha"],
        summary["spearman_r"],
        summary["mean_order_asym"],
    )


if __name__ == "__main__":
    main()

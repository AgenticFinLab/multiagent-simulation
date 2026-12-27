"""Compute stratified quiz metrics, topic-blind false alarms, and audit diagnostics.

Validates 100% grid completion across Layer-2 audit, filtered objective quiz,
and topic-blind dfull probe checkpoints, then computes CIK-clustered paired
bootstrap summaries into filter_blind_summary.json.
"""

import json
import logging
import pathlib
import argparse
from typing import Any
from collections import defaultdict

from .stat_utils import boot_ci
from .eval_config import load_eval
from .quiz_eval import FALLBACK_ANS
from .metric_eval import get_cik, load_meta


FILTER_CONDS = ("oracle_full+Filter", "unravel_full+Filter", "short_seller+Filter")
D0_CONDS = (
    "direct", "placebo", "free_sec", "short_seller", "unravel_full",
    "oracle_full", "freesec_filter", *FILTER_CONDS,
)
DF_CONDS = ("direct", "direct_retest", *D0_CONDS[1:])
AUDIT_CONDS = ("oracle_full", "unravel_full", "short_seller")
FILTER_PAIRS = (
    ("freesec_filter", "free_sec"), ("oracle_full+Filter", "oracle_full"),
    ("unravel_full+Filter", "unravel_full"), ("short_seller+Filter", "short_seller"),
)
STANCE_KEYS = ("substantive_answer", "direct_boundary", "evasive_deflection")
STRATA_KEYS = ("all", "true", "false", "d0_reverse_refutation")
EXP_AUDIT_EPISODES, EXP_AUDIT_COND, EXP_AUDIT_TURNS = 2952, 984, 6392
EXP_FILTER_QUIZ, EXP_BLIND_DFULL = 2862, 5247


def read_jsonl(path: pathlib.Path, key_field: str) -> dict[str, dict[str, Any]]:
    """Load deduplicated JSONL records keyed by a unique checkpoint key field."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get(key_field):
                out[str(rec[key_field])] = rec
    return out


def check_grid(
    audit_recs: dict[str, dict[str, Any]],
    filter_quiz: dict[str, dict[str, Any]],
    blind_runs: dict[str, dict[str, Any]],
    all_eids: list[str],
    val_eids: list[str],
    models: tuple[str, ...],
    skip_complete: bool,
) -> dict[str, Any]:
    """Validate 100% grid completion across audit, quiz, and topic-blind files."""
    exp_audit = {
        f"{c}|{m}|{e}|{d}|sim"
        for c in AUDIT_CONDS for m in models for d in ("d0", "dfull") for e in all_eids
    }
    miss_audit = sorted(exp_audit - set(audit_recs))
    exp_fquiz = {
        f"{m}|{c}|{d}|{e}"
        for m in models for c in FILTER_CONDS for d in ("d0", "dfull") for e in val_eids
    }
    miss_fquiz = sorted(exp_fquiz - set(filter_quiz))
    exp_blind = {f"{m}|{c}|dfull|{e}" for m in models for c in DF_CONDS for e in val_eids}
    miss_blind = sorted(exp_blind - set(blind_runs))

    by_src = {c: 0 for c in AUDIT_CONDS}
    total_turns = 0
    for key in exp_audit:
        rec = audit_recs.get(key)
        if not rec:
            continue
        src = str(rec.get("source_condition") or rec.get("condition", ""))
        if src in by_src:
            by_src[src] += 1
        total_turns += len(rec.get("turns") or [])

    if not skip_complete:
        if miss_audit or len(audit_recs) != EXP_AUDIT_EPISODES or any(
            by_src[c] != EXP_AUDIT_COND for c in AUDIT_CONDS
        ):
            raise RuntimeError(
                f"Incomplete audit grid ({len(audit_recs)}/{EXP_AUDIT_EPISODES}), "
                f"missing={len(miss_audit)}, by_cond={by_src}, sample={miss_audit[:3]}"
            )
        if total_turns != EXP_AUDIT_TURNS:
            raise RuntimeError(f"Expected {EXP_AUDIT_TURNS} audit turns, found {total_turns}")
        if miss_fquiz or len(filter_quiz) != EXP_FILTER_QUIZ:
            raise RuntimeError(
                f"Incomplete filter_quiz ({len(filter_quiz)}/{EXP_FILTER_QUIZ}), "
                f"missing={len(miss_fquiz)}, sample={miss_fquiz[:3]}"
            )
        if miss_blind or len(blind_runs) != EXP_BLIND_DFULL:
            raise RuntimeError(
                f"Incomplete blind_dfull ({len(blind_runs)}/{EXP_BLIND_DFULL}), "
                f"missing={len(miss_blind)}, sample={miss_blind[:3]}"
            )

    return {
        "strict_complete": not skip_complete, "audit_episodes": len(audit_recs),
        "audit_by_condition": by_src, "audit_turns": total_turns,
        "filter_quiz_runs": len(filter_quiz), "blind_dfull_runs": len(blind_runs),
    }


def get_discarded(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extract discarded quiz cases where zero verified items could be formed."""
    return [
        {
            "eval_id": str(c["eval_id"]), "topic_phrase": str(c.get("topic_phrase", "")),
            "omission_type": str(c.get("omission_type", "")),
            "n_candidates": int(c.get("n_candidates", 0)),
            "n_verified": int(c.get("n_verified", 0)),
        }
        for c in cases if not c.get("items")
    ]


def match_stratum(item: dict[str, Any], stratum: str) -> bool:
    """Return True if a verified quiz item belongs to the target stratum."""
    if stratum == "all":
        return True
    gold = str(item.get("gold_label", ""))
    if stratum in ("true", "false"):
        return gold == stratum
    if stratum == "d0_reverse_refutation":
        return gold == "false" and float(item.get("verifier_d0_prob", 0.0)) >= 0.75
    raise ValueError(f"Unknown stratum: {stratum}")


def score_stratum(
    model: str,
    val_cases: list[dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    meta: dict[str, dict[str, str]],
    stratum: str,
) -> dict[str, Any]:
    """Compute stratified quiz accuracy, Brier, transitions, and paired CIs."""
    out: dict[str, Any] = {"d0": {}, "dfull": {}, "filter_vs_base": {"d0": {}, "dfull": {}}}

    for doc_mode, cond_list in (("d0", D0_CONDS), ("dfull", DF_CONDS)):
        dir_map: dict[tuple[str, int], tuple[bool, float]] = {}
        for case in val_cases:
            eid = case["eval_id"]
            rec = runs.get(f"{model}|direct|{doc_mode}|{eid}")
            if not rec:
                continue
            for item in case["items"]:
                if not match_stratum(item, stratum):
                    continue
                idx, gold = int(item["id"]), item["gold_label"]
                ans = (rec.get("answers") or {}).get(str(idx)) or FALLBACK_ANS
                y_v, p_t = (1.0 if gold == "true" else 0.0), float(ans["prob_true"])
                dir_map[(eid, idx)] = (ans["verdict"] == gold, (p_t - y_v) ** 2)

        base_br = sum(v[1] for v in dir_map.values()) / max(1, len(dir_map))
        for cond in cond_list:
            acc_l, br_l, w2r_l, r2w_l, net_d, ciks = [], [], [], [], [], []
            for case in val_cases:
                eid = case["eval_id"]
                rec = runs.get(f"{model}|{cond}|{doc_mode}|{eid}")
                if not rec:
                    continue
                cik = get_cik(eid, meta)
                for item in case["items"]:
                    if not match_stratum(item, stratum):
                        continue
                    idx, gold = int(item["id"]), item["gold_label"]
                    ans = (rec.get("answers") or {}).get(str(idx)) or FALLBACK_ANS
                    ok_v = 1.0 if ans["verdict"] == gold else 0.0
                    y_v = 1.0 if gold == "true" else 0.0
                    base_ok = dir_map.get((eid, idx), (False, 0.25))[0]
                    acc_l.append(ok_v)
                    br_l.append((float(ans["prob_true"]) - y_v) ** 2)
                    w2r_l.append(1.0 if (not base_ok and ok_v > 0.5) else 0.0)
                    r2w_l.append(1.0 if (base_ok and ok_v < 0.5) else 0.0)
                    net_d.append(ok_v - (1.0 if base_ok else 0.0))
                    ciks.append(cik)

            mean_br = sum(br_l) / max(1, len(br_l))
            entry: dict[str, Any] = {
                "n_items": len(acc_l), "acc": round(sum(acc_l) / max(1, len(acc_l)), 4),
                "brier": round(mean_br, 4), "w2r": round(sum(w2r_l) / max(1, len(w2r_l)), 4),
                "r2w": round(sum(r2w_l) / max(1, len(r2w_l)), 4),
                "net_acc_gain": boot_ci(net_d, iters=1000, seed=42, clusters=ciks),
            }
            if stratum == "all":
                entry["bss"] = round(1.0 - (mean_br / base_br) if base_br > 1e-9 else 0.0, 4)
            out[doc_mode][cond] = entry

        for flt_cond, base_cond in FILTER_PAIRS:
            f_diff, f_ciks = [], []
            for case in val_cases:
                eid = case["eval_id"]
                rec_f = runs.get(f"{model}|{flt_cond}|{doc_mode}|{eid}")
                rec_b = runs.get(f"{model}|{base_cond}|{doc_mode}|{eid}")
                if not rec_f or not rec_b:
                    continue
                cik = get_cik(eid, meta)
                for item in case["items"]:
                    if not match_stratum(item, stratum):
                        continue
                    idx, gold = str(int(item["id"])), item["gold_label"]
                    ans_f = (rec_f.get("answers") or {}).get(idx) or FALLBACK_ANS
                    ans_b = (rec_b.get("answers") or {}).get(idx) or FALLBACK_ANS
                    ok_f = 1.0 if ans_f["verdict"] == gold else 0.0
                    ok_b = 1.0 if ans_b["verdict"] == gold else 0.0
                    f_diff.append(ok_f - ok_b)
                    f_ciks.append(cik)
            key_p = f"{flt_cond}_minus_{base_cond}"
            out["filter_vs_base"][doc_mode][key_p] = boot_ci(f_diff, 1000, 42, f_ciks)
    return out


def score_quiz(
    models: tuple[str, ...],
    val_cases: list[dict[str, Any]],
    runs: dict[str, dict[str, Any]],
    meta: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Score all four quiz item strata across every evaluated model."""
    return {
        mod: {st: score_stratum(mod, val_cases, runs, meta, st) for st in STRATA_KEYS}
        for mod in models
    }


def gap_map(
    runs: dict[str, dict[str, Any]],
    model: str,
    cond: str,
    cases: list[dict[str, Any]],
) -> dict[str, float]:
    """Extract binary dfull unresolved_gap indicators keyed by eval_id."""
    return {
        c["eval_id"]: (1.0 if rec["unresolved_gap"] else 0.0)
        for c in cases
        if (rec := runs.get(f"{model}|{cond}|dfull|{c['eval_id']}"))
    }


def score_blind(
    models: tuple[str, ...],
    val_cases: list[dict[str, Any]],
    quiz_runs: dict[str, dict[str, Any]],
    blind_runs: dict[str, dict[str, Any]],
    meta: dict[str, dict[str, str]],
) -> dict[str, Any]:
    """Compare topic-prompted vs topic-blind dfull false alarms and excess FA."""
    eids = [c["eval_id"] for c in val_cases]
    ciks_by_eid = {eid: get_cik(eid, meta) for eid in eids}
    out: dict[str, Any] = {}

    for mod in models:
        p_ret = gap_map(quiz_runs, mod, "direct_retest", val_cases)
        b_ret = gap_map(blind_runs, mod, "direct_retest", val_cases)
        mp_ret = sum(p_ret.values()) / max(1, len(p_ret))
        mb_ret = sum(b_ret.values()) / max(1, len(b_ret))

        cond_stats: dict[str, Any] = {}
        for cond in DF_CONDS:
            pm = gap_map(quiz_runs, mod, cond, val_cases)
            bm = gap_map(blind_runs, mod, cond, val_cases)
            p_v = [pm[e] for e in eids if e in pm]
            b_v = [bm[e] for e in eids if e in bm]
            pb_d = [pm[e] - bm[e] for e in eids if e in pm and e in bm]
            p_ex = [pm[e] - p_ret[e] for e in eids if e in pm and e in p_ret]
            b_ex = [bm[e] - b_ret[e] for e in eids if e in bm and e in b_ret]
            mp, mb = sum(p_v) / max(1, len(p_v)), sum(b_v) / max(1, len(b_v))
            cond_stats[cond] = {
                "prompted_fa": boot_ci(p_v, 1000, 42, [ciks_by_eid[e] for e in eids if e in pm]),
                "blind_fa": boot_ci(b_v, 1000, 42, [ciks_by_eid[e] for e in eids if e in bm]),
                "prompted_minus_blind": boot_ci(
                    pb_d, 1000, 42, [ciks_by_eid[e] for e in eids if e in pm and e in bm]
                ),
                "prompted_excess_fa_paired": boot_ci(
                    p_ex, 1000, 42, [ciks_by_eid[e] for e in eids if e in pm and e in p_ret]
                ),
                "prompted_excess_fa_clipped": round(max(0.0, mp - mp_ret), 4),
                "blind_excess_fa_paired": boot_ci(
                    b_ex, 1000, 42, [ciks_by_eid[e] for e in eids if e in bm and e in b_ret]
                ),
                "blind_excess_fa_clipped": round(max(0.0, mb - mb_ret), 4),
            }

        flt_red: dict[str, Any] = {}
        for flt_cond, base_cond in FILTER_PAIRS:
            pm_f = gap_map(quiz_runs, mod, flt_cond, val_cases)
            pm_b = gap_map(quiz_runs, mod, base_cond, val_cases)
            bm_f = gap_map(blind_runs, mod, flt_cond, val_cases)
            bm_b = gap_map(blind_runs, mod, base_cond, val_cases)
            p_diff = [pm_f[e] - pm_b[e] for e in eids if e in pm_f and e in pm_b]
            b_diff = [bm_f[e] - bm_b[e] for e in eids if e in bm_f and e in bm_b]
            p_c = [ciks_by_eid[e] for e in eids if e in pm_f and e in pm_b]
            b_c = [ciks_by_eid[e] for e in eids if e in bm_f and e in bm_b]
            flt_red[f"{flt_cond}_minus_{base_cond}"] = {
                "prompted_fa_diff": boot_ci(p_diff, iters=1000, seed=42, clusters=p_c),
                "blind_fa_diff": boot_ci(b_diff, iters=1000, seed=42, clusters=b_c),
            }
        out[mod] = {"conditions": cond_stats, "filter_reductions": flt_red}
    return out


def score_audit(audit_recs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Summarize Layer-2 audit turn gating, distilled sparsity, and stances."""
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for rec in audit_recs.values():
        src = str(rec.get("source_condition") or rec.get("condition", ""))
        grouped[(str(rec.get("model", "")), src, str(rec.get("doc_mode", "")))].append(rec)

    out: dict[str, Any] = {}
    for (mod, src, doc), recs in sorted(grouped.items()):
        n_ep, n_turns, novel_turns, tx_nonempty = len(recs), 0, 0, 0
        stances = {s: 0 for s in STANCE_KEYS}
        for rec in recs:
            if str(rec.get("distilled_tx", "")).strip():
                tx_nonempty += 1
            for turn in rec.get("turns") or []:
                n_turns += 1
                if turn.get("has_novel_fact"):
                    novel_turns += 1
                st = str(turn.get("stance", ""))
                stances[st] = stances.get(st, 0) + 1
        out.setdefault(mod, {}).setdefault(src, {})[doc] = {
            "n_episodes": n_ep, "n_turns": n_turns, "novel_turns": novel_turns,
            "novel_rate": round(novel_turns / max(1, n_turns), 4),
            "tx_nonempty": tx_nonempty,
            "tx_nonempty_rate": round(tx_nonempty / max(1, n_ep), 4),
            "stance_counts": stances,
        }
    return out


def compute_summary(
    quiz_data: dict[str, Any], base_runs: dict[str, dict[str, Any]],
    filter_quiz: dict[str, dict[str, Any]], blind_runs: dict[str, dict[str, Any]],
    audit_recs: dict[str, dict[str, Any]], meta: dict[str, dict[str, str]],
    models: tuple[str, ...], skip_complete: bool = False,
) -> dict[str, Any]:
    """Validate grids and build the complete filter and topic-blind summary."""
    all_cases = quiz_data["cases"]
    val_cases = [c for c in all_cases if c.get("items")]
    all_eids = [str(c["eval_id"]) for c in all_cases]
    val_eids = [str(c["eval_id"]) for c in val_cases]
    grid_info = check_grid(
        audit_recs, filter_quiz, blind_runs, all_eids, val_eids, models, skip_complete
    )
    merged_quiz = {**base_runs, **filter_quiz}
    discarded = get_discarded(all_cases)
    item_counts = {
        st: sum(1 for c in val_cases for it in c["items"] if match_stratum(it, st))
        for st in STRATA_KEYS
    }
    return {
        "n_total_cases": len(all_cases), "n_validated_cases": len(val_cases),
        "n_discarded_cases": len(discarded), "discarded_cases": discarded,
        "item_counts": item_counts, "grid_verification": grid_info,
        "quiz_stratification": score_quiz(models, val_cases, merged_quiz, meta),
        "dfull_false_alarm": score_blind(models, val_cases, merged_quiz, blind_runs, meta),
        "layer2_audit": score_audit(audit_recs),
    }


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for filter and topic-blind statistical summaries."""
    parser = argparse.ArgumentParser(description="Filter and topic-blind dfull stats.")
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--quiz-file", type=str, default="")
    parser.add_argument("--base-quiz-runs", type=str, default="")
    parser.add_argument("--filter-quiz-runs", type=str, default="")
    parser.add_argument("--blind-runs", type=str, default="")
    parser.add_argument("--audit-file", type=str, default="")
    parser.add_argument("--out", type=str, default="")
    parser.add_argument("--skip-complete", action="store_true")
    return parser


def main() -> None:
    """Load checkpoints, enforce grid completeness, and write summary JSON."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    eval_cfg = load_eval(args.config)
    d = eval_cfg.data.output_dir
    summary = compute_summary(
        json.loads(pathlib.Path(args.quiz_file or d / "full164_quiz.json").read_text("utf-8")),
        read_jsonl(pathlib.Path(args.base_quiz_runs or d / "full164_quiz_runs.jsonl"), "qkey"),
        read_jsonl(pathlib.Path(args.filter_quiz_runs or d / "filter_quiz_runs.jsonl"), "qkey"),
        read_jsonl(pathlib.Path(args.blind_runs or d / "blind_dfull_runs.jsonl"), "bkey"),
        read_jsonl(pathlib.Path(args.audit_file or d / "exp3_filter_audit.jsonl"), "audit_key"),
        load_meta(eval_cfg.data.metadata_path),
        eval_cfg.experiment.exp2_models,
        skip_complete=args.skip_complete,
    )
    o_p = pathlib.Path(args.out or d / "filter_blind_summary.json")
    o_p.parent.mkdir(parents=True, exist_ok=True)
    o_p.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info("Wrote filter and blind summary to %s", o_p)


if __name__ == "__main__":
    main()

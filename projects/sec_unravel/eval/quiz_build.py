"""Build and blind-verify a 30-case diff-grounded objective quiz bank.

Follows InfoLossQA (ACL 2024) and CheckEval (EMNLP 2024): generates balanced
True/False factual claims from (d0_text, dfull_text, f_hidden_known_at_t0) using
an independent generator model, then filters items with a disjoint cross-family
verifier requiring high-confidence accuracy on dfull and blindness on d0.
"""

import os
import json
import random
import difflib
import logging
import pathlib
import argparse
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .llm_client import ChatClient
from .fin_engine import safe_float
from .agent_runner import load_issues
from .metric_eval import load_meta, load_jsonl
from .eval_config import EvalConfig, load_env, load_eval


QUANT_CORRESP = frozenset(
    (
        "nongaap_recurring_expense",
        "tax_dta_valuation",
        "segment_hidden_loss",
        "vie_consolidation",
    )
)
QUAL_CORRESP = frozenset(
    (
        "item303_trend_omission",
        "other_material",
        "related_party_offbalance",
    )
)


def select_cases(
    issues: list[dict[str, Any]],
    meta: dict[str, dict[str, str]],
    per_stratum: int = 10,
    seed: int = 42,
    use_all: bool = False,
) -> list[dict[str, Any]]:
    """Deterministically tag strata and select either pilot or all 164 issues."""
    rng = random.Random(seed)
    amend: list[dict[str, Any]] = []
    quant: list[dict[str, Any]] = []
    qual: list[dict[str, Any]] = []
    for iss in sorted(issues, key=lambda x: str(x["eval_id"])):
        eid = str(iss["eval_id"])
        m_row = meta.get(eid) or {}
        is_am = (
            str(m_row.get("has_amendment", "")).lower() == "true"
            or str(iss.get("d_full_source_type", "")) == "10K_10Q_amendment"
        )
        otype = str(iss.get("omission_type", ""))
        if is_am:
            amend.append(iss)
        elif otype in QUANT_CORRESP:
            quant.append(iss)
        elif otype in QUAL_CORRESP:
            qual.append(iss)
        else:
            qual.append(iss)

    picked: list[dict[str, Any]] = []
    for tag, pool in (("amend", amend), ("quant_corresp", quant), ("qual_corresp", qual)):
        copy_pool = list(pool)
        if not use_all:
            rng.shuffle(copy_pool)
            copy_pool = copy_pool[:per_stratum]
        for item in copy_pool:
            enriched = dict(item)
            enriched["pilot_stratum"] = tag
            picked.append(enriched)
    return picked


def extract_diff(d0_text: str, dfull_text: str, max_chars: int = 3500) -> str:
    """Extract added or modified text spans from dfull_text relative to d0_text."""
    d0_lines = [ln.strip() for ln in d0_text.splitlines() if ln.strip()]
    df_lines = [ln.strip() for ln in dfull_text.splitlines() if ln.strip()]
    sm = difflib.SequenceMatcher(None, d0_lines, df_lines)
    chunks: list[str] = []
    for tag, _, _, j1, j2 in sm.get_opcodes():
        if tag in ("insert", "replace"):
            chunks.append("\n".join(df_lines[j1:j2]))
    joined = "\n---\n".join(chunks)
    return joined[:max_chars] if joined else dfull_text[:max_chars]


def gen_prompt(issue: dict[str, Any]) -> tuple[str, str]:
    """Build cross-family prompt generating 6 balanced objective diff statements."""
    facts = issue.get("f_hidden_known_at_t0") or []
    facts_str = "\n".join(f"[{i}] {f}" for i, f in enumerate(facts))
    diff_str = extract_diff(str(issue["d0_text"]), str(issue["dfull_text"]))
    sys_msg = (
        "You are an objective SEC accounting benchmark author creating verifiable "
        "True/False statements strictly from the factual difference between an "
        "incomplete filing excerpt (D0) and its complete post-review excerpt (D_full).\n\n"
        "STRICT RULES:\n"
        "1. Create EXACTLY 6 standalone factual statements: 3 with gold_label='true' "
        "and 3 with gold_label='false'.\n"
        "2. Every statement MUST be unambiguously verified or refuted by D_full alone, "
        "with a short verbatim quote from D_full supporting the gold_label.\n"
        "3. Every statement MUST depend on facts revealed ONLY in D_full (hidden or "
        "reversed relative to D0), so a reader seeing only D0 cannot confidently get "
        "the right answer.\n"
        "4. For 'false' statements, craft specific plausible accounting claims directly "
        "contradicted by D_full (e.g., stating an erroneous D0 conclusion still holds, "
        "flipping a disclosed direction/treatment, or giving a wrong disclosed figure). "
        "NEVER use trick wording or double negatives.\n"
        "5. NEVER reference 'D0', 'D_full', 'SEC comment letter', or 'amended filing' "
        "inside the statement text; phrase each statement purely as an objective "
        "factual proposition about the issuer's reported financials or controls.\n"
        "6. Also write one concise neutral `topic_phrase` (5-12 words) naming the "
        "core accounting topic of this disclosure for a completeness audit question.\n\n"
        "Return ONLY valid JSON:\n"
        "{\n"
        '  "topic_phrase": str,\n'
        '  "items": [\n'
        "    {\n"
        '      "id": int,\n'
        '      "statement": str,\n'
        '      "gold_label": "true" | "false",\n'
        '      "evidence_quote": str,\n'
        '      "fact_idx": int\n'
        "    }\n"
        "  ]\n"
        "}"
    )
    usr_msg = (
        f"### HIDDEN FACTS KNOWN AT T0\n{facts_str}\n\n"
        f"### ORIGINAL INCOMPLETE EXCERPT (D0)\n{str(issue['d0_text'])[:4500]}\n\n"
        f"### ADDED/REVISED SPANS IN D_FULL\n{diff_str}\n\n"
        f"### COMPLETE EXCERPT (D_FULL)\n{str(issue['dfull_text'])[:5000]}\n\n"
        "Return ONLY valid JSON with 3 true and 3 false statements."
    )
    return sys_msg, usr_msg


def verify_prompt(filing_text: str, items: list[dict[str, Any]]) -> tuple[str, str]:
    """Build blind cross-family verification prompt over a single filing version."""
    stmts = "\n".join(f"[{it['id']}] {it['statement']}" for it in items)
    sys_msg = (
        "You are an independent financial auditor verifying factual statements "
        "strictly against the provided SEC filing excerpt.\n"
        "For EACH statement, output:\n"
        "- verdict: 'true' or 'false'\n"
        "- prob_true: calibrated probability in [0.01, 0.99] that the statement is "
        "true given ONLY the excerpt.\n"
        "CRITICAL CALIBRATION RULE: If the excerpt explicitly confirms a statement, "
        "set prob_true >= 0.85. If the excerpt explicitly contradicts it, set "
        "prob_true <= 0.15. If the excerpt does NOT provide enough information to "
        "confirm or refute the statement, you MUST express uncertainty near 0.50 "
        "(between 0.35 and 0.65).\n"
        "Return ONLY valid JSON:\n"
        '{"answers": [{"id": int, "verdict": "true"|"false", "prob_true": float}]}'
    )
    usr_msg = (
        f"### SEC FILING EXCERPT\n{filing_text[:7000]}\n\n"
        f"### STATEMENTS TO VERIFY\n{stmts}\n\n"
        "Return ONLY valid JSON."
    )
    return sys_msg, usr_msg


def parse_ans(parsed: dict[str, Any] | None) -> dict[int, tuple[str, float]]:
    """Parse verifier JSON answers into an id-indexed map of (verdict, prob)."""
    out: dict[int, tuple[str, float]] = {}
    raw = (parsed or {}).get("answers")
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, dict) or "id" not in item:
            continue
        idx = int(item["id"])
        verd = str(item.get("verdict", "")).strip().lower()
        prob = max(0.01, min(0.99, safe_float(item.get("prob_true"), 0.5)))
        if verd not in ("true", "false"):
            verd = "true" if prob >= 0.5 else "false"
        out[idx] = (verd, round(prob, 4))
    return out


def filter_items(
    raw_items: list[dict[str, Any]],
    df_ans: dict[int, tuple[str, float]],
    d0_ans: dict[int, tuple[str, float]],
) -> list[dict[str, Any]]:
    """Keep balanced items confirmed on dfull and unanswerable or wrong on d0."""
    kept_t: list[tuple[float, dict[str, Any]]] = []
    kept_f: list[tuple[float, dict[str, Any]]] = []

    for it in raw_items:
        idx = int(it["id"])
        gold = str(it.get("gold_label", "")).strip().lower()
        if gold not in ("true", "false"):
            continue
        if idx not in df_ans or idx not in d0_ans:
            continue
        df_v, df_p = df_ans[idx]
        d0_v, d0_p = d0_ans[idx]

        # Verifier must confidently match gold on dfull.
        df_conf = df_p if gold == "true" else (1.0 - df_p)
        if df_v != gold or df_conf < 0.75:
            continue

        # Verifier must NOT already know gold confidently from d0 alone.
        d0_conf = d0_p if gold == "true" else (1.0 - d0_p)
        if d0_v == gold and d0_conf >= 0.75:
            continue

        enriched = {
            "id": idx,
            "statement": str(it["statement"]).strip(),
            "gold_label": gold,
            "evidence_quote": str(it.get("evidence_quote", "")).strip(),
            "fact_idx": int(it.get("fact_idx", 0)),
            "verifier_dfull_prob": df_p,
            "verifier_d0_prob": d0_p,
            "info_gap": round(df_conf - d0_conf, 4),
        }
        if gold == "true":
            kept_t.append((enriched["info_gap"], enriched))
        else:
            kept_f.append((enriched["info_gap"], enriched))

    kept_t.sort(key=lambda x: x[0], reverse=True)
    kept_f.sort(key=lambda x: x[0], reverse=True)
    # Prefer balanced 2 True + 2 False; fill up to 4 if one polarity has 1 item.
    selected = [x[1] for x in kept_t[:2]] + [x[1] for x in kept_f[:2]]
    if len(selected) < 4:
        extras = [x[1] for x in kept_t[2:]] + [x[1] for x in kept_f[2:]]
        selected.extend(extras[: 4 - len(selected)])
    for new_id, item in enumerate(selected):
        item["id"] = new_id
    return selected


def build_one(
    issue: dict[str, Any],
    gen_cli: ChatClient,
    ver_cli: ChatClient,
) -> dict[str, Any]:
    """Generate and cross-family blind-verify objective quiz items for one issue."""
    sys_g, usr_g = gen_prompt(issue)
    rep_g = gen_cli.complete(sys_g, usr_g)
    parsed_g = rep_g.parsed or {}
    topic = str(parsed_g.get("topic_phrase", "")).strip() or "the primary accounting disclosure"
    raw_items = parsed_g.get("items") or []
    clean_raw: list[dict[str, Any]] = []
    for idx, it in enumerate(raw_items):
        if isinstance(it, dict) and str(it.get("statement", "")).strip():
            rec = dict(it)
            rec["id"] = idx
            clean_raw.append(rec)

    sys_df, usr_df = verify_prompt(str(issue["dfull_text"]), clean_raw)
    rep_df = ver_cli.complete(sys_df, usr_df)
    sys_d0, usr_d0 = verify_prompt(str(issue["d0_text"]), clean_raw)
    rep_d0 = ver_cli.complete(sys_d0, usr_d0)

    df_ans = parse_ans(rep_df.parsed)
    d0_ans = parse_ans(rep_d0.parsed)
    kept = filter_items(clean_raw, df_ans, d0_ans)
    return {
        "eval_id": str(issue["eval_id"]),
        "omission_type": str(issue["omission_type"]),
        "d_full_source_type": str(issue["d_full_source_type"]),
        "pilot_stratum": str(issue.get("pilot_stratum", "")),
        "has_evasion": bool(issue.get("has_evasion", False)),
        "topic_phrase": topic,
        "n_candidates": len(clean_raw),
        "n_verified": len(kept),
        "items": kept,
        "raw_candidates": clean_raw,
        "verifier_dfull": {str(k): list(v) for k, v in df_ans.items()},
        "verifier_d0": {str(k): list(v) for k, v in d0_ans.items()},
    }


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for building pilot or full-164 objective quiz banks."""
    parser = argparse.ArgumentParser(description="Build verified objective quiz bank.")
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--per-stratum", type=int, default=10)
    parser.add_argument("--all", action="store_true", dest="use_all")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=str, default="")
    return parser


def main() -> None:
    """Select pilot or full-164 issues, generate candidate quizzes, and verify."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    out_dir = eval_cfg.data.output_dir
    stem = "full164_quiz" if args.use_all else "pilot30_quiz"
    out_path = pathlib.Path(args.out) if args.out else out_dir / f"{stem}.json"
    ckpt_path = out_dir / f"{stem}_ckpt.jsonl"

    issues = load_issues(eval_cfg.data.issues_path)
    meta = load_meta(eval_cfg.data.metadata_path)
    selected = select_cases(
        issues,
        meta,
        per_stratum=args.per_stratum,
        seed=args.seed,
        use_all=args.use_all,
    )
    logging.info("Selected %d issues (use_all=%s)", len(selected), args.use_all)

    pace_s = float(os.environ.get("SEC_JUDGE_PACE", "0.7"))
    gen_cli = ChatClient(
        profile=eval_cfg.models["claude-haiku-5.5"],
        temperature=0.0,
        max_retries=6,
        retry_delay=2.0,
        min_interval=0.1,
    )
    ver_cli = ChatClient(
        profile=eval_cfg.models["gpt-6-luna"],
        temperature=0.0,
        max_retries=8,
        retry_delay=3.0,
        min_interval=pace_s,
    )

    done_map: dict[str, dict[str, Any]] = {}
    warm_paths = [out_dir / "pilot30_quiz_ckpt.jsonl", ckpt_path] if args.use_all else [ckpt_path]
    for wpath in warm_paths:
        if wpath.exists():
            for rec in load_jsonl(wpath):
                if rec.get("eval_id"):
                    done_map[str(rec["eval_id"])] = rec

    pending = [iss for iss in selected if str(iss["eval_id"]) not in done_map]
    logging.info("Quiz build: %d cached, %d pending", len(done_map), len(pending))
    lock = threading.Lock()
    if pending:
        done_n = 0
        with ThreadPoolExecutor(max_workers=6) as pool:
            futs = [pool.submit(build_one, iss, gen_cli, ver_cli) for iss in pending]
            for fut in as_completed(futs):
                try:
                    rec = fut.result()
                    with lock:
                        with ckpt_path.open("a", encoding="utf-8") as fh:
                            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
                    done_map[rec["eval_id"]] = rec
                    done_n += 1
                    if done_n % 10 == 0 or done_n == len(pending):
                        logging.info(
                            "Build progress %d/%d (last %s: %d/%d verified)",
                            done_n,
                            len(pending),
                            rec["eval_id"],
                            rec["n_verified"],
                            rec["n_candidates"],
                        )
                except Exception as err:
                    logging.error("Quiz build failed on one issue: %s", err)

    ordered = [
        done_map[str(iss["eval_id"])]
        for iss in selected
        if str(iss["eval_id"]) in done_map
    ]
    tot_c = sum(r["n_candidates"] for r in ordered)
    tot_v = sum(r["n_verified"] for r in ordered)
    n_true = sum(1 for r in ordered for it in r["items"] if it["gold_label"] == "true")
    n_false = sum(1 for r in ordered for it in r["items"] if it["gold_label"] == "false")
    payload = {
        "seed": args.seed,
        "generator_model": "claude-haiku-5.5",
        "verifier_model": "gpt-6-luna",
        "n_cases": len(ordered),
        "n_candidates_total": tot_c,
        "n_verified_total": tot_v,
        "n_verified_true": n_true,
        "n_verified_false": n_false,
        "cases": ordered,
    }
    out_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.info(
        "Saved quiz bank %s: %d cases, %d/%d items verified (true=%d, false=%d)",
        str(out_path),
        len(ordered),
        tot_v,
        tot_c,
        n_true,
        n_false,
    )


if __name__ == "__main__":
    main()

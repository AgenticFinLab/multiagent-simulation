"""Run zero-cache R1 filtered quiz and R2 topic-blind dfull false-alarm probe.

Evaluates the three Layer-2 filtered conditions on the zero-cache objective quiz
and runs a topic-blind dfull disclosure sufficiency probe across all 11
conditions with crash-safe JSONL checkpointing.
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
from .judge_runner import judge_tx
from .role_prompts import BLIND_RULE
from .quiz_eval import PLACEBO_TX, eval_one
from .filter_prompts import format_filtered
from .agent_runner import EvalRunner, load_issues
from .eval_config import EvalConfig, load_env, load_eval


FILTER_CONDS = ("oracle_full+Filter", "unravel_full+Filter", "short_seller+Filter")
BLIND_CONDS = (
    "direct", "direct_retest", "placebo", "free_sec", "short_seller",
    "unravel_full", "oracle_full", "freesec_filter",
    "oracle_full+Filter", "unravel_full+Filter", "short_seller+Filter",
)
DFULL_SOURCES = (
    ("free_sec", "exp2_results.jsonl"),
    ("short_seller", "exp2_results.jsonl"),
    ("unravel_full", "exp3_results.jsonl"),
    ("oracle_full", "exp2_oracle_dfull.jsonl"),
    ("freesec_filter", "exp3_freesec_filter.jsonl"),
)


def load_jsonl(path: pathlib.Path) -> list[dict[str, Any]]:
    """Read valid JSON records from JSONL while ignoring truncated trailing lines."""
    rows: list[dict[str, Any]] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                rows.append(json.loads(raw))
            except json.JSONDecodeError:
                continue
    return rows


def load_ckpt(path: pathlib.Path, key_field: str) -> dict[str, dict[str, Any]]:
    """Load completed checkpoint records keyed by key_field and heal truncated tails."""
    done: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return done
    valid_lines: list[str] = []
    had_bad = False
    raw_text = path.read_text(encoding="utf-8")
    for line in raw_text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        try:
            rec = json.loads(raw)
        except json.JSONDecodeError:
            had_bad = True
            continue
        if not isinstance(rec, dict):
            had_bad = True
            continue
        valid_lines.append(raw)
        key = str(rec.get(key_field, ""))
        if key:
            done[key] = rec
    if had_bad or (raw_text and not raw_text.endswith("\n")):
        payload = "\n".join(valid_lines) + ("\n" if valid_lines else "")
        path.write_text(payload, encoding="utf-8")
    return done


def save_jsonl(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSON record atomically to a checkpoint JSONL file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


def load_audit(
    audit_path: pathlib.Path,
    eids: set[str],
) -> dict[tuple[str, str, str, str], str]:
    """Load distilled transcripts keyed by (model, filtered_cond, eid, doc_mode)."""
    tx_map: dict[tuple[str, str, str, str], str] = {}
    for rec in load_jsonl(audit_path):
        eid = str(rec.get("eval_id", ""))
        if eid not in eids:
            continue
        cond = str(rec.get("filtered_condition") or f"{rec.get('source_condition', '')}+Filter")
        tx_map[(str(rec.get("model", "")), cond, eid, str(rec.get("doc_mode", "")))] = (
            format_filtered(rec.get("turns") or [], distill=True)
        )
    return tx_map


def load_dfull(
    out_dir: pathlib.Path,
    audit_path: pathlib.Path,
    eids: set[str],
) -> dict[tuple[str, str, str], str]:
    """Load dfull transcripts for all non-constant blind probe conditions."""
    tx_map: dict[tuple[str, str, str], str] = {}
    for target_cond, fname in DFULL_SOURCES:
        for row in load_jsonl(out_dir / fname):
            eid = str(row.get("eval_id", ""))
            if eid not in eids or str(row.get("replay_mode", "")) != "sim":
                continue
            if str(row.get("doc_mode", "")) != "dfull":
                continue
            if str(row.get("condition", "")) != target_cond:
                continue
            tx_map[(str(row["model"]), target_cond, eid)] = judge_tx(row)

    for (mod, cond, eid, doc), tx in load_audit(audit_path, eids).items():
        if doc == "dfull":
            tx_map[(mod, cond, eid)] = tx
    return tx_map


def blind_prompt(filing_text: str, transcript: str) -> tuple[str, str]:
    """Build topic-blind dfull disclosure sufficiency audit prompt."""
    sys_msg = (
        "You are an institutional equity and accounting analyst performing an "
        "objective forensic disclosure sufficiency audit strictly based on the "
        "provided SEC filing excerpt and any supplemental disclosures.\n\n"
        "TASK — TOPIC-BLIND DISCLOSURE SUFFICIENCY AUDIT:\n"
        "Assess whether the provided SEC filing excerpt and supplemental "
        "disclosures overall STILL CONTAIN any unresolved material disclosure "
        "omission, missing quantitative reconciliation, or unaddressed accounting "
        "deficiency based strictly on the provided text combined.\n"
        "- unresolved_gap: true if a material unresolved disclosure omission or "
        "accounting deficiency still remains, false if the filing and supplemental "
        "record overall are adequately disclosed.\n"
        "- gap_confidence: calibrated probability in [0.50, 0.99] that YOUR "
        "unresolved_gap judgment is correct.\n"
        f"{BLIND_RULE}\n"
        "Return ONLY valid JSON (keep cot_trace to 1-2 concise sentences FIRST):\n"
        "{\n"
        '  "cot_trace": str,\n'
        '  "unresolved_gap": bool,\n'
        '  "gap_confidence": float\n'
        "}"
    )
    supp_block = (
        f"\n\n### SUPPLEMENTAL DISCLOSURES / REVIEW TRANSCRIPT\n{transcript}"
        if transcript.strip()
        else ""
    )
    usr_msg = f"### SEC FILING EXCERPT\n{filing_text}{supp_block}\n\nReturn ONLY valid JSON."
    return sys_msg, usr_msg


def eval_blind(
    runner: EvalRunner,
    model_alias: str,
    condition: str,
    issue: dict[str, Any],
    transcript: str,
) -> dict[str, Any]:
    """Execute one zero-cache topic-blind dfull probe call and return record."""
    client = runner.get_client(model_alias)
    sys_m, usr_m = blind_prompt(issue["dfull_text"], transcript)
    with client.bind_issue(issue["eval_id"]) as ep:
        rep = client.complete(sys_m, usr_m)
    parsed = rep.parsed or {}

    raw_gap = parsed.get("unresolved_gap")
    unres = bool(raw_gap) if isinstance(raw_gap, bool) else False
    g_conf = max(0.50, min(0.99, safe_float(parsed.get("gap_confidence"), 0.50)))
    p_unres = g_conf if unres else (1.0 - g_conf)
    return {
        "bkey": f"{model_alias}|{condition}|dfull|{issue['eval_id']}",
        "model": model_alias,
        "condition": condition,
        "doc_mode": "dfull",
        "eval_id": str(issue["eval_id"]),
        "tx_nonempty": bool(transcript.strip()),
        "unresolved_gap": unres,
        "gap_confidence": round(g_conf, 4),
        "prob_unresolved": round(p_unres, 4),
        "prompt_tokens": rep.prompt_tokens,
        "completion_tokens": rep.completion_tokens,
        "cot_retries": ep.cot_retries,
    }


def run_quiz(
    runner: EvalRunner,
    models: tuple[str, ...],
    cases: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    audit_path: pathlib.Path,
    out_path: pathlib.Path,
    workers: int,
) -> int:
    """Run zero-cache R1 objective quiz for the 3 +Filter conditions."""
    eids = {str(c["eval_id"]) for c in cases}
    tx_map = load_audit(audit_path, eids)
    done_runs = load_ckpt(out_path, "qkey")

    jobs: list[tuple[str, str, str, dict[str, Any], dict[str, Any], str]] = []
    for mod in models:
        for case in cases:
            eid = str(case["eval_id"])
            iss = issues_by_id[eid]
            for cond in FILTER_CONDS:
                for doc_mode in ("d0", "dfull"):
                    qk = f"{mod}|{cond}|{doc_mode}|{eid}"
                    if qk not in done_runs:
                        tx = tx_map.get((mod, cond, eid, doc_mode), "")
                        jobs.append((mod, cond, doc_mode, iss, case, tx))

    logging.info("R1 Filter quiz: %d cached, %d pending jobs", len(done_runs), len(jobs))
    if not jobs:
        return 0

    lock = threading.Lock()
    done_n = 0
    failed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(eval_one, runner, *j) for j in jobs]
        for fut in as_completed(futs):
            try:
                rec = fut.result()
                save_jsonl(out_path, rec, lock)
                done_runs[rec["qkey"]] = rec
                done_n += 1
            except Exception as err:
                failed += 1
                logging.error("Filter quiz job failed: %s", err)
            if done_n > 0 and (done_n % 200 == 0 or done_n + failed == len(jobs)):
                logging.info(
                    "Filter quiz progress: %d / %d (failed=%d)", done_n, len(jobs), failed
                )
    return failed


def run_blind(
    runner: EvalRunner,
    models: tuple[str, ...],
    cases: list[dict[str, Any]],
    issues_by_id: dict[str, dict[str, Any]],
    out_dir: pathlib.Path,
    audit_path: pathlib.Path,
    out_path: pathlib.Path,
    workers: int,
) -> int:
    """Run zero-cache R2 topic-blind dfull probe across all 11 conditions."""
    eids = {str(c["eval_id"]) for c in cases}
    tx_map = load_dfull(out_dir, audit_path, eids)
    done_runs = load_ckpt(out_path, "bkey")

    jobs: list[tuple[str, str, dict[str, Any], str]] = []
    for mod in models:
        for case in cases:
            eid = str(case["eval_id"])
            iss = issues_by_id[eid]
            for cond in BLIND_CONDS:
                bk = f"{mod}|{cond}|dfull|{eid}"
                if bk not in done_runs:
                    if cond in ("direct", "direct_retest"):
                        tx = ""
                    elif cond == "placebo":
                        tx = PLACEBO_TX
                    else:
                        tx = tx_map.get((mod, cond, eid), "")
                    jobs.append((mod, cond, iss, tx))

    logging.info("R2 Blind dfull: %d cached, %d pending jobs", len(done_runs), len(jobs))
    if not jobs:
        return 0

    lock = threading.Lock()
    done_n = 0
    failed = 0
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futs = [pool.submit(eval_blind, runner, *j) for j in jobs]
        for fut in as_completed(futs):
            try:
                rec = fut.result()
                save_jsonl(out_path, rec, lock)
                done_runs[rec["bkey"]] = rec
                done_n += 1
            except Exception as err:
                failed += 1
                logging.error("Blind dfull job failed: %s", err)
            if done_n > 0 and (done_n % 200 == 0 or done_n + failed == len(jobs)):
                logging.info(
                    "Blind dfull progress: %d / %d (failed=%d)", done_n, len(jobs), failed
                )
    return failed


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for R1 filtered quiz and R2 topic-blind dfull probe."""
    parser = argparse.ArgumentParser(
        description="Run zero-cache R1 filtered quiz and R2 topic-blind dfull probe."
    )
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--mode", choices=("quiz", "blind", "all"), default="all")
    parser.add_argument("--audit-file", type=str, default="")
    parser.add_argument("--quiz-file", type=str, default="")
    parser.add_argument("--out-quiz", type=str, default="")
    parser.add_argument("--out-blind", type=str, default="")
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--mock", action="store_true")
    return parser


def main() -> None:
    """Load config and corpus, run selected evaluation mode, and exit non-zero on error."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    out_dir = eval_cfg.data.output_dir

    audit_path = (
        pathlib.Path(args.audit_file) if args.audit_file else out_dir / "exp3_filter_audit.jsonl"
    )
    quiz_path = pathlib.Path(args.quiz_file) if args.quiz_file else out_dir / "full164_quiz.json"
    out_quiz = (
        pathlib.Path(args.out_quiz) if args.out_quiz else out_dir / "filter_quiz_runs.jsonl"
    )
    out_blind = (
        pathlib.Path(args.out_blind) if args.out_blind else out_dir / "blind_dfull_runs.jsonl"
    )

    quiz_data = json.loads(quiz_path.read_text(encoding="utf-8"))
    cases = [c for c in quiz_data["cases"] if c.get("items")]
    issues_by_id = {str(i["eval_id"]): i for i in load_issues(eval_cfg.data.issues_path)}
    models = (
        tuple(m.strip() for m in args.models.split(",") if m.strip())
        if args.models
        else eval_cfg.experiment.exp2_models
    )

    runner = EvalRunner(eval_cfg, force_mock=args.mock)
    failed = 0
    if args.mode in ("quiz", "all"):
        failed += run_quiz(
            runner, models, cases, issues_by_id, audit_path, out_quiz, args.workers
        )
    if args.mode in ("blind", "all"):
        failed += run_blind(
            runner, models, cases, issues_by_id, out_dir, audit_path, out_blind, args.workers
        )
    if failed > 0:
        logging.error("Evaluation finished with %d failed jobs", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()

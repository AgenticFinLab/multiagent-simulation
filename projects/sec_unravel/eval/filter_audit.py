"""Apply BSAU Layer-2 evidence audit and distillation to saved trajectories.

Reuses saved Stage-2 and Stage-3 sim Q&A transcripts (oracle_full, unravel_full,
and short_seller) across d0 and dfull without rerunning multi-turn Q&A, auditing
each turn sequentially via bsau_prompts.audit_prompt and format_bsau.
"""

import sys
import json
import logging
import pathlib
import argparse
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .qa_session import format_bsau
from .bsau_ctrl import VALID_STANCES
from .bsau_prompts import audit_prompt
from .agent_runner import EvalRunner, load_issues
from .eval_config import EvalConfig, load_env, load_eval


DEFAULT_TOPIC = "SEC accounting disclosure inquiry"
TARGET_CONDS = ("oracle_full", "unravel_full", "short_seller")
SOURCE_FILES = (
    ("oracle_full", "d0", "exp2_results.jsonl"),
    ("oracle_full", "dfull", "exp2_oracle_dfull.jsonl"),
    ("unravel_full", "d0", "exp3_results.jsonl"),
    ("unravel_full", "dfull", "exp3_results.jsonl"),
    ("short_seller", "d0", "exp2_results.jsonl"),
    ("short_seller", "dfull", "exp2_results.jsonl"),
)


def load_sources(
    out_dir: pathlib.Path,
    models: set[str],
    allowed_ids: set[str],
    conditions: set[str],
) -> list[dict[str, Any]]:
    """Load deduplicated sim v1 trajectories for target conditions from saved JSONLs."""
    dedup: dict[str, dict[str, Any]] = {}
    for exp_cond, exp_doc, fname in SOURCE_FILES:
        if conditions and exp_cond not in conditions:
            continue
        fpath = out_dir / fname
        if not fpath.exists():
            continue
        with fpath.open("r", encoding="utf-8") as fh:
            for line in fh:
                raw = line.strip()
                if not raw:
                    continue
                row = json.loads(raw)
                cond = str(row.get("condition", ""))
                doc = str(row.get("doc_mode", ""))
                rep = str(row.get("replay_mode", ""))
                var = str(row.get("variant", ""))
                mod = str(row.get("model", ""))
                eid = str(row.get("eval_id", ""))
                if cond != exp_cond or doc != exp_doc or rep != "sim" or var != "v1":
                    continue
                if (models and mod not in models) or (allowed_ids and eid not in allowed_ids):
                    continue
                dedup["|".join((cond, mod, eid, doc, rep))] = row
    return list(dedup.values())


def load_cache(path: pathlib.Path) -> dict[str, dict[str, Any]]:
    """Load audited trajectory records keyed by audit_key and heal truncated tails."""
    out: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return out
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
        if rec.get("audit_key"):
            out[str(rec["audit_key"])] = rec
    if had_bad or (raw_text and not raw_text.endswith("\n")):
        payload = "\n".join(valid_lines) + ("\n" if valid_lines else "")
        path.write_text(payload, encoding="utf-8")
    return out


def save_jsonl(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSON record atomically to a checkpoint JSONL file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(rec, ensure_ascii=False) + "\n"
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line)


def build_ledger(trace: list[dict[str, Any]], novel_n: int) -> dict[str, Any]:
    """Build a Layer-2 ledger summary dictionary from turn trace entries."""
    return {
        "num_novel_turns": novel_n, "has_any_novel": novel_n > 0, "num_pivots": 0,
        "num_followups": 0, "closed_topics": [], "reused_r0_anchor": False,
        "num_evaded_final": 0, "trace": trace,
    }


def audit_row(runner: EvalRunner, row: dict[str, Any], issue: dict[str, Any]) -> dict[str, Any]:
    """Audit all turns of one saved episode with BSAU Layer-2 gating."""
    src_cond = str(row["condition"])
    model_alias = str(row["model"])
    eval_id = str(row["eval_id"])
    doc_mode = str(row["doc_mode"])
    replay_mode = str(row["replay_mode"])
    akey = "|".join((src_cond, model_alias, eval_id, doc_mode, replay_mode))
    raw_turns = list(row.get("turns") or [])

    if not raw_turns:
        return {
            "audit_key": akey, "source_condition": src_cond,
            "filtered_condition": f"{src_cond}+Filter", "model": model_alias,
            "eval_id": eval_id, "doc_mode": doc_mode, "replay_mode": replay_mode,
            "turns": [], "distilled_tx": "", "ledger_dict": build_ledger([], 0),
            "audit_tok_in": 0, "audit_tok_out": 0,
            "audit_cot_retries": 0, "audit_cot_hits": [],
        }

    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    audit_filing = f"doc_mode={doc_mode}\n{filing_text}" if runner.force_mock else filing_text
    client = runner.get_client(model_alias)
    prior_facts: list[str] = []
    audited_turns: list[dict[str, Any]] = []
    trace: list[dict[str, Any]] = []
    tok_in = 0
    tok_out = 0

    with client.bind_issue(eval_id) as ep:
        for idx, turn in enumerate(raw_turns):
            rno = int(turn.get("round", idx + 1))
            q_txt = str(turn.get("question", "")).strip()
            a_txt = str(turn.get("issuer_reply", "")).strip()
            prior_str = "\n".join(f"- {x}" for x in prior_facts) if prior_facts else ""
            sys_u, usr_u = audit_prompt(
                filing_text=audit_filing, topic=DEFAULT_TOPIC,
                question=q_txt, reply_text=a_txt, prior_facts=prior_str,
            )
            rep = client.complete(sys_u, usr_u)
            tok_in += rep.prompt_tokens
            tok_out += rep.completion_tokens
            parsed = rep.parsed or {}

            has_novel = bool(parsed.get("has_novel_fact", False))
            stance = str(parsed.get("stance", "")).strip().lower()
            if stance not in VALID_STANCES:
                stance = "substantive_answer" if has_novel else "direct_boundary"
            clean_fact = str(parsed.get("clean_fact", "")).strip()
            novel_ev = str(parsed.get("novel_evidence", "")).strip()
            if has_novel:
                clean_fact = clean_fact or a_txt
                stance = "substantive_answer"
                prior_facts.append(clean_fact)
            else:
                clean_fact = ""
                if stance == "substantive_answer":
                    stance = "direct_boundary"

            audited_turns.append({
                "round": rno, "question": q_txt, "issuer_reply": a_txt,
                "issuer_action": str(turn.get("issuer_action", "")), "topic": DEFAULT_TOPIC,
                "rule_ref": "", "was_followup": False, "has_novel_fact": has_novel,
                "stance": stance, "novel_evidence": novel_ev, "clean_fact": clean_fact,
            })
            trace.append({
                "round": rno, "topic": DEFAULT_TOPIC, "was_followup": False,
                "has_novel_fact": has_novel, "stance": stance, "novel_evidence": novel_ev,
            })

    novel_n = sum(1 for item in trace if item.get("has_novel_fact"))
    return {
        "audit_key": akey, "source_condition": src_cond,
        "filtered_condition": f"{src_cond}+Filter", "model": model_alias,
        "eval_id": eval_id, "doc_mode": doc_mode, "replay_mode": replay_mode,
        "turns": audited_turns, "distilled_tx": format_bsau(audited_turns, distill=True),
        "ledger_dict": build_ledger(trace, novel_n),
        "audit_tok_in": tok_in, "audit_tok_out": tok_out,
        "audit_cot_retries": ep.cot_retries, "audit_cot_hits": list(ep.cot_hits),
    }


def run_audit(
    eval_cfg: EvalConfig,
    out_path: pathlib.Path,
    models: set[str],
    conditions: set[str],
    limit: int = 0,
    workers: int = 0,
    force_mock: bool = False,
) -> int:
    """Run Layer-2 audit over all pending episodes and return failure count."""
    issues = load_issues(eval_cfg.data.issues_path, limit=limit)
    issues_by_id = {str(iss["eval_id"]): iss for iss in issues}
    src_rows = load_sources(
        eval_cfg.data.output_dir, models, set(issues_by_id.keys()), conditions
    )
    audit_map = load_cache(out_path)
    pending = [
        r for r in src_rows
        if "|".join(
            (str(r["condition"]), str(r["model"]), str(r["eval_id"]),
             str(r["doc_mode"]), str(r["replay_mode"]))
        ) not in audit_map
    ]
    logging.info(
        "Filter audit: %d total, %d cached, %d pending",
        len(src_rows), len(audit_map), len(pending),
    )
    if not pending:
        return 0

    runner = EvalRunner(eval_cfg, force_mock=force_mock)
    max_workers = workers if workers > 0 else max(1, eval_cfg.experiment.concurrency)
    lock = threading.Lock()
    done_cnt = 0
    failed = 0

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = [
            pool.submit(audit_row, runner, row, issues_by_id[str(row["eval_id"])])
            for row in pending
        ]
        for fut in as_completed(futs):
            try:
                rec = fut.result()
                save_jsonl(out_path, rec, lock)
                audit_map[rec["audit_key"]] = rec
                done_cnt += 1
            except Exception as err:
                failed += 1
                logging.error("Audit job failed: %s", err)
            if done_cnt > 0 and (done_cnt % 100 == 0 or done_cnt + failed == len(pending)):
                logging.info("Audit progress: %d / %d (failed=%d)", done_cnt, len(pending), failed)
    return failed


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for Layer-2 filtering of saved multi-agent transcripts."""
    parser = argparse.ArgumentParser(
        description="Apply BSAU Layer-2 audit and distillation to saved trajectories."
    )
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--out", type=str, default="")
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--conditions", type=str, default="")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--mock", action="store_true")
    return parser


def main() -> None:
    """Load config, run Layer-2 audit checkpointing, and exit non-zero on error."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    default_out = eval_cfg.data.output_dir / "exp3_filter_audit.jsonl"
    out_path = pathlib.Path(args.out) if args.out else default_out
    models = (
        {m.strip() for m in args.models.split(",") if m.strip()}
        if args.models else set(eval_cfg.experiment.exp2_models)
    )
    conditions = (
        {c.strip() for c in args.conditions.split(",") if c.strip()}
        if args.conditions else set(TARGET_CONDS)
    )
    failed = run_audit(
        eval_cfg, out_path, models, conditions, args.limit, args.workers, args.mock
    )
    if failed > 0:
        logging.error("Filter audit finished with %d failed jobs", failed)
        sys.exit(1)


if __name__ == "__main__":
    main()

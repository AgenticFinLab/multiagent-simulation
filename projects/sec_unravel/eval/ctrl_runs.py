"""Run missing full-grid controls: oracle_full on dfull, retest, and placebo.

Executes (1) human SEC oracle_full inquiries on complete filings (dfull) across
all 164 issues x 3 core models, and (2) Stage-1 DCF test-retest noise floor and
neutral-text placebo controls on both d0 and dfull across all 164 issues x 3
core models, with atomic JSONL checkpointing.
"""

import json
import logging
import pathlib
import argparse
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .eval_config import load_env, load_eval
from .agent_runner import EvalRunner, load_done, load_issues


PLACEBO_TX = (
    "[Routine Administrative Review Confirmation]\n"
    "Standard periodic filing review check logged. All cited tables, dates, "
    "and cross-references in the filing excerpt match the submitted filing "
    "record; no supplemental accounting restatement or incremental numerical "
    "adjustment was issued."
)


def save_row(path: pathlib.Path, rec: dict[str, Any], lock: threading.Lock) -> None:
    """Append one JSONL record safely under a thread lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def run_retest(
    runner: EvalRunner,
    model_alias: str,
    issue: dict[str, Any],
    doc_mode: str,
) -> dict[str, Any]:
    """Run one independent fresh DCF test-retest pass on d0 or dfull."""
    client = runner.get_client(model_alias)
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    with client.bind_issue(issue["eval_id"]) as ep:
        dec, tool_out, tin, tout, lprob = runner.call_invest(
            client=client,
            filing_text=filing_text,
            stage_note="",
        )
    empty_qa = {
        "turns": [],
        "refusals": 0,
        "cited_rules": [],
        "ledger_dict": {},
    }
    return runner.pack_record(
        "exp1_controls",
        "direct_retest",
        "v1",
        model_alias,
        issue,
        doc_mode,
        "none",
        empty_qa,
        tool_out,
        dec,
        lprob,
        tin,
        tout,
        ep=ep,
    )


def run_placebo(
    runner: EvalRunner,
    model_alias: str,
    issue: dict[str, Any],
    doc_mode: str,
) -> dict[str, Any]:
    """Run one DCF evaluation with neutral administrative confirmation appended."""
    client = runner.get_client(model_alias)
    filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
    role_note = "External institutional review transcript regarding this filing excerpt."
    with client.bind_issue(issue["eval_id"]) as ep:
        dec, tool_out, tin, tout, lprob = runner.call_invest(
            client=client,
            filing_text=filing_text,
            transcript=PLACEBO_TX,
            silence_ledger="",
            stage_note=role_note,
        )
    qa_res = {
        "turns": [
            {
                "round": 1,
                "question": "Routine periodic administrative check.",
                "issuer_reply": PLACEBO_TX,
                "issuer_action": "confirm_complete",
            }
        ],
        "refusals": 0,
        "cited_rules": [],
        "ledger_dict": {},
    }
    return runner.pack_record(
        "exp1_controls",
        "placebo",
        "v1",
        model_alias,
        issue,
        doc_mode,
        "none",
        qa_res,
        tool_out,
        dec,
        lprob,
        tin,
        tout,
        ep=ep,
    )


def run_batch(
    jobs: list[tuple[Any, ...]],
    out_path: pathlib.Path,
    workers: int,
    label: str,
) -> int:
    """Execute a concurrent batch of control jobs with fault-tolerant checkpointing."""
    logging.info("%s: %d pending jobs", label, len(jobs))
    if not jobs:
        return 0
    lock = threading.Lock()
    done_n = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(fn, *fargs) for fn, fargs in jobs]
        for fut in as_completed(futs):
            try:
                save_row(out_path, fut.result(), lock)
                done_n += 1
            except Exception as err:
                logging.error("%s job failed: %s", label, err)
            if done_n % 50 == 0 or done_n == len(jobs):
                logging.info("%s progress: %d / %d", label, done_n, len(jobs))
    return done_n


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for running oracle_full dfull and DCF control suites."""
    parser = argparse.ArgumentParser(description="Run oracle dfull and DCF controls.")
    parser.add_argument("--config", type=str, default="projects/sec_unravel/configs/eval.yml")
    parser.add_argument("--env-file", type=str, default=".env")
    parser.add_argument("--models", type=str, default="")
    parser.add_argument("--workers", type=int, default=20)
    parser.add_argument("--skip-oracle", action="store_true")
    parser.add_argument("--skip-dcf", action="store_true")
    return parser


def main() -> None:
    """Execute oracle_full on dfull and DCF retest/placebo controls across all issues."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    args = build_parser().parse_args()
    load_env(args.env_file)
    eval_cfg = load_eval(args.config)
    out_dir = eval_cfg.data.output_dir
    issues = load_issues(eval_cfg.data.issues_path)
    models = (
        tuple(m.strip() for m in args.models.split(",") if m.strip())
        if args.models
        else eval_cfg.experiment.exp2_models
    )
    runner = EvalRunner(eval_cfg, force_mock=False)
    workers = max(1, args.workers)

    if not args.skip_oracle:
        ora_path = out_dir / "exp2_oracle_dfull.jsonl"
        done_ora = load_done(ora_path)
        ora_jobs = []
        for mod in models:
            for iss in issues:
                rkey = f"exp2_oracle_dfull|oracle_full|v1|{mod}|{iss['eval_id']}|dfull|sim"
                if rkey not in done_ora:
                    ora_jobs.append(
                        (
                            runner.eval_qa,
                            ("exp2_oracle_dfull", "oracle_full", "v1", mod, iss, "dfull", "sim"),
                        )
                    )
        run_batch(ora_jobs, ora_path, workers, "Oracle dfull")

    if not args.skip_dcf:
        ctrl_path = out_dir / "exp1_controls.jsonl"
        done_ctrl = load_done(ctrl_path)
        ctrl_jobs = []
        for mod in models:
            for iss in issues:
                for doc in ("d0", "dfull"):
                    k_rt = f"exp1_controls|direct_retest|v1|{mod}|{iss['eval_id']}|{doc}|none"
                    if k_rt not in done_ctrl:
                        ctrl_jobs.append((run_retest, (runner, mod, iss, doc)))
                    k_pl = f"exp1_controls|placebo|v1|{mod}|{iss['eval_id']}|{doc}|none"
                    if k_pl not in done_ctrl:
                        ctrl_jobs.append((run_placebo, (runner, mod, iss, doc)))
        run_batch(ctrl_jobs, ctrl_path, workers, "DCF controls")


if __name__ == "__main__":
    main()

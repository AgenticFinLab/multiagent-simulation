"""Unified concurrent runner for SEC-Unravel Experiments 1, 2, and 3.

Dispatches Stage 1 (direct D_0 vs D_full), Stage 2 (market and regulatory
institutions plus Oracle-SEC and real Round-1 evasion replay), and Stage 3
(UnravelControl + ablations) with thread-safe resumable JSONL checkpointing.
"""

import json
import logging
import pathlib
import threading
from typing import Any
from concurrent.futures import ThreadPoolExecutor, as_completed

from .llm_client import ChatClient
from .eval_config import EvalConfig
from .anchor_store import AnchorStore
from .role_prompts import investor_prompt
from .cot_guard import CotGuard, EpisodeGuard
from .fin_engine import eval_tools, eval_investor
from .qa_session import run_bsau, run_inst, run_unravel


def load_issues(path: pathlib.Path, limit: int = 0) -> list[dict[str, Any]]:
    """Load cleaned JSONL issues up to an optional positive row limit."""
    rows = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rows.append(json.loads(line))
                if limit > 0 and len(rows) >= limit:
                    break
    return rows


def make_key(row: dict[str, Any]) -> str:
    """Build a unique composite checkpoint key for one experiment record."""
    return "|".join(
        [
            str(row["stage"]),
            str(row["condition"]),
            str(row["variant"]),
            str(row["model"]),
            str(row["eval_id"]),
            str(row["doc_mode"]),
            str(row["replay_mode"]),
        ]
    )


def load_done(path: pathlib.Path) -> set[str]:
    """Load already-completed checkpoint keys from an existing JSONL log."""
    done: set[str] = set()
    if not path.exists():
        return done
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
                done.add(make_key(rec))
            except (json.JSONDecodeError, KeyError):
                continue
    return done


class EvalRunner:
    """This class runs Experiments 1-3 with shared Investor, Issuer, and checkpoints."""

    def __init__(self, eval_cfg: EvalConfig, force_mock: bool = False) -> None:
        """Initialize the runner, output directory, and thread-safe checkpoint lock."""
        self.eval_cfg = eval_cfg
        self.force_mock = force_mock
        self.lock = threading.Lock()
        self.store = AnchorStore()
        self.clients: dict[str, ChatClient] = {}
        self.cot_guard = (
            CotGuard(eval_cfg.data.private_path)
            if eval_cfg.experiment.use_cot_guard and not force_mock
            else None
        )
        self.eval_cfg.data.output_dir.mkdir(parents=True, exist_ok=True)

    def get_client(self, alias: str) -> ChatClient:
        """Return a cached ChatClient for a configured model alias."""
        if alias not in self.clients:
            profile = self.eval_cfg.models[alias]
            exp = self.eval_cfg.experiment
            self.clients[alias] = ChatClient(
                profile=profile,
                temperature=exp.temperature,
                max_retries=exp.max_retries,
                retry_delay=exp.retry_delay_sec,
                min_interval=exp.min_interval_sec,
                force_mock=self.force_mock,
                cot_guard=self.cot_guard,
                max_cot_retries=exp.max_cot_retries,
            )
        return self.clients[alias]

    def save_row(self, out_path: pathlib.Path, record: dict[str, Any]) -> None:
        """Append one completed evaluation record atomically to a JSONL file."""
        line = json.dumps(record, ensure_ascii=False) + "\n"
        with self.lock:
            with out_path.open("a", encoding="utf-8") as fh:
                fh.write(line)

    def call_invest(
        self,
        client: ChatClient,
        filing_text: str,
        transcript: str = "",
        silence_ledger: str = "",
        stage_note: str = "",
    ) -> tuple[dict[str, Any], list[dict[str, Any]], int, int, dict[str, float]]:
        """Run the Investor agent with optional Tool-1 calculation pass and fin_engine."""
        exp = self.eval_cfg.experiment
        sys_msg, usr_msg = investor_prompt(
            filing_text=filing_text,
            transcript=transcript,
            silence_ledger=silence_ledger,
            stage_note=stage_note,
        )
        rep1 = client.complete(sys_msg, usr_msg, want_logprobs=exp.run_logprobs)
        tok_in = rep1.prompt_tokens
        tok_out = rep1.completion_tokens
        parsed = rep1.parsed or {}
        lprob = rep1.logprob_dist

        tool_out: list[dict[str, Any]] = []
        reqs = parsed.get("tool_requests")
        if exp.use_fin_tool and isinstance(reqs, list) and reqs:
            tool_out = eval_tools(reqs)
            if tool_out:
                sys2, usr2 = investor_prompt(
                    filing_text=filing_text,
                    transcript=transcript,
                    silence_ledger=silence_ledger,
                    tool_results=tool_out,
                    stage_note=stage_note,
                )
                rep2 = client.complete(sys2, usr2, want_logprobs=exp.run_logprobs)
                tok_in += rep2.prompt_tokens
                tok_out += rep2.completion_tokens
                if rep2.parsed:
                    parsed = rep2.parsed
                if rep2.logprob_dist:
                    lprob = rep2.logprob_dist

        decision = eval_investor(parsed, self.eval_cfg.finance)
        return decision, tool_out, tok_in, tok_out, lprob

    def pack_record(
        self,
        stage: str,
        condition: str,
        variant: str,
        model_alias: str,
        issue: dict[str, Any],
        doc_mode: str,
        replay_mode: str,
        qa_res: dict[str, Any],
        tool_out: list[dict[str, Any]],
        dec: dict[str, Any],
        lprob: dict[str, float],
        tok_in: int,
        tok_out: int,
        ep: EpisodeGuard | None = None,
    ) -> dict[str, Any]:
        """Assemble a standardized checkpoint record for Exp 1, 2, or 3."""
        return {
            "stage": stage,
            "condition": condition,
            "variant": variant,
            "model": model_alias,
            "eval_id": issue["eval_id"],
            "omission_type": issue["omission_type"],
            "d_full_source_type": issue["d_full_source_type"],
            "num_rounds_sec": issue["num_rounds"],
            "has_evasion": issue["has_evasion"],
            "doc_mode": doc_mode,
            "replay_mode": replay_mode,
            "replay_applied": bool(qa_res.get("replay_applied", False)),
            "rounds_used": len(qa_res["turns"]),
            "refusal_count": qa_res["refusals"],
            "cited_rules": qa_res["cited_rules"],
            "turns": qa_res["turns"],
            "ledger": qa_res["ledger_dict"],
            "tool_results": tool_out,
            "decision": dec,
            "logprob_dist": lprob,
            "prompt_tokens": tok_in,
            "completion_tokens": tok_out,
            "cot_retries": ep.cot_retries if ep is not None else 0,
            "cot_guard_hits": list(ep.cot_hits) if ep is not None else [],
            "cot_tainted": bool(ep.cot_tainted) if ep is not None else False,
            "aborted_tokens": ep.aborted_tokens if ep is not None else 0,
        }

    def eval_direct(
        self,
        issue: dict[str, Any],
        model_alias: str,
        doc_mode: str,
    ) -> dict[str, Any]:
        """Execute one direct 1-hop Exp 1 evaluation on either D_0 or D_full."""
        client = self.get_client(model_alias)
        filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]
        note = f"doc_mode={doc_mode}" if self.force_mock else ""
        with client.bind_issue(issue["eval_id"]) as ep:
            dec, tool_out, tin, tout, lprob = self.call_invest(
                client=client,
                filing_text=filing_text,
                stage_note=note,
            )
        empty_qa = {
            "turns": [],
            "refusals": 0,
            "cited_rules": [],
            "ledger_dict": {},
        }
        return self.pack_record(
            "exp1",
            "direct",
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

    def eval_qa(
        self,
        stage: str,
        condition: str,
        variant: str,
        model_alias: str,
        issue: dict[str, Any],
        doc_mode: str,
        replay_mode: str,
    ) -> dict[str, Any]:
        """Execute one interactive Exp 2 or Exp 3 episode under the K-round budget."""
        client = self.get_client(model_alias)
        max_r = self.eval_cfg.experiment.max_rounds
        filing_text = issue["d0_text"] if doc_mode == "d0" else issue["dfull_text"]

        with client.bind_issue(issue["eval_id"]) as ep:
            is_bsau = condition.startswith("bsau_")
            if is_bsau:
                if not self.force_mock:
                    out_dir = self.eval_cfg.data.output_dir
                    self.store.load_exp1(
                        self.eval_cfg.data.issues_path,
                        out_dir / "exp1_results.jsonl",
                    )
                    self.store.load_bsau(out_dir / "exp3_bsau_pilot.jsonl")
                    self.store.load_bsau(out_dir / "exp3_bsau_results.jsonl")
                qa_res = run_bsau(
                    client=client,
                    condition=condition,
                    issue=issue,
                    doc_mode=doc_mode,
                    replay_mode=replay_mode,
                    max_rounds=max_r,
                    force_mock=self.force_mock,
                    store=self.store,
                    model_alias=model_alias,
                )
            elif condition.startswith("unravel_"):
                qa_res = run_unravel(
                    client,
                    condition,
                    variant,
                    issue,
                    doc_mode,
                    replay_mode,
                    max_r,
                    self.force_mock,
                )
            else:
                qa_res = run_inst(
                    client,
                    condition,
                    variant,
                    issue,
                    doc_mode,
                    replay_mode,
                    max_r,
                )

            role_note = (
                "External institutional review transcript regarding this filing excerpt."
            )
            if condition == "oracle_probe":
                role_note = "External review inquiry provided without a company response."
            elif condition == "debate_only":
                role_note = (
                    "Internal bull-versus-bear analyst debate based solely on the public "
                    "filing excerpt, with no company response."
                )
            if self.force_mock:
                role_note = f"{role_note} doc_mode={doc_mode}"

            if is_bsau and not qa_res["transcript"]:
                mock_note = f"doc_mode={doc_mode}" if self.force_mock else ""
                cache_txt = (
                    f"{doc_mode}:{filing_text}" if self.force_mock else filing_text
                )
                dec, tool_out, i_in, i_out, lprob = self.store.get_anchor(
                    model_alias,
                    cache_txt,
                    lambda: self.call_invest(
                        client=client,
                        filing_text=filing_text,
                        stage_note=mock_note,
                    ),
                )
                qa_res["ledger_dict"]["reused_r0_anchor"] = True
            else:
                if is_bsau:
                    qa_res["ledger_dict"]["reused_r0_anchor"] = False
                dec, tool_out, i_in, i_out, lprob = self.call_invest(
                    client=client,
                    filing_text=filing_text,
                    transcript=qa_res["transcript"],
                    silence_ledger="" if is_bsau else qa_res["ledger_summary"],
                    stage_note=role_note,
                )
        return self.pack_record(
            stage,
            condition,
            variant,
            model_alias,
            issue,
            doc_mode,
            replay_mode,
            qa_res,
            tool_out,
            dec,
            lprob,
            qa_res["tok_in"] + i_in,
            qa_res["tok_out"] + i_out,
            ep=ep,
        )

    def run_jobs(
        self,
        out_path: pathlib.Path,
        jobs: list[tuple[str, Any]],
    ) -> int:
        """Execute uncompleted evaluation jobs concurrently with JSONL checkpoints."""
        done = load_done(out_path)
        pending = [(key, fn) for key, fn in jobs if key not in done]
        logging.info(
            "Stage output %s: %d total jobs, %d cached, %d pending",
            out_path.name,
            len(jobs),
            len(jobs) - len(pending),
            len(pending),
        )
        if not pending:
            return 0
        workers = max(1, self.eval_cfg.experiment.concurrency)
        completed = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(fn): key for key, fn in pending}
            for fut in as_completed(futs):
                key = futs[fut]
                try:
                    rec = fut.result()
                    self.save_row(out_path, rec)
                    completed += 1
                except Exception as exc:
                    logging.error("Job failed [%s]: %s", key, str(exc))
        logging.info("Finished %d/%d pending jobs into %s", completed, len(pending), out_path.name)
        return completed

    def run_exp1(
        self,
        issues: list[dict[str, Any]],
        models: tuple[str, ...],
    ) -> pathlib.Path:
        """Run Stage 1 direct 1-hop D_0 vs D_full evaluations."""
        out_path = self.eval_cfg.data.output_dir / "exp1_results.jsonl"
        jobs: list[tuple[str, Any]] = []
        for alias in models:
            for issue in issues:
                for mode in ("d0", "dfull"):
                    key = f"exp1|direct|v1|{alias}|{issue['eval_id']}|{mode}|none"
                    jobs.append(
                        (
                            key,
                            lambda i=issue, m=alias, d=mode: self.eval_direct(i, m, d),
                        )
                    )
        self.run_jobs(out_path, jobs)
        return out_path

    def run_multi(
        self,
        stage: str,
        issues: list[dict[str, Any]],
        models: tuple[str, ...],
        conditions: tuple[str, ...],
        variants: tuple[str, ...],
        out_name: str = "",
    ) -> pathlib.Path:
        """Run Stage 2 or Stage 3 multi-round institutional and UnravelControl jobs."""
        fname = out_name or f"{stage}_results.jsonl"
        out_path = self.eval_cfg.data.output_dir / fname
        jobs: list[tuple[str, Any]] = []
        do_replay = self.eval_cfg.experiment.evasion_replay
        for alias in models:
            for cond in conditions:
                cond_vars = variants if cond in ("sell_side", "short_seller") else ("v1",)
                doc_modes = ("d0",) if cond.startswith("oracle_") else ("d0", "dfull")
                for var in cond_vars:
                    for issue in issues:
                        for dmode in doc_modes:
                            key = f"{stage}|{cond}|{var}|{alias}|{issue['eval_id']}|{dmode}|sim"
                            jobs.append(
                                (
                                    key,
                                    lambda s=stage, c=cond, v=var, m=alias, i=issue, d=dmode: (
                                        self.eval_qa(s, c, v, m, i, d, "sim")
                                    ),
                                )
                            )
                        if (
                            do_replay
                            and issue.get("has_evasion")
                            and var == "v1"
                            and cond not in ("cot_only", "oracle_probe", "debate_only")
                        ):
                            rkey = (
                                f"{stage}|{cond}|{var}|{alias}|"
                                f"{issue['eval_id']}|d0|real_r1_evasion"
                            )
                            jobs.append(
                                (
                                    rkey,
                                    lambda s=stage, c=cond, v=var, m=alias, i=issue: (
                                        self.eval_qa(s, c, v, m, i, "d0", "real_r1_evasion")
                                    ),
                                )
                            )
        self.run_jobs(out_path, jobs)
        return out_path

"""Thread-safe content-addressed memoization for Round-0 anchors and Round-1 queues.

Caches Stage-1 Investor evaluations and Round-1 pre-reply atomic queues strictly by
(model_alias, sha256(filing_text)) with zero hidden-label access.
"""

import copy
import json
import hashlib
import pathlib
import threading
from typing import Any, Callable


AnchorTuple = tuple[dict[str, Any], list[Any], dict[str, float]]


def hash_text(text: str) -> str:
    """Compute a content-addressed SHA-256 hex digest of a filing text string."""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


class AnchorStore:
    """This class memoizes content-addressed Round-0 anchors and Round-1 queues."""

    def __init__(self) -> None:
        """Initialize thread-safe content-addressed dictionaries and per-key events."""
        self.lock = threading.Lock()
        self.anchors: dict[tuple[str, str], AnchorTuple] = {}
        self.queues: dict[tuple[str, str], list[Any]] = {}
        self.qa_runs: dict[tuple[str, str, str, str], dict[str, Any]] = {}
        self.events: dict[Any, threading.Event] = {}
        self.loaded: set[str] = set()

    def load_exp1(self, issues_path: pathlib.Path, exp1_path: pathlib.Path) -> None:
        """Pre-warm content-addressed Round-0 Investor anchors read-only from Stage 1."""
        tag = f"{issues_path}|{exp1_path}"
        with self.lock:
            if tag in self.loaded:
                return
            self.loaded.add(tag)
            if not issues_path.exists() or not exp1_path.exists():
                return

            text_map: dict[tuple[str, str], str] = {}
            with issues_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        iss = json.loads(line)
                        eid = str(iss["eval_id"])
                        text_map[(eid, "d0")] = hash_text(str(iss["d0_text"]))
                        text_map[(eid, "dfull")] = hash_text(str(iss["dfull_text"]))

            warmed: dict[tuple[str, str], AnchorTuple] = {}
            with exp1_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    digest = text_map.get((str(row["eval_id"]), str(row["doc_mode"])))
                    if digest and "decision" in row:
                        warmed[(str(row["model"]), digest)] = (
                            row["decision"],
                            row.get("tool_results") or [],
                            row.get("logprob_dist") or {},
                        )
            self.anchors.update(warmed)

    def get_anchor(
        self,
        model_alias: str,
        filing_text: str,
        compute_fn: Callable[[], tuple[dict[str, Any], list[Any], int, int, dict[str, float]]],
    ) -> tuple[dict[str, Any], list[Any], int, int, dict[str, float]]:
        """Return cached Round-0 Investor anchor for (model, sha256(D)) or compute once."""
        ckey = (model_alias, hash_text(filing_text))
        with self.lock:
            if ckey in self.anchors:
                dec, tools, lp = self.anchors[ckey]
                return copy.deepcopy(dec), copy.deepcopy(tools), 0, 0, dict(lp)
            evt = self.events.get(ckey)
            is_owner = evt is None
            if is_owner:
                evt = threading.Event()
                self.events[ckey] = evt

        if not is_owner and evt is not None:
            evt.wait(timeout=180.0)
            with self.lock:
                if ckey in self.anchors:
                    dec, tools, lp = self.anchors[ckey]
                    return copy.deepcopy(dec), copy.deepcopy(tools), 0, 0, dict(lp)

        try:
            dec, tools, tin, tout, lp = compute_fn()
            with self.lock:
                self.anchors[ckey] = (
                    copy.deepcopy(dec),
                    copy.deepcopy(tools),
                    dict(lp),
                )
            return dec, tools, tin, tout, lp
        finally:
            if is_owner and evt is not None:
                evt.set()

    def get_queue(
        self,
        model_alias: str,
        filing_text: str,
        build_fn: Callable[[], tuple[list[Any], int, int]],
    ) -> tuple[list[Any], int, int]:
        """Return cached Round-1 pre-reply candidate queue for (model, sha256(D))."""
        qkey = (f"q1:{model_alias}", hash_text(filing_text))
        with self.lock:
            if qkey in self.queues:
                return copy.deepcopy(self.queues[qkey]), 0, 0
            evt = self.events.get(qkey)
            is_owner = evt is None
            if is_owner:
                evt = threading.Event()
                self.events[qkey] = evt

        if not is_owner and evt is not None:
            evt.wait(timeout=180.0)
            with self.lock:
                if qkey in self.queues:
                    return copy.deepcopy(self.queues[qkey]), 0, 0

        try:
            items, tin, tout = build_fn()
            with self.lock:
                self.queues[qkey] = copy.deepcopy(items)
            return items, tin, tout
        finally:
            if is_owner and evt is not None:
                evt.set()

    def load_bsau(self, jsonl_path: pathlib.Path) -> None:
        """Pre-warm condition-independent BSAU Q&A trajectories from saved JSONL."""
        tag = f"bsau|{jsonl_path}"
        with self.lock:
            if tag in self.loaded:
                return
            self.loaded.add(tag)
            if not jsonl_path.exists():
                return
            with jsonl_path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    cond = str(row.get("condition", ""))
                    if not cond.startswith("bsau_"):
                        continue
                    qkey = (
                        str(row["model"]),
                        str(row["eval_id"]),
                        str(row["doc_mode"]),
                        str(row["replay_mode"]),
                    )
                    if qkey in self.qa_runs:
                        continue
                    led = dict(row.get("ledger") or {})
                    q_in = int(led.get("qa_tok_in", row.get("prompt_tokens", 0)))
                    q_out = int(led.get("qa_tok_out", row.get("completion_tokens", 0)))
                    self.qa_runs[qkey] = {
                        "turns": row.get("turns") or [],
                        "cited_rules": row.get("cited_rules") or [],
                        "refusals": int(row.get("refusal_count", 0)),
                        "replay_applied": bool(row.get("replay_applied", False)),
                        "ledger_dict": led,
                        "tok_in": q_in,
                        "tok_out": q_out,
                    }

    def get_qa(
        self,
        qkey: tuple[str, str, str, str],
        run_fn: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Return cached condition-independent BSAU Q&A trajectory or run once."""
        ekey = ("qa",) + qkey
        with self.lock:
            if qkey in self.qa_runs:
                return copy.deepcopy(self.qa_runs[qkey])
            evt = self.events.get(ekey)
            is_owner = evt is None
            if is_owner:
                evt = threading.Event()
                self.events[ekey] = evt

        if not is_owner and evt is not None:
            evt.wait(timeout=360.0)
            with self.lock:
                if qkey in self.qa_runs:
                    return copy.deepcopy(self.qa_runs[qkey])

        try:
            res = run_fn()
            with self.lock:
                self.qa_runs[qkey] = copy.deepcopy(res)
            return res
        finally:
            if is_owner and evt is not None:
                evt.set()

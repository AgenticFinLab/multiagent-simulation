"""Black-box acceptance and unit tests for heterogeneous filter and blind dfull."""

import json
import pathlib
import tempfile
import unittest
from typing import Any
from unittest.mock import patch
from dataclasses import replace

from projects.sec_unravel.eval import blind_quiz
from projects.sec_unravel.eval import filter_audit
from projects.sec_unravel.eval import filter_stats
from projects.sec_unravel.eval.eval_config import load_eval
from projects.sec_unravel.eval.llm_client import ChatClient
from projects.sec_unravel.eval.anchor_store import AnchorStore
from projects.sec_unravel.eval.agent_runner import EvalRunner, load_issues


CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "configs" / "eval.yml"


def make_issue(eid: str) -> dict[str, Any]:
    """Create a minimal synthetic issue dictionary for offline mock runs."""
    return {
        "eval_id": eid, "omission_type": "item303_trend_omission",
        "d_full_source_type": "corresp_verbatim_proposed",
        "d0_text": "Revenue declined moderately in 20X5.",
        "dfull_text": "doc_mode=dfull\nGAAP reconciliation confirms volume fell 9%.",
    }


def make_case(eid: str) -> dict[str, Any]:
    """Create a synthetic quiz case with true, false, and d0 reverse-refutation items."""
    return {
        "eval_id": eid, "topic_phrase": "Hidden segment margin deterioration",
        "omission_type": "item303_trend_omission", "items": [
            {"id": 0, "statement": "Segment volume fell 9%.", "gold_label": "true",
             "verifier_d0_prob": 0.50, "verifier_dfull_prob": 0.99},
            {"id": 1, "statement": "Volume grew 15%.", "gold_label": "false",
             "verifier_d0_prob": 0.85, "verifier_dfull_prob": 0.01},
        ],
    }


def write_jsonl(path: pathlib.Path, rows: list[dict[str, Any]]) -> None:
    """Write a list of JSON-serializable dictionaries to a JSONL file."""
    path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def make_row(cond: str, eid: str, doc: str, turns: list[dict[str, Any]]) -> dict[str, Any]:
    """Create a synthetic sim v1 trajectory row for filter_audit tests."""
    return {
        "condition": cond, "model": "mock_llm", "eval_id": eid,
        "doc_mode": doc, "replay_mode": "sim", "variant": "v1", "turns": turns,
    }


class TestFilterEval(unittest.TestCase):
    """This class tests filter_audit, blind_quiz, and filter_stats contracts."""

    def test_sources(self) -> None:
        """Verify exact episode, turn, and zero-turn counts from saved sim JSONLs."""
        cfg = load_eval(CONFIG_PATH)
        issues = load_issues(cfg.data.issues_path)
        self.assertEqual(len(issues), 164)
        eids = {str(i["eval_id"]) for i in issues}
        models = set(cfg.experiment.exp2_models)
        rows = filter_audit.load_sources(
            cfg.data.output_dir, models, eids, set(filter_audit.TARGET_CONDS)
        )
        self.assertEqual(len(rows), 2952)

        counts = {c: [0, 0, 0] for c in filter_audit.TARGET_CONDS}
        for row in rows:
            self.assertEqual((row["replay_mode"], row["variant"]), ("sim", "v1"))
            self.assertIn(row["model"], models)
            self.assertIn(row["eval_id"], eids)
            turns = row.get("turns") or []
            entry = counts[str(row["condition"])]
            entry[0] += 1
            entry[1] += len(turns)
            entry[2] += 0 if turns else 1

        self.assertEqual(counts["oracle_full"], [984, 1560, 0])
        self.assertEqual(counts["unravel_full"], [984, 2019, 212])
        self.assertEqual(counts["short_seller"], [984, 2813, 4])
        self.assertEqual(sum(v[2] for v in counts.values()), 216)

    def test_blindprompt(self) -> None:
        """Verify topic_phrase and quiz markers are absent from blind_prompt."""
        sys_empty, usr_empty = blind_quiz.blind_prompt("Filing text.", "   \n ")
        sys_full, usr_full = blind_quiz.blind_prompt("Filing text.", "Supplemental note.")
        for msg in (sys_empty, usr_empty, sys_full, usr_full):
            self.assertNotIn("topic_phrase", msg)
            self.assertNotIn("DISCLOSURE SUFFICIENCY TOPIC", msg)
            self.assertNotIn("FACTUAL STATEMENTS TO VERIFY", msg)

        self.assertIn("unresolved_gap", sys_empty)
        self.assertIn("gap_confidence", sys_empty)
        self.assertNotIn("SUPPLEMENTAL DISCLOSURES", usr_empty)
        self.assertIn("SUPPLEMENTAL DISCLOSURES", usr_full)

    def test_mockaudit(self) -> None:
        """Verify force_mock dfull suppression and zero-turn LLM short-circuit."""
        cfg = load_eval(CONFIG_PATH)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = pathlib.Path(tmp_dir)
            iss_p = tmp_p / "issues.jsonl"
            write_jsonl(iss_p, [make_issue("EVAL-M1"), make_issue("EVAL-M2")])
            t_nov = [{"round": 1, "question": "Q1", "issuer_reply": "Adjusted cost is $12M."}]
            write_jsonl(
                tmp_p / "exp2_results.jsonl", [make_row("oracle_full", "EVAL-M1", "d0", t_nov)]
            )
            write_jsonl(
                tmp_p / "exp2_oracle_dfull.jsonl",
                [make_row("oracle_full", "EVAL-M1", "dfull", t_nov)],
            )
            write_jsonl(
                tmp_p / "exp3_results.jsonl", [make_row("unravel_full", "EVAL-M2", "d0", [])]
            )
            t_cfg = replace(
                cfg, data=replace(cfg.data, issues_path=iss_p, output_dir=tmp_p),
                experiment=replace(cfg.experiment, concurrency=1),
            )
            out_p = tmp_p / "exp3_filter_audit.jsonl"
            with patch.object(
                ChatClient, "complete", autospec=True, wraps=ChatClient.complete
            ) as sp:
                failed = filter_audit.run_audit(
                    t_cfg, out_p, {"mock_llm"}, {"oracle_full", "unravel_full"}, force_mock=True
                )
            self.assertEqual(failed, 0)
            # Only the 2 non-empty episodes invoke ChatClient.complete (0 calls for EVAL-M2).
            self.assertEqual(sp.call_count, 2)
            cache = filter_audit.load_cache(out_p)
            d0_r = cache["oracle_full|mock_llm|EVAL-M1|d0|sim"]
            df_r = cache["oracle_full|mock_llm|EVAL-M1|dfull|sim"]
            z_r = cache["unravel_full|mock_llm|EVAL-M2|d0|sim"]
            self.assertTrue(d0_r["turns"][0]["has_novel_fact"])
            self.assertIn("[Supplemental Disclosure | Topic:", d0_r["distilled_tx"])
            self.assertFalse(df_r["turns"][0]["has_novel_fact"])
            self.assertEqual((df_r["distilled_tx"], z_r["distilled_tx"]), ("", ""))
            self.assertEqual((z_r["turns"], z_r["audit_tok_in"], z_r["audit_tok_out"]), ([], 0, 0))

    def test_resume(self) -> None:
        """Verify corrupted-line checkpoint resume and zero AnchorStore cache calls."""
        cfg = load_eval(CONFIG_PATH)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_p = pathlib.Path(tmp_dir)
            iss_p = tmp_p / "issues.jsonl"
            issues = [make_issue("EVAL-R1"), make_issue("EVAL-R2")]
            cases = [make_case("EVAL-R1"), make_case("EVAL-R2")]
            write_jsonl(iss_p, issues)
            t_r = [{"round": 1, "question": "Q", "issuer_reply": "Adjusted $5M."}]
            write_jsonl(
                tmp_p / "exp2_results.jsonl",
                [make_row("oracle_full", eid, "d0", t_r) for eid in ("EVAL-R1", "EVAL-R2")],
            )
            audit_p = tmp_p / "exp3_filter_audit.jsonl"
            seed_a = {
                "audit_key": "oracle_full|mock_llm|EVAL-R1|d0|sim",
                "source_condition": "oracle_full", "filtered_condition": "oracle_full+Filter",
                "model": "mock_llm", "eval_id": "EVAL-R1", "doc_mode": "d0",
                "replay_mode": "sim", "turns": [], "distilled_tx": "",
            }
            audit_p.write_text(json.dumps(seed_a) + '\n{"audit_key": "bad\n', encoding="utf-8")
            self.assertEqual(len(filter_audit.load_cache(audit_p)), 1)
            t_cfg = replace(
                cfg, data=replace(cfg.data, issues_path=iss_p, output_dir=tmp_p),
                experiment=replace(cfg.experiment, concurrency=1),
            )
            self.assertEqual(filter_audit.run_audit(
                t_cfg, audit_p, {"mock_llm"}, {"oracle_full"}, force_mock=True
            ), 0)
            self.assertEqual(len(filter_audit.load_cache(audit_p)), 2)

            q_out, b_out = tmp_p / "filter_quiz_runs.jsonl", tmp_p / "blind_dfull_runs.jsonl"
            q_out.write_text(
                json.dumps({"qkey": "mock_llm|oracle_full+Filter|d0|EVAL-R1", "answers": {}})
                + '\n{"qkey": "bad\n', encoding="utf-8",
            )
            b_out.write_text(
                json.dumps({"bkey": "mock_llm|direct|dfull|EVAL-R1", "unresolved_gap": False})
                + '\n{"bkey": "bad\n', encoding="utf-8",
            )
            self.assertEqual(len(blind_quiz.load_ckpt(q_out, "qkey")), 1)
            self.assertEqual(len(blind_quiz.load_ckpt(b_out, "bkey")), 1)
            runner = EvalRunner(t_cfg, force_mock=True)
            by_id = {i["eval_id"]: i for i in issues}
            with patch.object(
                AnchorStore, "get_anchor", side_effect=AssertionError("Anchor used")
            ) as mock_anc, patch.object(
                ChatClient, "complete", autospec=True, wraps=ChatClient.complete
            ) as spy_cmp:
                fq = blind_quiz.run_quiz(runner, ("mock_llm",), cases, by_id, audit_p, q_out, 2)
                fb = blind_quiz.run_blind(
                    runner, ("mock_llm",), cases, by_id, tmp_p, audit_p, b_out, 2
                )
            self.assertEqual((fq, fb, mock_anc.call_count), (0, 0, 0))
            # 11 pending quiz calls + 21 pending blind calls = 32 fresh calls even for tx == "".
            self.assertEqual(spy_cmp.call_count, 32)
            self.assertEqual(len(blind_quiz.load_ckpt(q_out, "qkey")), 12)
            self.assertEqual(len(blind_quiz.load_ckpt(b_out, "bkey")), 22)

    def test_stats(self) -> None:
        """Verify quiz strata counts, completeness guard, and condition splits."""
        cfg = load_eval(CONFIG_PATH)
        quiz_data = json.loads((cfg.data.output_dir / "full164_quiz.json").read_text("utf-8"))
        all_cases = quiz_data["cases"]
        val_cases = [c for c in all_cases if c.get("items")]
        self.assertEqual((len(val_cases), len(filter_stats.get_discarded(all_cases))), (159, 5))
        counts = {
            st: sum(
                1 for c in val_cases for it in c["items"] if filter_stats.match_stratum(it, st)
            )
            for st in filter_stats.STRATA_KEYS
        }
        self.assertEqual(
            counts, {"all": 585, "true": 322, "false": 263, "d0_reverse_refutation": 22}
        )
        with self.assertRaises(RuntimeError):
            filter_stats.check_grid(
                {}, {}, {}, [c["eval_id"] for c in all_cases],
                [c["eval_id"] for c in val_cases], cfg.experiment.exp2_models, False
            )

        c1, c2 = make_case("EVAL-S1"), make_case("EVAL-S2")
        c3 = {"eval_id": "EVAL-S3", "topic_phrase": "Discarded", "items": []}
        meta = {"EVAL-S1": {"cik": "1001"}, "EVAL-S2": {"cik": "1002"}}
        base_q, flt_q, blind_r = {}, {}, {}
        ans = {"0": {"verdict": "true", "prob_true": 0.9},
               "1": {"verdict": "false", "prob_true": 0.1}}
        for eid in ("EVAL-S1", "EVAL-S2"):
            for cond in filter_stats.D0_CONDS:
                dst = flt_q if cond in filter_stats.FILTER_CONDS else base_q
                dst[f"mock_llm|{cond}|d0|{eid}"] = {"answers": ans, "unresolved_gap": False}
            for cond in filter_stats.DF_CONDS:
                dst = flt_q if cond in filter_stats.FILTER_CONDS else base_q
                dst[f"mock_llm|{cond}|dfull|{eid}"] = {"answers": ans, "unresolved_gap": False}
                blind_r[f"mock_llm|{cond}|dfull|{eid}"] = {"unresolved_gap": False}

        audit_r = {"oracle_full|mock_llm|EVAL-S1|d0|sim": {
            "source_condition": "oracle_full", "model": "mock_llm", "doc_mode": "d0",
            "distilled_tx": "Fact.",
            "turns": [{"has_novel_fact": True, "stance": "substantive_answer"}],
        }}
        rep = filter_stats.compute_summary(
            {"cases": [c1, c2, c3]}, base_q, flt_q, blind_r, audit_r,
            meta, ("mock_llm",), skip_complete=True
        )
        self.assertEqual((rep["n_validated_cases"], rep["n_discarded_cases"]), (2, 1))
        d0_c = set(rep["quiz_stratification"]["mock_llm"]["all"]["d0"])
        df_c = set(rep["quiz_stratification"]["mock_llm"]["all"]["dfull"])
        bl_c = set(rep["dfull_false_alarm"]["mock_llm"]["conditions"])
        self.assertEqual((d0_c, df_c, bl_c), (
            set(filter_stats.D0_CONDS), set(filter_stats.DF_CONDS), set(filter_stats.DF_CONDS),
        ))
        rev = rep["quiz_stratification"]["mock_llm"]["d0_reverse_refutation"]["d0"]["direct"]
        self.assertEqual(rev["n_items"], 2)

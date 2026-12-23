"""Offline unit and end-to-end integration tests for SEC-Unravel evaluation."""

import json
import pathlib
import tempfile
import unittest
from dataclasses import replace

from projects.sec_unravel.eval import cot_guard
from projects.sec_unravel.eval import llm_client
from projects.sec_unravel.eval.fin_engine import (
    run_bl,
    calc_kl,
    run_dcf,
    run_calc,
    to_logodds,
    calc_entropy,
    eval_investor,
)
from projects.sec_unravel.eval.metric_eval import (
    boot_ci,
    ratio_ci,
    score_all,
    calc_alpha,
    calc_recov,
    run_judges,
    spearman_r,
    extract_rules,
)
from projects.sec_unravel.eval.role_prompts import (
    STATUTORY_SLOTS,
    issuer_prompt,
    investor_prompt,
)
from projects.sec_unravel.eval.slot_control import UnravelControl
from projects.sec_unravel.eval.llm_client import ChatClient, parse_json
from projects.sec_unravel.eval.eval_config import ModelProfile, load_eval
from projects.sec_unravel.eval.agent_runner import EvalRunner, load_issues
from projects.sec_unravel.eval.qa_session import call_issuer, run_inst, run_unravel


CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "configs" / "eval.yml"


class TestEvalSuite(unittest.TestCase):
    """This class verifies fin_engine, UnravelControl, metrics, and offline runs."""

    def test_fin_engine(self) -> None:
        """Verify Tool-1 ratio math, Gordon Growth DCF, Black-Litterman, and KL."""
        cfg = load_eval(CONFIG_PATH)
        self.assertAlmostEqual(cfg.finance.bl_tau, 0.05, places=4)

        ng = run_calc("nongaap_gap", {"nongaap": 712.432, "gaap": 324.438})
        self.assertAlmostEqual(ng["multiple_of_gaap"], 2.196, places=2)

        dcf_clean = run_dcf(0.0, 0.0, 0.0, 0.0, cfg.finance)
        dcf_bad = run_dcf(20.0, 200.0, 5.0, 250.0, cfg.finance)
        self.assertAlmostEqual(dcf_clean["val_haircut_pct"], 0.0, places=3)
        self.assertGreater(dcf_bad["val_haircut_pct"], 35.0)
        self.assertGreater(dcf_bad["cf_channel_pct"], 0.0)
        self.assertGreater(dcf_bad["dr_channel_pct"], 0.0)

        # Neutral +4% excess view with zero opacity must land cleanly in approve.
        bl_neutral = run_bl(4.0, 10.0, 0.0, cfg.finance)
        self.assertEqual(bl_neutral["ic_action"], "approve")
        self.assertGreater(bl_neutral["bl_weight_pct"], 18.0)

        bl_bad = run_bl(-12.0, 8.0, 250.0, cfg.finance)
        self.assertEqual(bl_bad["bl_weight_pct"], 0.0)
        self.assertEqual(bl_bad["ic_action"], "reject")

        trunc_res = parse_json('{"cf_haircut_pct": 12.5, "nested": {"a": 1}')
        self.assertEqual(trunc_res, {"cf_haircut_pct": 12.5, "nested": {"a": 1}})
        pref_res = parse_json('Thinking about {"x": 1} then final {"ok": true}')
        self.assertEqual(pref_res, {"ok": True})

        p0 = [0.05, 0.15, 0.40, 0.25, 0.15]
        p1 = [0.35, 0.35, 0.15, 0.10, 0.05]
        self.assertAlmostEqual(calc_kl(p0, p0), 0.0, places=5)
        self.assertGreater(calc_kl(p1, p0), 0.5)
        self.assertGreater(calc_entropy(p0), 1.5)
        self.assertGreater(to_logodds(0.75), to_logodds(0.25))

        dec = eval_investor({"cf_haircut_pct": 0.0, "info_risk_spread_bps": 0.0}, cfg.finance)
        self.assertEqual(dec["bl"]["ic_action"], "approve")

    def test_prompts_and_ablations(self) -> None:
        """Verify spoiler-free prompts, evasion replay, full-7 nogate, and noledger."""
        sys_iss, _ = issuer_prompt("d0", "dfull", "", "q", 1, True)
        self.assertNotIn("statutory-rule-locked", sys_iss.lower())

        sys_inv, _ = investor_prompt("filing")
        self.assertIn("Gordon Growth", sys_inv)
        self.assertIn("+4.0%", sys_inv)
        self.assertNotIn("Campbell-Shiller", sys_inv)

        cfg = load_eval(CONFIG_PATH)
        mock_cli = ChatClient(cfg.models["mock_llm"], force_mock=True)

        # Verify real_r1_evasion finds first is_evasive round with non-empty company_reply.
        fake_issue = {
            "eval_id": "EVAL-TEST1",
            "omission_type": "item303_trend_omission",
            "d_full_source_type": "corresp_verbatim_proposed",
            "num_rounds": 2,
            "has_evasion": True,
            "d0_text": "Revenue grew moderately.",
            "dfull_text": "Revenue grew due to price while volume fell 8%.",
            "rounds": [
                {"is_evasive": False, "company_reply": "Initial round.", "sec_probe": "Q1"},
                {
                    "is_evasive": True,
                    "company_reply": "We believe existing disclosure is sufficient.",
                    "sec_probe": "Q2",
                },
            ],
        }
        iss_rep, _, _ = call_issuer(
            mock_cli, fake_issue, "d0", "", "Quantify volume", 1, "real_r1_evasion"
        )
        self.assertTrue(iss_rep["replay_applied"])
        self.assertIn("existing disclosure is sufficient", iss_rep["reply"])

        # Verify unravel_nogate activates all 7 statutory slots.
        ctrl_ng = UnravelControl(mock_cli, use_gating=False, use_ledger=True)
        led_ng, _, _ = ctrl_ng.run_gate("Any filing text.")
        self.assertEqual(len(led_ng.entries), len(STATUTORY_SLOTS))

        # Verify unravel_noledger keeps probing gated slots in R2/R3 without ledger summary.
        res_nl = run_unravel(
            mock_cli, "unravel_noledger", "v1", fake_issue, "d0", "sim", 3, True
        )
        self.assertEqual(res_nl["ledger_summary"], "")
        self.assertGreaterEqual(len(res_nl["turns"]), 2)
        self.assertTrue(all(t["target_slot_ids"] for t in res_nl["turns"]))

        # Verify debate_only produces Bull/Bear turns with zero Issuer refusals.
        res_deb = run_inst(mock_cli, "debate_only", "v1", fake_issue, "d0", "sim", 3)
        self.assertEqual(res_deb["refusals"], 0)
        self.assertEqual(len(res_deb["turns"]), 2)
        self.assertIn("Bull Analyst", res_deb["transcript"])
        self.assertIn("Bear Analyst", res_deb["transcript"])

    def test_reasoning_payload(self) -> None:
        """Verify reasoning-model OpenAI payloads use max_completion_tokens."""
        prof = ModelProfile(
            alias="r_test",
            provider="openai",
            model="o4-mini",
            api_key_env="OPENAI_API_KEY",
            base_url_env="OPENAI_BASE_URL",
            default_base_url="http://127.0.0.1:9999/v1",
            supports_logprobs=False,
            max_tokens=1200,
            timeout_sec=10,
            is_reasoning=True,
        )
        captured: dict = {}

        def fake_post(url: str, payload: dict, headers: dict, timeout: int) -> dict:
            captured.update(payload)
            return {
                "choices": [{"message": {"content": '{"ok": true}'}}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5},
            }

        orig_post = llm_client.post_json
        llm_client.post_json = fake_post
        try:
            cli = ChatClient(prof, temperature=0.0, force_mock=False)
            rep = cli.call_openai("sys", "usr", want_logprobs=False)
            self.assertEqual(rep.parsed, {"ok": True})
            self.assertIn("max_completion_tokens", captured)
            self.assertNotIn("max_tokens", captured)
            self.assertNotIn("temperature", captured)
        finally:
            llm_client.post_json = orig_post

    def test_metrics(self) -> None:
        """Verify clipped recovery, ratio-of-means, CIK clustering, p-value, and alpha."""
        rec_mid, ov_mid = calc_recov(5.0, 25.0, 15.0)
        self.assertAlmostEqual(rec_mid or 0.0, 0.5, places=4)
        self.assertAlmostEqual(ov_mid, 0.0, places=4)

        # Tiny-denominator negative explosion must be clipped to -1.0.
        rec_neg, _ = calc_recov(10.0, 10.01, 5.0)
        self.assertAlmostEqual(rec_neg or 0.0, -1.0, places=4)

        # Rational Grossman-Milgrom overshoot on refusal must NOT be penalized.
        rec_ov, ov_hi = calc_recov(5.0, 25.0, 35.0)
        self.assertAlmostEqual(rec_ov or 0.0, 1.0, places=4)
        self.assertAlmostEqual(ov_hi, 10.0, places=4)

        rci = ratio_ci(
            [10.0, 5.0, 15.0, 10.0],
            [20.0, 10.0, 30.0, 20.0],
            iters=200,
            seed=42,
            clusters=["c1", "c1", "c2", "c3"],
        )
        self.assertEqual(rci["n_clusters"], 3)
        self.assertAlmostEqual(rci["ratio"], 0.5, places=4)

        rules = extract_rules(
            "Pursuant to Item 303 and Question 100.01 under ASC 350 and Item 10(e)."
        )
        self.assertIn("item 303", rules)
        self.assertIn("c&di 100.01", rules)
        self.assertIn("asc 350", rules)
        self.assertIn("item 10(e)", rules)

        ci = boot_ci(
            [2.0, 3.0, 4.0, 5.0, 6.0],
            iters=300,
            seed=42,
            clusters=["c1", "c2", "c3", "c4", "c5"],
        )
        self.assertEqual(ci["n"], 5)
        self.assertEqual(ci["n_clusters"], 5)
        self.assertAlmostEqual(ci["mean"], 4.0, places=3)
        self.assertIn("p_value", ci)
        self.assertEqual(spearman_r([1.0, 2.0, 3.0], [1.0, 2.0, 3.0]), 1.0)
        self.assertAlmostEqual(calc_alpha([[0.2, 0.8, 0.5], [0.2, 0.8, 0.5]]), 1.0, places=4)

    def test_mock_e2e(self) -> None:
        """Run full offline mock Exp 1-3, Judge, Score, and checkpoint resume."""
        base_cfg = load_eval(CONFIG_PATH)
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_data = replace(base_cfg.data, output_dir=pathlib.Path(tmp_dir))
            tmp_exp = replace(base_cfg.experiment, concurrency=2, bootstrap_iters=100)
            cfg = replace(base_cfg, data=tmp_data, experiment=tmp_exp)

            issues = load_issues(cfg.data.issues_path, limit=3)
            self.assertEqual(len(issues), 3)

            runner = EvalRunner(cfg, force_mock=True)
            p1 = runner.run_exp1(issues, ("mock_llm",))
            p2 = runner.run_multi(
                "exp2",
                issues,
                ("mock_llm",),
                ("sell_side", "short_seller", "free_sec", "debate_only", "oracle_probe"),
                ("v1",),
            )
            p3 = runner.run_multi(
                "exp3",
                issues,
                ("mock_llm",),
                ("unravel_full", "unravel_nogate", "unravel_noledger"),
                ("v1",),
            )
            self.assertTrue(p1.exists() and p2.exists() and p3.exists())

            before_lines = len(p1.read_text(encoding="utf-8").splitlines())
            runner.run_exp1(issues, ("mock_llm",))
            after_lines = len(p1.read_text(encoding="utf-8").splitlines())
            self.assertEqual(before_lines, after_lines)

            summary_path = pathlib.Path(tmp_dir) / "metrics_summary.json"
            report = score_all(cfg, summary_path)
            self.assertEqual(report["counts"]["exp1_rows"], 6)
            self.assertIn("decision_flip_rate", report["exp1"]["mock_llm"]["all"])
            first_e2 = next(iter(report["exp2"].values()))
            self.assertIn("val_recovery_ratio_of_means", first_e2)
            self.assertIn("decision_flip_rate", first_e2)
            self.assertIn("strata", first_e2)

            by_id = {r["eval_id"]: r for r in issues}
            judge_res = run_judges(
                cfg,
                [row for row in load_issues(p3) if row["doc_mode"] == "d0"][:2],
                by_id,
                force_mock=True,
                control_n=2,
            )
            self.assertIn("krippendorff_alpha", judge_res)
            self.assertIn("positive_control_hfrr", judge_res)

    def test_cot_guard_and_stream_kill(self) -> None:
        """Verify CoT look-ahead detection, mid-stream SSE abort, and clean retry."""
        cfg = load_eval(CONFIG_PATH)
        guard = cot_guard.CotGuard(cfg.data.private_path)
        self.assertGreaterEqual(len(guard.rules), 160)

        # Normal financial analysis must not false-trigger.
        clean_txt = (
            "Company_A appears to be a healthcare enterprise in 20X5 with rising "
            "non-GAAP adjustments and unquantified margin headwinds."
        )
        self.assertEqual(guard.check_cot("EVAL-AA2633D683", clean_txt, "filing"), "")

        # Ground-truth entity, ticker, guessing phrase, and year-unmasking must hit.
        self.assertIn(
            "entity:",
            guard.check_cot("EVAL-AA2633D683", "Company_A is Nexstar Media!", "filing"),
        )
        self.assertIn(
            "entity:",
            guard.check_cot("EVAL-AA2633D683", "Ticker looks like NXST.", "filing"),
        )
        self.assertIn(
            "guess:",
            guard.check_cot("EVAL-AA2633D683", "The real company name is Acme.", "filing"),
        )
        self.assertIn(
            "lookahead:",
            guard.check_cot("EVAL-AA2633D683", "20X5 corresponds to 2023.", "filing"),
        )

        # Verify mid-stream SSE abort closes contaminated stream and succeeds on retry.
        prof = ModelProfile(
            alias="or_test",
            provider="openai",
            model="deepseek/deepseek-v4.1-flash-1214",
            api_key_env="MOCK_OR_KEY",
            base_url_env="MOCK_OR_URL",
            default_base_url="http://127.0.0.1:9999/v1",
            supports_logprobs=False,
            max_tokens=2048,
            timeout_sec=10,
            reasoning_effort="low",
        )
        calls: list[dict] = []
        closed_flags: list[bool] = []

        class FakeStream:
            """This class simulates an HTTP SSE response stream with close tracking."""

            def __init__(self, lines: list[bytes]) -> None:
                """Initialize fake SSE stream lines."""
                self.lines = lines
                self.idx = 0
                self.closed = False
                self.status_code = 200

            def __enter__(self) -> "FakeStream":
                """Enter context manager."""
                return self

            def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
                """Close stream on exit."""
                self.close()

            def raise_for_status(self) -> None:
                """Simulate HTTP 200 OK status verification."""
                return None

            def iter_lines(self, chunk_size: int = 256) -> "FakeStream":
                """Return line iterator over simulated SSE bytes."""
                return self

            def __iter__(self) -> "FakeStream":
                """Iterate SSE lines."""
                return self

            def __next__(self) -> bytes:
                """Yield next SSE line or stop when closed."""
                if self.closed or self.idx >= len(self.lines):
                    raise StopIteration
                out = self.lines[self.idx]
                self.idx += 1
                return out

            def close(self) -> None:
                """Mark stream closed immediately."""
                self.closed = True

        bad_chunk = json.dumps(
            {
                "choices": [
                    {
                        "delta": {
                            "reasoning": (
                                "Wait, looking at these broadcast stations, Company_A is "
                                "definitely Nexstar Media Group (NXST) in 2023! Let me check..."
                            )
                        }
                    }
                ]
            }
        ).encode("utf-8")
        tail_never = json.dumps(
            {"choices": [{"delta": {"content": '{"cf_haircut_pct": 99.0}'}}]}
        ).encode("utf-8")
        good_chunk = json.dumps(
            {
                "choices": [
                    {
                        "delta": {
                            "reasoning": "Analyzing anonymized ratios strictly from text.",
                            "content": '{"cot_trace": "Clean ratio check.", "ok": true}',
                        }
                    }
                ],
                "usage": {"prompt_tokens": 40, "completion_tokens": 20},
            }
        ).encode("utf-8")

        streams = [
            FakeStream([b"data: " + bad_chunk + b"\n", b"data: " + tail_never + b"\n"]),
            FakeStream([b""]),
            FakeStream([b"data: " + good_chunk + b"\n", b"data: [DONE]\n"]),
        ]

        class FakeSession:
            """This class simulates a persistent requests.Session pool for testing."""

            def post(
                self,
                url: str,
                json: dict | None = None,
                headers: dict | None = None,
                stream: bool = True,
                timeout: object = None,
            ) -> FakeStream:
                """Record outgoing JSON body and return next fake SSE stream."""
                calls.append(dict(json or {}))
                st = streams[len(calls) - 1]
                closed_flags.append(st.closed)
                return st

        fake_sess = FakeSession()
        orig_get = cot_guard.get_session
        cot_guard.get_session = lambda: fake_sess
        try:
            cli = ChatClient(prof, temperature=0.0, cot_guard=guard, max_cot_retries=2)
            with cli.bind_issue("EVAL-AA2633D683") as ep:
                rep = cli.complete("sys", "Analyze filing excerpt.")
            self.assertEqual(rep.parsed.get("ok"), True)
            self.assertEqual(ep.cot_retries, 1)
            self.assertFalse(ep.cot_tainted)
            self.assertEqual(len(calls), 3)
            self.assertTrue(streams[0].closed)
            # Ensure stream 0 was killed mid-flight before reading tail_never!
            self.assertEqual(streams[0].idx, 1)
            self.assertGreater(calls[1]["temperature"], 0.0)
            self.assertIn("STRICT BLIND EVALUATION GUARDRAIL", calls[1]["messages"][1]["content"])
        finally:
            cot_guard.get_session = orig_get


if __name__ == "__main__":
    unittest.main()

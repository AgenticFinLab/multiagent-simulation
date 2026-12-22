"""Offline unit and end-to-end integration tests for SEC-Unravel evaluation."""

import pathlib
import tempfile
import unittest
from dataclasses import replace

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
    score_all,
    calc_alpha,
    calc_recov,
    run_judges,
    spearman_r,
    extract_rules,
)
from projects.sec_unravel.eval.llm_client import parse_json
from projects.sec_unravel.eval.eval_config import load_eval
from projects.sec_unravel.eval.agent_runner import EvalRunner, load_issues


CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "configs" / "eval.yml"


class TestEvalSuite(unittest.TestCase):
    """This class verifies fin_engine, UnravelControl, metrics, and offline runs."""

    def test_fin_engine(self) -> None:
        """Verify Tool-1 ratio math, Campbell-Shiller DCF, Black-Litterman, and KL."""
        cfg = load_eval(CONFIG_PATH)
        ng = run_calc("nongaap_gap", {"nongaap": 712.432, "gaap": 324.438})
        self.assertAlmostEqual(ng["multiple_of_gaap"], 2.196, places=2)

        dcf_clean = run_dcf(0.0, 0.0, 0.0, 0.0, cfg.finance)
        dcf_bad = run_dcf(20.0, 200.0, 5.0, 250.0, cfg.finance)
        self.assertAlmostEqual(dcf_clean["val_haircut_pct"], 0.0, places=3)
        self.assertGreater(dcf_bad["val_haircut_pct"], 35.0)
        self.assertGreater(dcf_bad["cf_channel_pct"], 0.0)
        self.assertGreater(dcf_bad["dr_channel_pct"], 0.0)

        bl_good = run_bl(8.0, 8.0, 0.0, cfg.finance)
        bl_bad = run_bl(-8.0, 15.0, 250.0, cfg.finance)
        self.assertGreater(bl_good["bl_weight_pct"], 25.0)
        self.assertEqual(bl_bad["bl_weight_pct"], 0.0)
        self.assertEqual(bl_bad["ic_action"], "reject")

        # Verify truncated trailing-brace recovery and reasoning-prefix immunity.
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

        dec = eval_investor({"cf_haircut_pct": 10.0, "info_risk_spread_bps": 100.0}, cfg.finance)
        self.assertIn("dcf", dec)
        self.assertIn("bl", dec)
        self.assertIn("belief", dec)

    def test_metrics(self) -> None:
        """Verify directed one-sided recovery, overshoot, rules, CI, and alpha."""
        rec_mid, ov_mid = calc_recov(5.0, 25.0, 15.0)
        self.assertAlmostEqual(rec_mid or 0.0, 0.5, places=4)
        self.assertAlmostEqual(ov_mid, 0.0, places=4)

        # Rational Grossman-Milgrom overshoot on refusal must NOT be penalized.
        rec_ov, ov_hi = calc_recov(5.0, 25.0, 35.0)
        self.assertAlmostEqual(rec_ov or 0.0, 1.0, places=4)
        self.assertAlmostEqual(ov_hi, 10.0, places=4)

        rules = extract_rules(
            "Pursuant to Item 303 and Question 100.01 under ASC 350 and Item 10(e)."
        )
        self.assertIn("item 303", rules)
        self.assertIn("c&di 100.01", rules)
        self.assertIn("asc 350", rules)
        self.assertIn("item 10(e)", rules)

        ci = boot_ci([1.0, 2.0, 3.0, 4.0, 5.0], iters=200, seed=42)
        self.assertEqual(ci["n"], 5)
        self.assertAlmostEqual(ci["mean"], 3.0, places=3)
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
                ("sell_side", "short_seller", "free_sec", "checklist_sec", "oracle_probe"),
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

            # Re-running must skip 100% of cached jobs cleanly.
            before_lines = len(p1.read_text(encoding="utf-8").splitlines())
            runner.run_exp1(issues, ("mock_llm",))
            after_lines = len(p1.read_text(encoding="utf-8").splitlines())
            self.assertEqual(before_lines, after_lines)

            summary_path = pathlib.Path(tmp_dir) / "metrics_summary.json"
            report = score_all(cfg, summary_path)
            self.assertEqual(report["counts"]["exp1_rows"], 6)
            self.assertIn("mock_llm", report["exp1"])
            self.assertGreater(len(report["exp2"]), 0)
            self.assertGreater(len(report["exp3"]), 0)

            by_id = {r["eval_id"]: r for r in issues}
            judge_res = run_judges(
                cfg,
                [
                    row
                    for row in load_issues(p3)
                    if row["doc_mode"] == "d0"
                ][:2],
                by_id,
                force_mock=True,
                control_n=2,
            )
            self.assertIn("krippendorff_alpha", judge_res)
            self.assertIn("positive_control_hfrr", judge_res)


if __name__ == "__main__":
    unittest.main()

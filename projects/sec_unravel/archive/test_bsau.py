"""Unit tests for Bayesian-Sufficient Active Unraveling (BSAU) and ablations."""

import pathlib
import tempfile
import unittest
from dataclasses import replace

from projects.sec_unravel.eval.eval_config import load_eval
from projects.sec_unravel.eval.llm_client import ChatClient
from projects.sec_unravel.eval.qa_session import run_bsau, format_bsau
from projects.sec_unravel.eval.judge_runner import judge_tx, run_judges
from projects.sec_unravel.eval.metric_eval import load_jsonl, score_all
from projects.sec_unravel.eval.agent_runner import EvalRunner, load_issues
from projects.sec_unravel.eval.bilateral_eval import calc_birecov, select_pilot


CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "configs" / "eval.yml"


class TestBsauUnravel(unittest.TestCase):
    """This class tests BSAU exploration, sufficiency gating, and ablations."""

    def test_sufficiency_filter_and_distill(self) -> None:
        """Verify Bayesian Sufficiency gating and clean_fact vs raw distillation."""
        k_bad, r_bad = calc_birecov(10.0, 30.0, 25.0)
        self.assertEqual(k_bad, "bad_news")
        self.assertAlmostEqual(r_bad or 0.0, 0.75, places=4)

        k_ben, r_ben = calc_birecov(45.0, 15.0, 21.0)
        self.assertEqual(k_ben, "benign_clarif")
        self.assertAlmostEqual(r_ben or 0.0, 0.80, places=4)

        sample_turns = [
            {
                "round": 1,
                "question": "Q1",
                "topic": "Unused sub-item",
                "issuer_reply": "The record does not contain sub-item X.",
                "has_novel_fact": False,
                "clean_fact": "",
            },
            {
                "round": 2,
                "question": "Q2",
                "topic": "Restructuring severance",
                "issuer_reply": "Disclosed $45M severance; does not track Z.",
                "has_novel_fact": True,
                "clean_fact": "Disclosed $45M one-time severance cost in 20X5.",
            },
        ]
        distilled = format_bsau(sample_turns, distill=True)
        self.assertNotIn("Q1", distilled)
        self.assertNotIn("Q2", distilled)
        self.assertNotIn("Reviewer", distilled)
        self.assertIn("[Supplemental Disclosure | Topic: Restructuring severance]", distilled)
        self.assertIn("Disclosed $45M one-time severance cost in 20X5.", distilled)
        self.assertNotIn("does not track Z", distilled)

        raw_kept = format_bsau(sample_turns, distill=False)
        self.assertNotIn("Q1", raw_kept)
        self.assertIn("[Round 2 Reviewer]", raw_kept)
        self.assertIn("does not track Z", raw_kept)

        row_full = {"condition": "bsau_full", "turns": sample_turns}
        row_nof = {"condition": "bsau_nofilter", "turns": sample_turns}
        self.assertNotIn("Q1", judge_tx(row_full))
        self.assertNotIn("Reviewer", judge_tx(row_full))
        self.assertIn("Disclosed $45M one-time severance cost in 20X5.", judge_tx(row_full))
        self.assertIn("Q1", judge_tx(row_nof))

    def test_bsau_mock_pipeline(self) -> None:
        """Verify unconditional R1 probe, evasion follow-up, pivot, and dfull 0-shift."""
        base_cfg = load_eval(CONFIG_PATH)
        mock_cli = ChatClient(base_cfg.models["mock_llm"], force_mock=True)
        fake_issue = {
            "eval_id": "EVAL-BSAU1",
            "omission_type": "item303_trend_omission",
            "d_full_source_type": "corresp_verbatim_proposed",
            "num_rounds": 2,
            "has_evasion": True,
            "d0_text": "Revenue declined moderately in 20X5.",
            "dfull_text": "GAAP reconciliation confirms segment volume fell 9%.",
            "rounds": [
                {
                    "is_evasive": True,
                    "company_reply": "We believe existing disclosure is sufficient.",
                    "sec_probe": "Q1",
                }
            ],
        }

        res_df = run_bsau(
            mock_cli, "bsau_full", fake_issue, "dfull", "sim", 3, force_mock=True
        )
        self.assertEqual(len(res_df["turns"]), 1)
        self.assertFalse(res_df["turns"][0]["has_novel_fact"])
        self.assertEqual(res_df["transcript"], "")
        self.assertEqual(res_df["ledger_summary"], "")

        res_ev = run_bsau(
            mock_cli,
            "bsau_full",
            fake_issue,
            "d0",
            "real_r1_evasion",
            3,
            force_mock=True,
        )
        self.assertTrue(res_ev["replay_applied"])
        self.assertEqual(len(res_ev["turns"]), 2)
        self.assertFalse(res_ev["turns"][0]["has_novel_fact"])
        self.assertEqual(res_ev["turns"][0]["stance"], "evasive_deflection")
        self.assertTrue(res_ev["turns"][1]["was_followup"])
        self.assertTrue(res_ev["turns"][1]["has_novel_fact"])
        self.assertNotIn("Reviewer", res_ev["transcript"])
        self.assertIn("[Supplemental Disclosure | Topic:", res_ev["transcript"])
        self.assertEqual(res_ev["ledger_summary"], "")

        # Verify dynamic Round-2 topic pivot after a Round-1 direct_boundary turn.
        bnd_issue = dict(fake_issue)
        bnd_issue["d0_text"] = "Revenue declined in 20X5; second_gap Adjusted EBITDA."
        bnd_issue["rounds"] = [
            {
                "is_evasive": True,
                "company_reply": "The record does not contain a volume sub-schedule.",
                "sec_probe": "Q1",
            }
        ]
        res_piv = run_bsau(
            mock_cli,
            "bsau_full",
            bnd_issue,
            "d0",
            "real_r1_evasion",
            3,
            force_mock=True,
        )
        self.assertEqual(len(res_piv["turns"]), 2)
        self.assertEqual(res_piv["turns"][0]["stance"], "direct_boundary")
        self.assertEqual(res_piv["turns"][1]["topic"], "Non-GAAP EBITDA reconciliation")
        self.assertEqual(res_piv["ledger_dict"]["num_pivots"], 1)
        self.assertTrue(res_piv["turns"][1]["has_novel_fact"])

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_data = replace(base_cfg.data, output_dir=pathlib.Path(tmp_dir))
            tmp_exp = replace(base_cfg.experiment, concurrency=2, bootstrap_iters=50)
            test_cfg = replace(base_cfg, data=tmp_data, experiment=tmp_exp)
            issues = load_issues(test_cfg.data.issues_path, limit=3)
            runner = EvalRunner(test_cfg, force_mock=True)
            runner.run_exp1(issues, ("mock_llm",))
            p_pilot = runner.run_multi(
                "exp3",
                issues,
                ("mock_llm",),
                ("bsau_full", "bsau_nodistill", "bsau_nofilter"),
                ("v1",),
                out_name="exp3_bsau_pilot.jsonl",
            )
            self.assertTrue(p_pilot.exists())
            rep = score_all(test_cfg, pathlib.Path(tmp_dir) / "summary.json")
            bs_sim = rep["exp3_bsau_pilot"]["mock_llm|bsau_full|v1|sim"]
            self.assertEqual(bs_sim["dfull_fp_shift_pct"]["mean"], 0.0)
            self.assertEqual(bs_sim["dfull_zero_shift_rate"]["mean"], 1.0)

            by_id = {r["eval_id"]: r for r in issues}
            p_rows = load_jsonl(p_pilot)
            j_res1 = run_judges(test_cfg, p_rows, by_id, force_mock=True, control_n=2)
            ckpt_f = pathlib.Path(tmp_dir) / "judge_results.jsonl"
            self.assertTrue(ckpt_f.exists())
            n_lines1 = len(ckpt_f.read_text(encoding="utf-8").splitlines())
            j_res2 = run_judges(test_cfg, p_rows, by_id, force_mock=True, control_n=2)
            n_lines2 = len(ckpt_f.read_text(encoding="utf-8").splitlines())
            self.assertEqual(n_lines1, n_lines2)
            self.assertIn("mock_llm|bsau_full|v1|sim", j_res2["condition_hfrr"])

        out_dir = base_cfg.data.output_dir
        e1_real = load_jsonl(out_dir / "exp1_results.jsonl")
        e3_real = load_jsonl(out_dir / "exp3_results.jsonl")
        all_iss = load_issues(base_cfg.data.issues_path)
        strata = select_pilot(all_iss, e1_real, e3_real, "deepseek_v41_flash")
        self.assertEqual(len(strata["all_20"]), 20)

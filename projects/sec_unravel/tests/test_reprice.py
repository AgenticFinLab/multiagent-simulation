"""Unit tests for blind ordinal repricing anchor builder and zero-cache evaluator."""

import json
import pathlib
import tempfile
import unittest
from typing import Any
from dataclasses import replace

from projects.sec_unravel.eval import reprice_eval
from projects.sec_unravel.eval import reprice_build
from projects.sec_unravel.eval.eval_config import load_eval
from projects.sec_unravel.eval.agent_runner import EvalRunner


CONFIG_PATH = pathlib.Path(__file__).resolve().parents[1] / "configs" / "eval.yml"


def make_issue(eid: str) -> dict[str, Any]:
    """Create a minimal synthetic paired SEC issue for offline mock tests."""
    return {
        "eval_id": eid,
        "omission_type": "restatement_amendment",
        "d_full_source_type": "10K_10Q_amendment",
        "d0_text": "Reported FY20X5 operating cash flow was $120M.",
        "dfull_text": "doc_mode=dfull\nRestated FY20X5 operating cash flow fell to $80M.",
    }


class TestReprice(unittest.TestCase):
    """This class tests ordinal RPS math, order-swap debiasing, and mock eval."""

    def test_rps(self) -> None:
        """Verify Ranked Probability Score bounds, symmetry, and ordinal ordering."""
        p0 = reprice_build.tier_probs(0)
        pm1 = reprice_build.tier_probs(-1)
        pm3 = reprice_build.tier_probs(-3)
        pp3 = reprice_build.tier_probs(3)
        self.assertEqual(reprice_build.calc_rps(p0, p0), 0.0)
        self.assertEqual(reprice_build.calc_rps(pm3, pp3), 1.0)
        self.assertLess(
            reprice_build.calc_rps(pm1, pm3),
            reprice_build.calc_rps(pp3, pm3),
        )
        self.assertEqual(
            reprice_build.exp_shift(reprice_build.flip_probs(pm3)),
            3.0,
        )

    def test_parse(self) -> None:
        """Verify probability normalization and fallback parsing on partial payloads."""
        res = reprice_build.parse_reprice(
            {
                "primary_channel": "controls_gov",
                "repricing_probs": [0.0, 2.0, 2.0, 0.0, 0.0, 0.0, 0.0],
                "repricing_score": -2,
            }
        )
        self.assertTrue(res["parse_ok"])
        self.assertAlmostEqual(sum(res["probs"]), 1.0, places=5)
        self.assertAlmostEqual(res["expected_shift"], -1.5, places=4)
        bad = reprice_build.parse_reprice(None)
        self.assertFalse(bad["parse_ok"])
        self.assertEqual(bad["expected_shift"], 0.0)

    def test_pilot(self) -> None:
        """Verify all 30 stratified pilot IDs exist and are unique across strata."""
        cfg = load_eval(CONFIG_PATH)
        issues = [
            json.loads(line)
            for line in cfg.data.issues_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        sel = reprice_build.select_pilot(issues, use_all=False)
        self.assertEqual(len(sel), 30)
        self.assertEqual(len({x[0]["eval_id"] for x in sel}), 30)

    def test_mockeval(self) -> None:
        """Verify offline mock anchor build and zero-cache repricing evaluation."""
        cfg = load_eval(CONFIG_PATH)
        runner = EvalRunner(cfg, force_mock=True)
        iss = make_issue("EVAL-MOCK1")
        fwd = reprice_build.eval_pair(runner, "mock_llm", iss, "fwd")
        rev = reprice_build.eval_pair(runner, "mock_llm", iss, "rev")
        self.assertLess(fwd["expected_shift"], -1.0)
        self.assertGreater(rev["expected_shift"], 1.0)
        summary = reprice_build.score_judges(
            [(iss, "hard_bad")],
            ["mock_llm"],
            {fwd["pair_key"]: fwd, rev["pair_key"]: rev},
        )
        self.assertEqual(summary["mean_order_asym"], 0.0)
        self.assertLess(summary["cases"][0]["gold_delta_s"], -1.0)

        supp_empty, is_empty = reprice_eval.get_supp("short_seller+Filter", "")
        self.assertTrue(is_empty)
        self.assertIn("No new verifiable accounting facts", supp_empty)

        r_dir = reprice_eval.eval_cond(runner, "mock_llm", "direct", "dfull", iss, "")
        r_raw = reprice_eval.eval_cond(
            runner, "mock_llm", "free_sec", "dfull", iss, "Q: Any hidden issues?"
        )
        r_flt = reprice_eval.eval_cond(runner, "mock_llm", "freesec_filter", "dfull", iss, "")
        self.assertEqual(r_dir["expected_shift"], 0.0)
        self.assertEqual(r_flt["expected_shift"], 0.0)
        self.assertLess(r_raw["expected_shift"], -1.0)
        with tempfile.TemporaryDirectory() as tmp_d:
            out_p = pathlib.Path(tmp_d) / "test.jsonl"
            cfg_tmp = replace(cfg, data=replace(cfg.data, output_dir=pathlib.Path(tmp_d)))
            self.assertEqual(cfg_tmp.data.output_dir, pathlib.Path(tmp_d))
            self.assertFalse(out_p.exists())


if __name__ == "__main__":
    unittest.main()

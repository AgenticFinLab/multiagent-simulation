"""Unit tests for frozen SEC-Unravel table aggregation and Holm corrections."""

import unittest

from projects.sec_unravel.eval import freeze_tables
from projects.sec_unravel.eval import reprice_build


class TestFreezeTables(unittest.TestCase):
    """This class tests Holm step-down correction and slice diagnostics."""

    def test_holm(self) -> None:
        """Verify monotonic Holm-Bonferroni step-down adjusted p-values."""
        raw = {"a": 0.001, "b": 0.010, "c": 0.040, "d": 0.500}
        adj = freeze_tables.holm_adjust(raw)
        self.assertAlmostEqual(adj["a"], 0.004, places=4)
        self.assertAlmostEqual(adj["b"], 0.030, places=4)
        self.assertAlmostEqual(adj["c"], 0.080, places=4)
        self.assertAlmostEqual(adj["d"], 0.500, places=4)
        self.assertLessEqual(adj["a"], adj["b"])
        self.assertLessEqual(adj["b"], adj["c"])
        self.assertLessEqual(adj["c"], adj["d"])

    def test_nonempty(self) -> None:
        """Verify non-empty supplement filter excludes empty_supp episodes."""
        cases = [
            {"eval_id": "E1", "gold_probs": reprice_build.tier_probs(-2)},
            {"eval_id": "E2", "gold_probs": reprice_build.tier_probs(0)},
        ]
        runs = {}
        for mod in freeze_tables.MAIN_MODELS:
            for cond in freeze_tables.TABLE2_CONDS:
                for eid in ("E1", "E2"):
                    for doc in ("d0", "dfull"):
                        is_emp = eid == "E2" or doc == "dfull"
                        runs[f"{mod}|{cond}|{eid}|{doc}"] = {
                            "probs": reprice_build.tier_probs(-1 if doc == "d0" else 0),
                            "expected_shift": -1.0 if doc == "d0" else 0.0,
                            "empty_supp": is_emp,
                        }
        res = freeze_tables.check_nonempty(cases, runs)
        cell = res["deepseek_v41_flash"]["freesec_filter"]
        self.assertEqual(cell["n_d0"], 1)
        self.assertEqual(cell["n_dfull"], 0)
        self.assertIsNotNone(cell["d0_filter"])
        self.assertIsNone(cell["dfull_filter"])

    def test_order(self) -> None:
        """Verify order-consistency filter retains only sign-concordant cases."""
        cases = [
            {
                "eval_id": "A_OK",
                "gold_delta_s": -1.5,
                "gold_probs": reprice_build.tier_probs(-2),
                "judges": {"j1": {"fwd_shift": -1.5, "rev_shift": 1.5}},
            },
            {
                "eval_id": "A_FLIP",
                "gold_delta_s": -0.6,
                "gold_probs": reprice_build.tier_probs(-1),
                "judges": {"j1": {"fwd_shift": -1.6, "rev_shift": -0.4}},
            },
        ]
        runs = {
            f"{m}|{c}|{e}|d0": {"probs": reprice_build.tier_probs(-1), "expected_shift": -1.0}
            for m in freeze_tables.MAIN_MODELS
            for c in freeze_tables.TABLE2_CONDS
            for e in ("A_OK", "A_FLIP")
        }
        out = freeze_tables.check_order(cases, runs)
        self.assertEqual(out["counts"]["adv_all"], 2)
        self.assertEqual(out["counts"]["adv_consistent"], 1)


if __name__ == "__main__":
    unittest.main()

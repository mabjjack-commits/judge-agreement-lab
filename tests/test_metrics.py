import itertools as it
import unittest
from fractions import Fraction as F
from pathlib import Path

from judge_agreement_lab.metrics import analyze
from judge_agreement_lab.records import Panel, load_panel

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
WEIGHTS = ("nominal", "linear", "quadratic")


def panel(items, size=2):
    return Panel(list("ABC"[:len(items[0])]), list("xyz"[:size]), list(items),
                 None, {"dropped_items": 0})


def reference(items, size, mode):
    """Enumerate observed and crossed items using exact agreement credits."""
    def credit(a, b):
        if mode == "nominal":
            return F(a == b)
        gap = F(abs(a - b), size - 1)
        return 1 - (gap if mode == "linear" else gap * gap)

    judges = list(it.combinations(range(len(items[0])), 2))
    obs = sum(credit(x[a], x[b]) for x in items for a, b in judges)
    exp = sum(credit(x[a], y[b]) for x in items for y in items for a, b in judges)
    obs /= len(items) * len(judges)
    exp /= len(items) ** 2 * len(judges)
    kappa = (obs - exp) / (1 - exp) if exp < 1 and len(items) > 1 else None
    return tuple(float(v) if v is not None else None for v in (obs, exp, kappa))


class AgreementTests(unittest.TestCase):
    def check_reference(self, items, size, mode):
        report = analyze(panel(items, size), mode)
        result = report["summary"]
        self.assertEqual((result["observed_agreement"], result["expected_agreement"],
                          result["kappa"]), reference(items, size, mode), (items, mode))
        counts = report["per_label"]
        self.assertEqual(sum(row["matched_pairs"] for row in counts), result["matches"])
        self.assertEqual(sum(row["disputed_pairs"] for row in counts),
                         2 * (result["comparisons"] - result["matches"]))

    def test_all_binary_tables_through_eight_items(self):
        choices = list(it.product(range(2), repeat=2))
        cases = 0
        for n in range(1, 9):
            for items in it.combinations_with_replacement(choices, n):
                self.check_reference(items, 2, "nominal")
                cases += 1
        self.assertEqual(cases, 494)

    def test_all_three_level_tables_through_four_items(self):
        choices = list(it.product(range(3), repeat=2))
        cases = 0
        for n in range(1, 5):
            for items in it.combinations_with_replacement(choices, n):
                for mode in WEIGHTS:
                    self.check_reference(items, 3, mode)
                cases += 1
        self.assertEqual(cases, 714)

    def test_three_judges_three_items_all_binary_assignments(self):
        for items in it.product(list(it.product(range(2), repeat=3)), repeat=3):
            self.check_reference(items, 2, "nominal")

    def test_three_judges_ordinal_cross_products(self):
        items = [(0, 0, 0), (0, 1, 2), (2, 1, 2), (1, 2, 2), (0, 0, 1)]
        for mode in WEIGHTS:
            self.check_reference(items, 3, mode)

    def test_pair_example_by_hand(self):
        data = load_panel(EXAMPLES / "pair.csv", "A,B", "low,mid,high")
        for weights, kappa, obs, exp in [
            ("nominal", 1/2, 4/6, 1/3),
            ("linear", 2/5, 3/4, 7/12),
            ("quadratic", 2/7, 19/24, 17/24),
        ]:
            r = analyze(data, weights)
            s = r["summary"]
            self.assertEqual(r["pairs"][0]["table"], [[1, 1, 0], [0, 2, 0], [1, 0, 1]])
            self.assertEqual(s["method"], "cohen")
            self.assertEqual(s["exact_agreement"], 4/6)
            self.assertEqual(s["observed_agreement"], obs)
            self.assertEqual(s["expected_agreement"], exp)
            self.assertEqual(s["kappa"], kappa)
            self.assertEqual([row["specific_agreement"] for row in r["per_label"]],
                             [1/2, 4/5, 2/3])

    def test_panel_example_by_hand(self):
        data = load_panel(EXAMPLES / "panel.jsonl", "A,B,C", "low,high")
        r = analyze(data)
        self.assertEqual(r["summary"]["method"], "conger")
        self.assertEqual(r["summary"]["expected_agreement"], 11/24)
        self.assertEqual(r["summary"]["kappa"], 5/13)
        self.assertEqual(r["unanimity_rate"], 1/2)
        self.assertEqual([p["kappa"] for p in r["pairs"]], [1/2, 1/2, 1/5])
        self.assertNotEqual(r["summary"]["kappa"], 0.4)

    def test_pair_swap_transposes_table(self):
        for mode in WEIGHTS:
            a, b = (analyze(load_panel(EXAMPLES / "pair.csv", roster, "low,mid,high"), mode)
                    for roster in ("A,B", "B,A"))
            self.assertEqual(a["summary"], b["summary"])
            self.assertEqual(a["per_label"], b["per_label"])
            self.assertEqual(b["pairs"][0]["table"],
                             list(map(list, zip(*a["pairs"][0]["table"]))))

    def test_panel_rater_order_invariance(self):
        for mode in WEIGHTS:
            results = [analyze(load_panel(EXAMPLES / "panel.jsonl", ",".join(order),
                                          "low,high"), mode)
                       for order in it.permutations("ABC")]
            for result in results[1:]:
                self.assertEqual(result["summary"], results[0]["summary"])
                self.assertEqual(result["per_label"], results[0]["per_label"])

    def test_nominal_permutation_and_ordinal_reversal(self):
        def summary(labels, mode):
            data = load_panel(EXAMPLES / "pair.csv", "A,B", labels)
            return analyze(data, mode)["summary"]

        for mode in WEIGHTS:
            original = summary("low,mid,high", mode)
            self.assertEqual(original, summary("high,mid,low", mode))
            changed = summary("mid,low,high", mode)
            if mode == "nominal":
                self.assertEqual(original, changed)
            else:
                self.assertNotEqual(original["kappa"], changed["kappa"])

    def test_zero_denominator_and_unused_level(self):
        for mode in WEIGHTS:
            r = analyze(panel([(0, 0)] * 12), mode)
            self.assertEqual(r["summary"]["exact_agreement"], 1)
            self.assertIsNone(r["summary"]["kappa"])
            self.assertEqual(r["summary"]["kappa_status"], "zero_expected_disagreement")
            self.assertIsNone(r["per_label"][1]["specific_agreement"])

    def test_one_undefined_pair_still_enters_panel_summary(self):
        items = [(0, 0, 0), (0, 0, 1), (0, 0, 1)]
        r = analyze(panel(items))
        self.assertIsNone(r["pairs"][0]["kappa"])
        self.assertEqual(r["summary"]["comparisons"], 9)
        self.assertEqual(r["summary"]["kappa"], 0)
        self.check_reference(items, 2, "nominal")

    def test_one_item_has_counts_only(self):
        result = analyze(panel([(0, 1)]))["summary"]
        self.assertEqual(result["kappa_status"], "single_item")
        self.assertIsNone(result["kappa"])
        self.assertEqual(result["exact_agreement"], 0)

    def test_perfect_opposite_and_constant_different(self):
        for mode in WEIGHTS:
            for items, kappa in [([(0, 0), (1, 1)], 1), ([(0, 1), (1, 0)], -1),
                                 ([(0, 1), (0, 1)], 0)]:
                self.assertEqual(analyze(panel(items), mode)["summary"]["kappa"], kappa)

    def test_high_agreement_can_have_zero_kappa(self):
        data = load_panel(EXAMPLES / "skew.csv", "A,B", "keep,revise")
        report = analyze(data)
        self.assertEqual(report["marginals"], {"A": [10, 0], "B": [9, 1]})
        self.assertTrue(any("single label" in w for w in report["warnings"]))
        metrics = report["summary"]
        self.assertEqual(metrics["observed_agreement"], 0.9)
        self.assertEqual(metrics["expected_agreement"], 0.9)
        self.assertEqual(metrics["kappa"], 0)
        self.assertEqual(metrics["kappa_status"], "ok")

    def test_unused_interior_rank_is_not_compressed(self):
        data = load_panel(EXAMPLES / "pair.csv", "A,B", "low,unused,mid,high")
        report = analyze(data, "linear")
        self.assertIsNone(report["per_label"][1]["specific_agreement"])
        self.assertEqual(report["summary"]["observed_agreement"], 1 - 5/18)
        self.assertEqual(report["pairs"][0]["table"][1], [0, 0, 0, 0])
        self.assertEqual(report["summary"]["kappa"], reference(data.ratings, 4, "linear")[2])

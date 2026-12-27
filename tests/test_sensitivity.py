"""Compare every omission with literal deletion and exact crossed-item credits."""

import itertools as it
import json
import subprocess
import sys
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from judge_agreement_lab.metrics import analyze
from judge_agreement_lab.records import DataError, Panel, load_panel
from judge_agreement_lab.sensitivity import MAX_GROUPS, leave_one_group_out

ROOT = Path(__file__).resolve().parents[1]
FLAG = "--leave-one-group-out"


def grouped(ratings, groups, levels=2):
    return Panel(list(range(len(ratings[0]))), list(range(levels)), ratings, groups,
                 {"dropped_items": 0, "missing_policy": "error"})


def oracle(items, levels, mode):
    def credit(a, b):
        if mode == "nominal":
            return F(a == b)
        return 1 - F(abs(a - b), levels - 1) ** (1 if mode == "linear" else 2)

    # Ordered pairs and a Cartesian product of items, without marginal counts.
    pairs = list(it.permutations(range(len(items[0])), 2))
    n = len(items)
    observed = sum(credit(row[a], row[b]) for a, b in pairs for row in items) / (n * len(pairs))
    expected = sum(credit(x[a], y[b]) for a, b in pairs
                   for x in items for y in items) / (n * n * len(pairs))
    kappa = (observed - expected) / (1 - expected) if n > 1 and expected < 1 else None
    return observed, expected, kappa


class SensitivityMath(unittest.TestCase):
    def compare(self, panel, mode):
        report = leave_one_group_out(panel, mode)
        standard = analyze(panel, mode)["summary"].copy()
        self.assertEqual(standard.pop("method"), report["method"])
        self.assertEqual(report["full"], standard)
        groups = sorted(set(panel.groups))
        kappas = {}
        changes = {}
        for i, result in enumerate([report["full"]] + report["omissions"]):
            items = [row for row, key in zip(panel.ratings, panel.groups)
                     if not i or key != groups[i-1]]
            obs, exp, k = oracle(items, len(panel.labels), mode)
            self.assertEqual(result["observed_agreement"], float(obs))
            self.assertEqual(result["expected_agreement"], float(exp))
            self.assertEqual(result["kappa"], float(k) if k is not None else None)
            if not i:
                full, observed = k, obs
                continue
            self.assertEqual(result["group_index"], i)
            self.assertEqual(result["remaining_items"], len(items))
            self.assertEqual(result["observed_change"], float(obs - observed))
            if k is None:
                self.assertIsNone(result["kappa_change"])
            else:
                kappas[i] = k
                changes[i] = abs(k - full)
                self.assertEqual(result["kappa_change"], float(k - full))
        self.assertEqual(report["defined_kappas"], len(kappas))
        for key, source, choose in [("min_kappa", kappas, min), ("max_kappa", kappas, max),
                                    ("max_abs_kappa_change", changes, max)]:
            if source:
                value = choose(source.values())
                target = {"groups": [i for i in source if source[i] == value],
                          "value": float(value)}
            else:
                target = None
            self.assertEqual(report["extremes"][key], target)

    def test_exhaustive_grouped_binary_panels(self):
        for r, groups in [(2, ["z", "a", "z", "b"]), (3, ["c", "b", "a"])]:
            for rows in it.product(it.product(range(2), repeat=r), repeat=len(groups)):
                self.compare(grouped(rows, groups), "nominal")

    def test_fixed_unused_ranks_and_permutations(self):
        rows = [(0, 2, 0, 3), (3, 0, 0, 3), (3, 0, 3, 3), (2, 2, 2, 2), (0, 3, 3, 3)]
        groups = ["a", "B", "B", "一", "a"]
        for mode in ["nominal", "linear", "quadratic"]:
            p = grouped(rows, groups, 5)
            self.compare(p, mode)
            flipped = [tuple(4-x for x in reversed(row)) for row in reversed(rows)]
            self.assertEqual(leave_one_group_out(p, mode), leave_one_group_out(
                grouped(flipped, groups[::-1], 5), mode))

    def test_undefined_and_single_item_rows_remain_visible(self):
        d = leave_one_group_out(grouped([(0, 0), (0, 0), (0, 1)], ["a", "a", "b"]))
        self.assertEqual([x["kappa_status"] for x in d["omissions"]],
                         ["single_item", "zero_expected_disagreement"])
        self.assertEqual([x["observed_agreement"] for x in d["omissions"]], [0, 1])
        self.assertIsNone(d["extremes"]["min_kappa"])
        self.assertIsNone(d["extremes"]["max_abs_kappa_change"])
        self.assertEqual(d["extremes"]["max_observed"]["groups"], [2])
        constant = leave_one_group_out(grouped([(1, 1)] * 4, list("abac")))
        self.assertIsNone(constant["full"]["kappa"])
        self.assertEqual(constant["defined_kappas"], 0)
        mixed = leave_one_group_out(grouped([(0, 0), (0, 0), (1, 1)], list("abc")))
        self.assertEqual(mixed["defined_kappas"], 2)
        self.assertEqual(mixed["extremes"]["min_kappa"], {"value": 1, "groups": [1, 2]})

    def test_group_limits_and_warning_boundaries(self):
        for n in (1, MAX_GROUPS + 1):
            with self.assertRaises(DataError):
                leave_one_group_out(grouped([(0, 1)] * n, list(range(n))))
        for n in (4, 9, 10, MAX_GROUPS):
            report = leave_one_group_out(grouped([(0, 1)] * n, list(range(n))))
            self.assertEqual(len(report["omissions"]), n)
            self.assertEqual("Fewer than 10 groups" in str(report["warnings"]), n < 10)
            self.assertNotIn("over 25%", str(report["warnings"]))


class SensitivityCLI(unittest.TestCase):
    def run_cli(self, file, *args, code=0, raters="A,B", labels="x,y"):
        proc = subprocess.run([sys.executable, "-BSm", "judge_agreement_lab", str(file),
                               "--raters", raters, "--labels", labels, FLAG, *args],
                              cwd=ROOT, text=True, capture_output=True, timeout=15)
        self.assertEqual(proc.returncode, code, proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)
        if code:
            self.assertFalse(proc.stdout)
            self.assertTrue(proc.stderr)
            return proc.stderr
        self.assertFalse(proc.stderr)
        return proc.stdout

    def test_dominant_and_balanced_controls(self):
        text = self.run_cli("examples/dominant.csv", "--format=json")
        self.assertEqual(text, self.run_cli("examples/dominant.csv", "--format=json"))
        result = json.loads(text)
        self.assertEqual(result["schema"], "group-sensitivity/v1")
        self.assertEqual(result["full"]["kappa"], 1/3)
        self.assertEqual([row["kappa"] for row in result["omissions"]], [-1, 3/5, 3/5])
        self.assertEqual(result["extremes"]["max_abs_kappa_change"], {"value": 4/3, "groups": [1]})
        self.assertIn("over 25%", str(result["warnings"]))
        self.assertIn("| 1 | 8 | 4 | 0 |", self.run_cli("examples/dominant.csv"))
        d = json.loads(self.run_cli("examples/balanced.csv", "--format=json"))
        self.assertEqual(d["extremes"]["max_abs_kappa_change"], {"value": 0, "groups": [1, 2, 3]})
        panel = json.loads(self.run_cli("examples/panel.jsonl", "--format=json",
                                        raters="A,B,C", labels="low,high"))
        self.assertEqual(panel["method"], "conger")
        self.assertEqual(panel["full"]["kappa"], 5/13)

    def test_no_names_in_reports_and_order_invariance(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "hidden.csv"
            rows = ["HiddenItem1,JudgeAlpha,FirstGrade,SecretBlock",
                    "HiddenItem1,JudgeBeta,OtherGrade,SecretBlock",
                    "HiddenItem2,JudgeAlpha,FirstGrade,AltBlock",
                    "HiddenItem2,JudgeBeta,FirstGrade,AltBlock"]
            def invoke(records, fmt):
                f.write_text("item,rater,label,group\n" + "\n".join(records), encoding="utf-8")
                return self.run_cli(f, "--format", fmt, raters="JudgeAlpha,JudgeBeta",
                                    labels="FirstGrade,OtherGrade")
            for fmt in ("markdown", "json"):
                out = invoke(rows, fmt)
                self.assertEqual(out, invoke(rows[::-1], fmt))
                for row in rows:
                    for bit in row.split(","):
                        self.assertNotIn(bit, out)
                self.assertIn("single_item", out)
                self.assertIn("zero_expected_disagreement", out)
                if fmt == "markdown":
                    self.assertIn("NA", out)
            f.write_text("item,rater,label,group\na,A,x,g\nb,A,y,h\nb,B,y,h\n")
            self.assertIn("incomplete", self.run_cli(f, code=2))

    def test_invalid_arguments_fail_before_reporting(self):
        for extra in ([FLAG], ["--missing", "drop"], ["--leave-one-group-out=yes"]):
            self.run_cli("examples/dominant.csv", *extra, code=2)
        self.assertIn("group", self.run_cli("examples/pair.csv", code=2, labels="low,mid,high"))

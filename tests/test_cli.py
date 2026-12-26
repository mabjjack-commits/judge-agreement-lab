import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class InterfaceTests(unittest.TestCase):
    def invoke(self, *args, status=0):
        result = subprocess.run([sys.executable, "-B", "-m", "judge_agreement_lab", *args],
                                cwd=ROOT, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, status, result.stdout + result.stderr)
        if status == 2:
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        self.assertFalse(result.stderr)
        return result.stdout

    def test_help_version(self):
        self.assertIn("--weights", self.invoke("--help"))
        self.assertIn("judge-agreement-lab", self.invoke("--version"))

    def test_pair_markdown(self):
        md = self.invoke("examples/pair.csv", "--raters=A,B", "--labels=low,mid,high",
                         "--weights", "linear")
        for snippet in ["Cohen", "**0.4**", "| 1 | 1 | 0 |", "4/6",
                        "does not establish accuracy", "Specific agreement"]:
            self.assertIn(snippet, md)

    def test_panel_json_is_reproducible(self):
        args = ["examples/panel.jsonl", "--raters=A,B,C", "--labels=low,high", "--format=json"]
        output = self.invoke(*args)
        self.assertEqual(output, self.invoke(*args))
        data = json.loads(output)
        self.assertEqual(data["summary"]["kappa"], 5/13)
        self.assertEqual(len(data["pairs"]), 3)
        self.assertNotIn("block1", output)
        self.assertNotIn("x1", output)

    def test_missing_requires_opt_in(self):
        args = ["examples/partial.csv", "--raters=A,B,C", "--labels=red,blue", "--format=json"]
        self.assertIn("incomplete", self.invoke(*args, status=2))
        r = json.loads(self.invoke(*args, "--missing=drop"))
        self.assertEqual(r["coverage"]["dropped_items"], 1)
        self.assertEqual(r["coverage"]["missing_by_rater"], {"A": 0, "B": 1, "C": 0})
        self.assertEqual([p["comparisons"] for p in r["pairs"]], [2, 2, 2])
        self.assertTrue(any("Selective" in s for s in r["warnings"]))

    def test_constant_is_valid_but_unestimable(self):
        args = ["examples/constant.csv", "--raters=A,B", "--labels=no,yes"]
        self.assertIn("zero_expected_disagreement", self.invoke(*args))
        r = json.loads(self.invoke(*args, "--format=json"))
        self.assertIsNone(r["summary"]["kappa"])
        self.assertEqual(r["summary"]["expected_agreement"], 1)

    def test_invalid_options_and_files(self):
        args = ["--raters=A,B", "--labels=low,mid,high"]
        for extra in [["--weights=other"], ["--labels=x,y"], ["--raters=B,A"],
                      ["--missing=error", "--missing=drop"], ["--format=csv"],
                      ["--weights=linear", "--weights=nominal"], ["--weigh=linear"]]:
            with self.subTest(extra=extra):
                self.invoke("examples/pair.csv", *args, *extra, status=2)
        for file in ["examples/absent.csv", "examples/absent.tsv"]:
            self.invoke(file, *args, status=2)

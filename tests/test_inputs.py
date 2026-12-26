import json
import tempfile
import unittest
from pathlib import Path

from judge_agreement_lab.metrics import analyze
from judge_agreement_lab.records import DataError, MAX_BYTES, MAX_ROWS, load_panel

HEADER = "item,rater,label\n"
BASIC = HEADER + "x,A,L\nx,B,H\n"


class ImportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.csv = Path(temp.name) / "input.csv"
        self.jsonl = self.csv.with_suffix(".jsonl")

    def read(self, source, policy="error"):
        return load_panel(source, "A,B", "L,H", policy)

    def test_invalid_csv(self):
        for content in [
            "", HEADER, BASIC + "\n", HEADER + "x,A,\"L\n", "item,item,label\nx,A,L",
            "item,rater,label,z\nx,A,L,1", "item,rater\nx,A", HEADER + "x,A,L,extra",
            HEADER + "x,A", HEADER + ",A,L", HEADER + "x,A,L ", HEADER + "x,B,",
            HEADER + "x,A,L|H", HEADER + "\x00,A,L", HEADER + "x" * 65 + ",A,L",
        ]:
            self.csv.write_bytes(content.encode())
            with self.subTest(content=content), self.assertRaises(DataError):
                self.read(self.csv)

    def test_json_types_keys_and_shape(self):
        start = '{"item":"x","rater":"A","label":'
        for text in [start + v + "}" for v in
                     ["1", "null", "true", "NaN", "Infinity", "[]", "{}", '"L","label":"H"']] + [
            "[]", "{}", "not JSON", "\n", "[" * 1500 + "]" * 1500,
            start + '"L"}\n{"item":"x","rater":"B","label":"L","group":"g"}',
        ]:
            self.jsonl.write_bytes(text.encode())
            with self.subTest(text=text[:80]), self.assertRaises(DataError):
                self.read(self.jsonl)

    def test_strict_codebook(self):
        self.csv.write_bytes(BASIC.encode())
        for judges, labels in [
            ("A,A", "L,H"), ("A,B", "H,H"), ("A", "L,H"), ("A,B", "L"),
            ("A,B", "L,,H"), ("A, B", "L,H"), ("A,B", "L,<H>"),
            ("A,B," + ",".join(map(str, range(11))), "L,H"),
            ("A,B", "L,H," + ",".join(map(str, range(19)))),
        ]:
            with self.subTest(judges=judges, labels=labels), self.assertRaises(DataError):
                load_panel(self.csv, judges, labels)

    def test_invalid_rows_cannot_be_dropped(self):
        for tail, detail in [
            ("y,C,L", "undeclared rater"), ("y,A,X", "undeclared label"),
            ("y,A,L\ny,A,L", "duplicate"), ("y,B,H\ny,B,L", "duplicate"),
            ("x,A,L", "duplicate"), ("y,B,", "invalid label"),
        ]:
            self.csv.write_bytes((BASIC + tail).encode())
            with self.subTest(tail=tail), self.assertRaisesRegex(DataError, detail):
                self.read(self.csv, "drop")

    def test_group_mismatch(self):
        self.csv.write_text("item,rater,label,group\nx,A,L,g\nx,B,H,h", encoding="utf-8")
        with self.assertRaisesRegex(DataError, "group changed"):
            self.read(self.csv, "drop")

    def test_partial_and_empty_intersection(self):
        self.csv.write_bytes((BASIC + "y,B,L\nz,A,L").encode())
        with self.assertRaisesRegex(DataError, "2 incomplete"):
            self.read(self.csv)
        panel = self.read(self.csv, "drop")
        self.assertEqual(panel.ratings, [(0, 1)])
        self.assertEqual(panel.coverage["missing_by_rater"], {"A": 1, "B": 1})
        self.csv.write_bytes((HEADER + "x,A,H\ny,B,L").encode())
        with self.assertRaisesRegex(DataError, "no items"):
            self.read(self.csv, "drop")
        with self.assertRaisesRegex(DataError, "no items"):
            load_panel(self.csv, "A,B,C", "L,H", "drop")

    def test_format_order_and_unicode_invariance(self):
        rows = [dict(item=item, rater=rater, label=label)
                for item in ["01", "1", "样例"]
                for rater, label in [("A", "L"), ("B", "H")]]
        self.csv.write_bytes(("label,item,rater\r\n" + "".join(
            "{label},{item},{rater}\r\n".format(**row) for row in rows
        )).encode("utf-8-sig"))
        self.jsonl.write_bytes("\n".join(json.dumps(x) for x in reversed(rows)).encode())
        self.assertEqual(analyze(self.read(self.csv)), analyze(self.read(self.jsonl)))
        self.assertEqual(self.read(self.csv).coverage["complete_items"], 3)

    def test_group_counts_use_retained_items_only(self):
        for groups, warning in [("aaaa", True), ("abcd", False), ("aabcd", True)]:
            lines = ["item,rater,label,group"]
            for i, group in enumerate(groups):
                lines += [f"{i},A,L,{group}", f"{i},B,H,{group}"]
            self.csv.write_bytes(("\n".join(lines) + "\nmissing,A,H,excluded").encode())
            r = analyze(self.read(self.csv, "drop"))
            self.assertEqual(r["coverage"]["retained_groups"], len(set(groups)))
            self.assertEqual(r["summary"]["comparisons"], len(groups))
            self.assertEqual(any("25%" in s for s in r["warnings"]), warning)
            self.assertTrue(any("dependent" in s for s in r["warnings"]))
            self.assertNotIn("interval", r["summary"])

    def test_limits_and_encoding(self):
        for blob in [b"\xff", b"x" * 4097]:
            self.csv.write_bytes(blob)
            with self.assertRaises(DataError):
                self.read(self.csv)
        with self.csv.open("wb") as f:
            f.truncate(MAX_BYTES + 1)
        with self.assertRaisesRegex(DataError, "16 MiB"):
            self.read(self.csv)
        with self.csv.open("w", encoding="utf-8") as f:
            f.write(HEADER)
            for i in range(MAX_ROWS // 2):
                f.write(f"{i},A,L\n{i},B,H\n")
            f.write("next,A,H\n")
        with self.assertRaisesRegex(DataError, "50000"):
            self.read(self.csv)
